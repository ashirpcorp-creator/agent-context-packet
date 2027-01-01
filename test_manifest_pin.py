"""CLI manifest byte pin, with deterministic synthetic inputs."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_context_packet import ref, spec, fingerprint, ids

SCRIPT = Path(__file__).with_name("context_packet.py")


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class ManifestPinTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "manifest.json"

    def invoke(self, raw, pin=None):
        self.file.write_bytes(raw)
        args = [sys.executable, "-B", str(SCRIPT), str(self.file)]
        if pin is not None:
            args.extend(["--manifest-sha256", pin])
        return subprocess.run(args, capture_output=True, text=True, timeout=30)

    def json_result(self, run):
        self.assertEqual(run.stderr, "")
        return json.loads(run.stdout)

    def assert_pin_rejected(self, run):
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(self.json_result(run),
                         {"status": "INVALID", "reason": "MANIFEST_DIGEST_MISMATCH",
                          "selected": [], "excluded": {}, "authorization_granted": False})

    def test_correct_pin_preserves_exact_legacy_proposal(self):
        raw = encode(spec(required=("a",)))
        legacy = self.invoke(raw)
        pinned = self.invoke(raw, sha(raw))
        self.assertEqual((legacy.returncode, pinned.returncode), (0, 0))
        out = self.json_result(pinned)
        self.assertEqual(out, self.json_result(legacy))
        self.assertEqual(ids(out), ["a", "b"])
        self.assertFalse(out["authorization_granted"])
        self.assertEqual(self.file.read_bytes(), raw)

    def test_self_consistent_row_and_approval_rewrite_detected(self):
        original = spec([ref("one", project="outside")])
        raw = encode(original)
        self.assertEqual(ids(self.json_result(self.invoke(raw))), [])
        changed = copy.deepcopy(original)
        changed["references"][0]["project_id"] = "p"
        changed["approved"]["one"] = fingerprint(changed["references"][0])
        modified = encode(changed)
        # The legacy contract trusts its supplied approval map; demonstrate the gap.
        self.assertEqual(ids(self.json_result(self.invoke(modified))), ["one"])
        self.assert_pin_rejected(self.invoke(modified, sha(raw)))

    def test_scope_budget_and_required_changes_detected(self):
        original = spec(required=("a",), budget=4)
        raw = encode(original)
        for field, value in (("project_id", "other"), ("task_id", "other"),
                             ("budget", 10), ("required_ids", [])):
            with self.subTest(field=field):
                changed = copy.deepcopy(original)
                changed[field] = value
                self.assert_pin_rejected(self.invoke(encode(changed), sha(raw)))

    def test_whitespace_changes_are_not_canonicalized(self):
        raw = encode(spec())
        self.assert_pin_rejected(self.invoke(raw + b"\n", sha(raw)))
        valid = self.invoke(raw + b"\n", sha(raw + b"\n"))
        self.assertEqual(valid.returncode, 0)
        self.assertEqual(ids(self.json_result(valid)), ["a", "b"])

    def test_invalid_or_wrong_pin_no_legacy_fallback(self):
        raw = encode(spec())
        for pin in ("", "x", "0" * 63, "g" * 64, "A" * 64, "0" * 64):
            with self.subTest(pin=pin):
                self.assert_pin_rejected(self.invoke(raw, pin))

    def test_mismatch_rejected_before_json_decode(self):
        self.assert_pin_rejected(self.invoke(b"\xff malformed", sha(b"original")))

    def test_correct_pin_does_not_bypass_json_schema_or_hold(self):
        invalid = encode({"unexpected": "data"})
        pending = encode(spec(required=("missing",)))
        for raw, expected_code, status in ((invalid, 2, "INVALID"), (pending, 1, "HOLD")):
            with self.subTest(status=status):
                legacy = self.invoke(raw)
                pinned = self.invoke(raw, sha(raw))
                self.assertEqual((legacy.returncode, pinned.returncode), (expected_code, expected_code))
                out = self.json_result(pinned)
                self.assertEqual(out["status"], status)
                self.assertEqual(out, self.json_result(legacy))
                self.assertEqual(out["selected"], [])
                self.assertFalse(out["authorization_granted"])

    def test_correct_pin_duplicate_keys_invalid_utf8_and_malformed(self):
        for raw in (b'{"project_id":"p","project_id":"q"}', b"\xff", b"{"):
            with self.subTest(raw=raw):
                legacy = self.invoke(raw)
                pinned = self.invoke(raw, sha(raw))
                self.assertEqual((legacy.returncode, pinned.returncode), (2, 2))
                self.assertEqual(pinned.stdout, legacy.stdout)
                self.assertEqual(pinned.stderr, legacy.stderr)

    def test_exact_byte_limit_and_one_byte_over(self):
        raw = encode(spec())
        raw += b" " * (16_000_000 - len(raw))
        self.assertEqual(len(raw), 16_000_000)
        pinned = self.invoke(raw, sha(raw))
        self.assertEqual(pinned.returncode, 0)
        self.assertEqual(ids(self.json_result(pinned)), ["a", "b"])
        over = raw + b" "
        self.assertEqual(len(over), 16_000_001)
        legacy = self.invoke(over)
        pinned = self.invoke(over, sha(over))
        self.assertEqual((legacy.returncode, pinned.returncode), (2, 2))
        self.assertEqual(pinned.stdout, legacy.stdout)
        self.assertEqual(pinned.stderr, legacy.stderr)


if __name__ == "__main__":
    unittest.main()
