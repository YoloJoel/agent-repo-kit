import errno
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import prepare


def sha(data):
    return hashlib.sha256(data).hexdigest()


class DerivedLockTests(unittest.TestCase):
    def test_all_and_only_workspace_versions_change(self):
        local_rows = "".join(
            f'[[package]]\nname = "workspace-{number}"\nversion = "0.0.0"\n'
            for number in range(182)
        ).encode()
        external_rows = (
            b'[[package]]\nname = "crate"\nversion = "1.2.3"\n'
            b'source = "registry+https://example.invalid/index"\nchecksum = "ab"\n'
            b'dependencies = ["git-crate"]\n'
            b'[[package]]\nname = "git-crate"\nversion = "0.0.0"\n'
            b'source = "git+https://example.invalid/pkg?rev=123#123"\n'
        )
        original = b"version = 4\n" + local_rows + external_rows
        derived = b'version = 4\n' + local_rows.replace(b'"0.0.0"', b'"0.174.0"') + external_rows
        with patch.multiple(prepare, LOCK=sha(original), DERIVED_LOCK=sha(derived)):
            self.assertEqual(prepare.verify_derived_lock(original, derived), sha(derived))
            with self.assertRaisesRegex(ValueError, "original"):
                prepare.verify_derived_lock(original + b"\n", derived)
            for mutated in (
                original,
                derived.replace(b'0.174.0', b'0.0.0', 1),
                derived.replace(b'"0.0.0"', b'"0.174.0"'),
                derived.replace(b'checksum = "ab"', b'checksum = "cd"'),
                derived.replace(b'["git-crate"]', b'[]'),
                derived.replace(b'#123"', b'#456"'),
                derived.replace(b'index"', b'other-index"'),
                derived.replace(b'version = 4\n', b'version = 5\n', 1),
                derived + b'[[package]]\nname = "extra"\nversion = "1.0.0"\n',
            ):
                with self.subTest(mutated_sha=sha(mutated)):
                    with self.assertRaisesRegex(ValueError, "beyond the 182"):
                        prepare.verify_derived_lock(original, mutated)
            with self.assertRaisesRegex(ValueError, "byte SHA-256"):
                prepare.verify_derived_lock(original, derived + b"\n")

    def test_v8_manifest_and_each_staged_file_are_verified(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            assets = {name: name.encode() for name in prepare.V8_OVERRIDES}
            for name, data in assets.items():
                (directory / name).write_bytes(data)
            manifest = "".join(f"{sha(data)}  {name}\r\n" for name, data in assets.items()).encode()
            (directory / prepare.V8_MANIFEST).write_bytes(manifest)
            with patch.object(prepare, "V8_MANIFEST_SHA", sha(manifest)):
                receipt = {}
                destination = directory / "valid"
                env = prepare.stage_v8(directory, destination, receipt)
                for name, variable in prepare.V8_OVERRIDES.items():
                    self.assertEqual(Path(env[variable]).read_bytes(), assets[name])
                    self.assertEqual(receipt["v8"]["assets"][name], sha(assets[name]))
                    staged = Path(env[variable])
                    staged.write_bytes(b"changed during Cargo")
                    with self.assertRaisesRegex(ValueError, name):
                        prepare.verify_staged_v8(env, receipt["v8"]["assets"])
                    staged.write_bytes(assets[name])
                    (directory / name).write_bytes(b"invalid")
                    with self.assertRaisesRegex(ValueError, name):
                        prepare.stage_v8(directory, directory / variable, {})
                    (directory / name).write_bytes(assets[name])
                (directory / prepare.V8_MANIFEST).write_bytes(manifest + b"\n")
                with self.assertRaisesRegex(ValueError, "manifest"):
                    prepare.stage_v8(directory, directory / "bad-manifest", {})

    def test_verified_result_directory_requires_both_receipt_and_publication(self):
        for fault in ("receipt", "rename", None):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as root:
                output = Path(root)
                pending = output / ".pending"
                pending.mkdir()
                binary = pending / prepare.TARGET / "debug/codex"
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b"synthetic binary")
                published = output / "verified"
                receipt = {"verified_build": False, "binary_sha256": sha(binary.read_bytes())}
                if fault == "receipt":
                    with patch.object(Path, "write_text", side_effect=OSError(errno.ENOSPC, "test fault")):
                        with self.assertRaises(OSError) as error:
                            prepare.publish_build(pending, output, receipt)
                    self.assertEqual(error.exception.errno, errno.ENOSPC)
                    self.assertFalse(published.exists())
                elif fault == "rename":
                    with patch.object(Path, "rename", side_effect=OSError(errno.EIO, "test fault")):
                        with self.assertRaises(OSError) as error:
                            prepare.publish_build(pending, output, receipt)
                    self.assertEqual(error.exception.errno, errno.EIO)
                    self.assertFalse(published.exists())
                else:
                    prepare.publish_build(pending, output, receipt)
                    self.assertFalse(pending.exists())
                    published_receipt = json.loads((published / "build-receipt.json").read_bytes())
                    self.assertTrue(published_receipt["verified_build"])
                    self.assertEqual((published / binary.relative_to(pending)).read_bytes(), b"synthetic binary")
