"""Read-only local Mission Control for a single private Flow run (Python 3.9+)."""
import argparse
import base64
import ctypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import threading
import time


class DecimalToken(float):
    # Keep serde_json's exact spelling (notably 1e-7 versus Python's 1e-07).
    def __new__(cls, text):
        value = super().__new__(cls, text)
        value.text = text
        return value


def canonical(value):
    if isinstance(value, DecimalToken):
        return value.text
    if isinstance(value, dict):
        return '{' + ','.join(canonical(k)+':'+canonical(value[k]) for k in sorted(value)) + '}'
    if isinstance(value, list):
        return '[' + ','.join(map(canonical, value)) + ']'
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def require(condition):
    if not condition:
        raise ValueError('Invalid checkpoint')


def check(obj):
    require(isinstance(obj, dict))
    content = canonical(dict(obj, hash=None)).encode()
    require(hashlib.sha256(content).hexdigest() == obj.get('hash'))


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def load(fd, name):
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(handle, 'rb') as stream:
        require(stat.S_ISREG(os.fstat(handle).st_mode))
        obj = json.load(stream, parse_float=DecimalToken, object_pairs_hook=unique)
    check(obj)
    return obj


def snapshot(fd):
    head = load(fd, 'header.json')
    if head is None:
        return {'state': 'Waiting for header'}
    count = head['count']
    require(type(count) is int and count >= 0)
    # Read the report first: it cannot precede the last atomic batch publication.
    final = load(fd, 'report.json')
    rows, seen = [], set()
    state, done = 'Awaiting report', 0
    for n in range(count):
        batch = load(fd, f'{n}.json')
        if batch is None:
            marker = load(fd, f'{n}.submitted')
            require(marker is None or marker == head)
            state = 'Submitted · awaiting receipt' if marker else 'Awaiting batch'
            break
        require(batch['header'] == head['hash'] and type(batch['index']) is int
                and batch['index'] == n and isinstance(batch['records'], list))
        for row in batch['records']:
            check(row)
            require(isinstance(row['parents'], list) and all(p in seen for p in row['parents']))
            require(isinstance(row['id'], str) and row['id'] not in seen)
            seen.add(row['id'])
            rows.append(row)
        done += 1
    report = dict(run=head['run'], manifest=head['manifest'], records=rows, elapsed_ms=None)
    if final is not None:
        require(done == count and final['header'] == head['hash'] and
                final['run'] == head['run'] and final['manifest'] == head['manifest'] and
                type(final['elapsed_ms']) is int and final['elapsed_ms'] >= 0 and
                canonical(final['records']) == canonical(rows))
        state = 'Complete'
        report['elapsed_ms'] = final['elapsed_ms']
    return dict(state=state, done=done, total=count, report=report)


def counters():
    if sys.platform == 'darwin':
        lib = ctypes.CDLL(None)
        ticks = (ctypes.c_uint32 * 4)()  # HOST_CPU_LOAD_INFO: user, system, idle, nice
        size = ctypes.c_uint32(4)
        host = lib.mach_host_self()
        try:
            if lib.host_statistics(host, 3, ticks, ctypes.byref(size)):
                raise OSError('host_statistics')
        finally:
            lib.mach_port_deallocate(ctypes.c_uint32.in_dll(lib, 'mach_task_self_'), host)
        vm = subprocess.check_output(['/usr/bin/vm_stat'], timeout=2, text=True)
        page = int(re.search(r'page size of (\d+)', vm)[1])
        pages = dict(re.findall(r'^([^:\n]+):\s+(\d+)\.', vm, re.M))
        used = sum(int(pages[k]) for k in ('Anonymous pages', 'Pages wired down',
                                          'Pages occupied by compressor')) * page
        return sum(ticks), ticks[2], used
    if sys.platform.startswith('linux'):
        with open('/proc/stat') as f:
            ticks = list(map(int, f.readline().split()[1:9]))
        mem = dict(re.findall(r'^(\w+):\s+(\d+)', Path('/proc/meminfo').read_text(), re.M))
        return sum(ticks), sum(ticks[3:5]), (int(mem['MemTotal'])-int(mem['MemAvailable']))*1024
    raise OSError('Unsupported platform')


