# /// script
# requires-python = ">=3.11"
# dependencies = ["boto3==1.44.23"]
# ///
"""Transfer digest-addressed Flow evidence, not plans or executable modules."""

import argparse
import json
import os
import re
import secrets
import stat
from contextlib import closing
from hashlib import sha256
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

LIMIT = 1 << 20
TOTAL = 64 << 20


class Rejected(Exception):
    pass


def read_file(path, limit, label, *, directory=None, private=False):
    try:
        fd = os.open(
            path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (
                private
                and (
                    info.st_uid != os.geteuid()
                    or info.st_mode & 0o077
                    or info.st_nlink != 1
                )
            ):
                raise Rejected("invalid " + label)
            data = stream.read(limit + 1)
            if len(data) > limit:
                raise Rejected("oversize " + label)
            return data
    except OSError:
        raise Rejected("cannot read " + label) from None


def client(path):
    cfg = json.loads(read_file(path, 16384, "private config", private=True))
    required = {"endpoint", "region", "bucket", "access_key", "secret_key"}
    if (
        not isinstance(cfg, dict)
        or not required <= cfg.keys() <= required | {"session_token"}
        or not all(isinstance(v, str) and v.strip() for v in cfg.values())
    ):
        raise Rejected("invalid private config")
    url = urlsplit(cfg["endpoint"])
    if (
        not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
        or url.path not in ("", "/")
        or "\\" in url.netloc
        or url.port == 0
    ):
        raise Rejected("invalid endpoint")
    if url.scheme != "https":
        try:
            local = ip_address(url.hostname).is_loopback
        except ValueError:
            local = False
        if url.scheme != "http" or not local:
            raise Rejected("HTTPS required outside literal loopback")
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", cfg["bucket"])
        or ".." in cfg["bucket"]
    ):
        raise Rejected("invalid bucket")
    s3 = boto3.session.Session().client(
        "s3",
        endpoint_url=cfg["endpoint"],
        region_name=cfg["region"],
        verify=True,
        aws_access_key_id=cfg["access_key"],
        aws_secret_access_key=cfg["secret_key"],
        aws_session_token=cfg.get("session_token"),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            proxies={},
            connect_timeout=5,
            read_timeout=15,
            retries={"total_max_attempts": 3},
        ),
    )
    return s3, cfg["bucket"]


def references(plan):
    manifest = json.loads(read_file(plan, TOTAL, "plan"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise Rejected("expected Flow v1 plan")
    objects = manifest.get("objects", {})
    if not isinstance(objects, dict):
        raise Rejected("invalid objects")
    counts = {}
    total = 0
    for name, obj in objects.items():
        if not isinstance(obj, dict) or not all(
            isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", k)
            for k in (name, obj.get("class"))
        ):
            raise Rejected("invalid object")
        digest = obj.get("sha256")
        text = obj.get("text", "")
        if digest is None:
            if not isinstance(text, str) or not text.strip():
                raise Rejected("invalid inline text")
            total += len(text.encode())
        elif (
            text != ""
            or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise Rejected("invalid digest or conflicting text")
        else:
            counts[digest] = counts.get(digest, 0) + 1
    return counts, total


def checked(data, digest):
    if len(data) > LIMIT:
        raise Rejected("oversize object")
    if sha256(data).hexdigest() != digest:
        raise Rejected("digest mismatch")
    if not data.decode("utf-8").strip():
        raise Rejected("empty object")
    return data


def fetch(s3, bucket, digest):
    response = s3.get_object(Bucket=bucket, Key="objects/" + digest)
    with closing(response["Body"]) as body:
        if not 0 <= response["ContentLength"] <= LIMIT:
            raise Rejected("oversize remote object")
        return checked(body.read(LIMIT + 1), digest)


def publish(directory, digest, data):
    # A hard link exposes only a complete file and cannot replace a racing writer.
    tmp = ".incoming-" + secrets.token_hex(16)
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            os.link(
                tmp,
                digest,
                src_dir_fd=directory,
                dst_dir_fd=directory,
                follow_symlinks=False,
            )
        except FileExistsError:
            checked(
                read_file(digest, LIMIT, "local object", directory=directory), digest
            )
    finally:
        os.unlink(tmp, dir_fd=directory)


def transfer(action, plan, config):
    counts, total = references(plan)
    s3, bucket = client(config)
    with closing(s3):
        if not counts:
            return 0
        root = plan.parent / "objects"
        try:
            if action == "pull":
                root.mkdir(mode=0o700, exist_ok=True)
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            raise Rejected("invalid objects directory") from None
        try:
            for digest, count in counts.items():
                if action == "push":
                    data = checked(
                        read_file(digest, LIMIT, "local object", directory=directory),
                        digest,
                    )
                else:
                    data = fetch(s3, bucket, digest)
                total += len(data) * count
                if total > TOTAL:
                    raise Rejected("object budget exceeded")
                if action == "pull":
                    publish(directory, digest, data)
                    continue
                try:
                    s3.put_object(
                        Bucket=bucket,
                        Key="objects/" + digest,
                        Body=data,
                        IfNoneMatch="*",
                    )
                except ClientError as exc:
                    if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                        raise
                # A successful PUT or precondition failure alone proves nothing about the bytes.
                fetch(s3, bucket, digest)
        finally:
            os.close(directory)
    return len(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["push", "pull"])
    parser.add_argument("plan", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = transfer(args.action, args.plan, args.config)
    except Rejected as exc:
        parser.exit(1, f"{exc}\n")
    except (BotoCoreError, ClientError, OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"transfer failed ({type(exc).__name__})\n")
    print(json.dumps({"action": args.action, "objects": count}))


if __name__ == "__main__":
    main()
