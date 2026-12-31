"""Synthetic Flow checkpoints, HTTP boundary and live browser acceptance."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

import live


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def seal(**obj):
    return dict(obj, hash=hashlib.sha256(encode(dict(obj, hash=None))).hexdigest())


class Live(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.head = seal(run='test', manifest='demo', count=2, inputs={'private': 'secret'})
        self.link = dict(header=self.head['hash'])
        self.a = seal(id='a', stage='read', item='x', kind='task', variant='v',
                      status='ok', decision='✓', parents=[], elapsed_ms=4, tokens=1,
                      model='', citations=[], input_hash='i', cost_usd=0.25)
        self.b = seal(**dict(self.a, id='b', stage='review', parents=['a'], status='held'))
        self.server = live.Server(self.root, pid=os.getpid())
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def save(self, name, obj):
        tmp = self.root / 'tmp'
        tmp.write_bytes(encode(obj))
        tmp.replace(self.root / name)

    def start(self):
        self.save('header.json', self.head)
        self.save('0.json', seal(index=0, records=[self.a], **self.link))

    def finish(self):
        self.save('1.json', seal(index=1, records=[self.b], **self.link))
        self.save('report.json', seal(run='test', manifest='demo', elapsed_ms=23,
                                      records=[self.a, self.b], **self.link))

    def test_boundary(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        auth = 'Basic ' + base64.b64encode(('flow:' + self.server.password).encode()).decode()
        for path, method, headers, status in [
            ('/', 'GET', {}, 401), ('/events', 'GET', {'Authorization':'Basic bad'}, 401),
            ('/header.json', 'GET', {'Authorization':auth}, 404),
            ('/', 'GET', {'Authorization':auth, 'Host':'evil'}, 403),
            ('/events', 'GET', {'Authorization':auth, 'Origin':'https://evil'}, 403),
            ('/', 'POST', {'Authorization':auth}, 501), ('/', 'GET', {'Authorization':auth}, 200)]:
            conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
            conn.request(method, path, headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.status, status)
            response.close()
            conn.close()
        self.assertFalse(list(self.root.iterdir()))

    def test_integrity(self):
        self.start()
        self.finish()
        self.assertEqual(live.snapshot(self.server.fd)['state'], 'Complete')
        for bad in [seal(index=0, header='other', records=[self.a]),
                    seal(index=0, records=[dict(self.a, tokens=2)], **self.link),
                    seal(index=0, records=[self.b], **self.link),
                    seal(index=0, records=[self.a,self.a], **self.link),
                    dict(seal(index=0, records=[self.a], **self.link), hash='bad')]:
            self.save('0.json', bad)
            with self.assertRaises(ValueError):
                live.snapshot(self.server.fd)
        self.start()
        self.save('report.json', seal(run='test', manifest='demo', elapsed_ms=1,
                                      records=[self.a], **self.link))
        with self.assertRaises(ValueError):
            live.snapshot(self.server.fd)
        (self.root/'0.json').unlink()
        (self.root/'0.json').symlink_to('1.json')
        with self.assertRaises(OSError):
            live.snapshot(self.server.fd)

    def test_process_exits(self):
        import subprocess
        import sys
        with subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']) as child:
            try:
                probe = live.Process(child.pid)
                self.assertEqual(probe.sample()['pid'], child.pid)
            finally:
                child.terminate()
                child.wait()
            self.assertEqual(probe.sample()['state'], 'Exited or unavailable')

    def test_browser(self):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as p:
            channel = 'msedge' if Path('/Applications/Microsoft Edge.app').exists() else None
            browser = p.chromium.launch(channel=os.getenv('FLOW_BROWSER', channel))
            page = browser.new_page(http_credentials=dict(username='flow', password=self.server.password))
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{self.server.server_port}/')
            loc = page.locator
            expect(loc('#state')).to_have_text('Waiting for header')
            self.start()
            expect(loc('tbody tr')).to_have_count(1)
            expect(loc('#cpu')).to_contain_text('%')
            expect(loc('#memory')).to_contain_text('GiB')
            expect(loc('#process')).to_contain_text(f'PID {os.getpid()}')
            expect(loc('#process')).to_contain_text('MiB RSS')
            loc('#status').select_option('ok')
            self.save('1.submitted', self.head)
            expect(loc('#state')).to_contain_text('Submitted')
            self.finish()
            expect(loc('#state')).to_have_text('Complete')
            expect(loc('#metrics')).to_contain_text('23 ms')
            expect(loc('#graph .edge')).to_have_count(1)
            expect(loc('tbody tr')).to_have_count(1)
            loc('#reset').click()
            expect(loc('tbody tr')).to_have_count(2)
            print(browser.version, loc('#live').inner_text())
            self.assertFalse(errors)
            browser.close()