class Process:
    """Optional operator-selected PID. Never follow a changed start time."""
    def __init__(self, pid):
        if pid <= 0:
            raise ValueError('Expected a positive PID')
        self.pid = pid
        self.started = None
        self.ended = False
        self.sample()

    def sample(self):
        missing = dict(pid=self.pid, state='Exited or unavailable')
        if self.ended:
            return missing
        try:
            output = subprocess.check_output(
                ['/bin/ps', '-p', str(self.pid), '-o', '%cpu=', '-o', 'rss=',
                 '-o', 'stat=', '-o', 'lstart='], text=True, timeout=2,
                stderr=subprocess.DEVNULL, env={'LC_ALL':'C'})
            cpu, rss, status, started = output.strip().split(None, 3)
            if self.started is not None and self.started != started:
                self.ended = True
                return missing
            self.started = started
            return dict(pid=self.pid, state=status, cpu=float(cpu), rss=int(rss)*1024)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.ended = True
            return missing


class Server(ThreadingHTTPServer):
    def __init__(self, root, port=0, pid=None):
        self.process = Process(pid) if pid is not None else None
        self.password = secrets.token_urlsafe(24)
        self.auth = b'Basic ' + base64.b64encode(('flow:' + self.password).encode())
        self.lock = threading.Lock()
        self.previous = None
        self.sampled = float('-inf')
        self.fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            info = os.fstat(self.fd)
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError('Expected your private Flow run directory (0700)')
            super().__init__(('127.0.0.1', port), Handler)
        except BaseException:
            self.close_fd()
            raise

    def close_fd(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def server_close(self):
        super().server_close()
        with self.lock:
            self.close_fd()

    def sample(self):
        with self.lock:
            now = time.monotonic()
            if now - self.sampled < 0.9:
                return self.frame
            cpu = memory = None
            try:
                total, idle, memory = counters()
                if self.previous:
                    dt, di = total-self.previous[0], idle-self.previous[1]
                    if dt > 0 and 0 <= di <= dt:
                        cpu = round(100*(dt-di)/dt, 1)
                self.previous = total, idle
            except (OSError, ValueError, KeyError, AttributeError, TypeError, subprocess.SubprocessError):
                self.previous = None
            try:
                data = snapshot(self.fd)
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                data = {'state': 'Invalid or unreadable checkpoint'}
            process = self.process.sample() if self.process else None
            self.frame = data, dict(cpu=cpu, memory=memory, process=process, timestamp=time.time())
            self.sampled = now
            return self.frame


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass  # No request URLs or credentials in logs.

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def do_GET(self):
        host = f'127.0.0.1:{self.server.server_port}'
        if (self.headers.get('Host') != host or self.headers.get('Origin', 'http://'+host) != 'http://'+host
                or self.headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')):
            return self.send_error(403)
        if not secrets.compare_digest(self.headers.get('Authorization', '').encode(), self.server.auth):
            self.send_response(401)
            self.send_header('WWW-Authenticate', 'Basic realm="Flow", charset="UTF-8"')
            self.end_headers()
            return
        if self.path == '/':
            page = Path(__file__).with_name('index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(page.replace(b"default-src 'none';", b"default-src 'none'; connect-src 'self';")
                             .replace(b'<main>', b'<main data-live>'))
            return
        if self.path != '/events':
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        previous = None
        try:
            while self.server.fd is not None:
                data, telemetry = self.server.sample()
                frame = dict(telemetry)
                if data != previous:
                    frame['execution'] = data
                    previous = data
                self.wfile.write(b'data: ' + json.dumps(frame, allow_nan=False).encode() + b'\n\n')
                self.wfile.flush()
                time.sleep(1)
        except OSError:
            pass  # Viewer closed; no effect on execution.


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--pid', type=int, help='also observe this local runner PID')
    args = parser.parse_args()
    with Server(args.run, args.port, args.pid) as server:
        print(f'http://127.0.0.1:{server.server_port}/  user: flow  password: {server.password}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass