"""Synthetic loopback integration tests; see README.md."""

import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import boto3
from moto.server import ThreadedMotoServer

HERE = Path(__file__).resolve().parent
DATA = "synthetic café\r\n".encode()
SHA = hashlib.sha256(DATA).hexdigest()
KEY = "objects/" + SHA
BUCKET = "synthetic-flow"


class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        env = {
            "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "AWS_EC2_METADATA_DISABLED": "true",
            "TMPDIR": tempfile.gettempdir(),
        }
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        cls.addClassCleanup(isolated.stop)
        server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
        server.start()
        cls.addClassCleanup(server.stop)
        cls.url = f"http://127.0.0.1:{server.get_host_and_port()[1]}"
        cls.s3 = boto3.session.Session().client(
            "s3",
            endpoint_url=cls.url,
            region_name="us-east-1",
            aws_access_key_id="fixture",
            aws_secret_access_key="fixture",
        )
        cls.s3.create_bucket(Bucket=BUCKET)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.s3.delete_object(Bucket=BUCKET, Key=KEY)
        self.config = self.root / "config.json"
        self.settings = {
            "endpoint": self.url,
            "bucket": BUCKET,
            "region": "us-east-1",
            "access_key": "fixture",
            "secret_key": "synthetic-secret",
        }
        self.config.write_text(json.dumps(self.settings))
        self.config.chmod(0o600)
        self.plan = {
            "version": 1,
            "objects": {
                "a": {"sha256": SHA, "class": "primary"},
                "b": {"class": "memo", "text": "inline"},
            },
            "items": [{"id": "one", "evidence": ["a", "b"]}],
            "stages": [{"id": "check", "kind": "match", "needle": "synthetic"}],
        }
        self.src, self.dst = [
            self.root / d / "plan.json" for d in ("publisher", "consumer")
        ]
        for plan in (self.src, self.dst):
            plan.parent.mkdir()
            plan.write_text(json.dumps(self.plan))
        self.file = self.src.parent / KEY
        self.file.parent.mkdir()
        self.file.write_bytes(DATA)

    def cli(self, action, error=None):
        plan = self.src if action == "push" else self.dst
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                HERE / "s3_objects.py",
                action,
                plan.name,
                "--config",
                self.config,
            ],
            check=False,
            cwd=plan.parent,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotIn("synthetic-secret", p.stdout + p.stderr)
        if error:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(error, p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)["objects"], 1)

    def test_independent_consumer(self):
        self.cli("push")
        self.cli("push")
        self.assertEqual(
            self.s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read(), DATA
        )
        self.file.unlink()
        self.cli("pull")
        self.cli("pull")
        target = self.dst.parent / KEY
        self.assertEqual(target.read_bytes(), DATA)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        if FLOW:
            ledger = self.root / "ledger"
            result = subprocess.check_output([FLOW, "run", self.dst, ledger])
            self.assertEqual(result, subprocess.check_output([FLOW, "verify", ledger]))
        target.write_bytes(b"bad")
        self.cli("pull", "digest mismatch")
        self.assertEqual(target.read_bytes(), b"bad")

    def test_corrupt_remote_never_repaired_or_published(self):
        self.s3.put_object(Bucket=BUCKET, Key=KEY, Body=b"wrong")
        self.cli("push", "digest mismatch")
        self.cli("pull", "digest mismatch")
        self.assertFalse((self.dst.parent / KEY).exists())
        self.assertEqual(
            self.s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read(), b"wrong"
        )

    def test_local_drift(self):
        self.file.write_bytes(b"wrong")
        self.cli("push", "digest mismatch")
        self.assertEqual(self.s3.list_objects_v2(Bucket=BUCKET)["KeyCount"], 0)

    def test_traversal(self):
        self.plan["objects"]["a"]["sha256"] = "../" + SHA
        self.dst.write_text(json.dumps(self.plan))
        self.cli("pull", "invalid digest")
        self.dst.write_bytes(self.src.read_bytes())
        self.file.unlink()
        self.file.symlink_to(self.config)
        self.cli("push", "local object")
        (self.dst.parent / "objects").symlink_to(self.root)
        self.cli("pull", "objects directory")

    def test_protection(self):
        self.config.chmod(0o644)
        self.cli("push", "private config")
        self.config.chmod(0o600)
        self.settings["endpoint"] = "http://storage.invalid"
        self.config.write_text(json.dumps(self.settings))
        self.cli("push", "HTTPS")


FLOW = os.environ.get("FLOW")
if __name__ == "__main__":
    unittest.main()
