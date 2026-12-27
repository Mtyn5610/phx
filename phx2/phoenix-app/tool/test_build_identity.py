import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from build_identity import ROOT, PRIMARY, MANIFEST, check, manifest, stamp

SHA = "ab" * 20


class Identity(unittest.TestCase):
    def test_stamp(self):
        for value in ("", SHA.upper(), SHA + "\n", SHA[:7], "0"*40, "a"*40, "';exit"):
            with self.assertRaises(ValueError):
                check(value, SHA)
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "phoenix-app"
            (root / "lib").mkdir(parents=True)
            (root.parent / "phoenix-client").mkdir()
            client = root.parent / "phoenix-client/main_client.py"
            shutil.copyfile(ROOT.parent / "phoenix-client/main_client.py", client)
            dart = root / "lib/build_identity.dart"
            shutil.copyfile(ROOT / "lib/build_identity.dart", dart)
            result = subprocess.check_output([sys.executable, "-B", "-S", client, "--version"],
                                             env=dict(os.environ, GITHUB_SHA=SHA, EXPECTED_SOURCE=SHA))
            self.assertEqual(result.strip(), b"Phoenix CLI unknown-development")
            stamp(root, check(SHA, SHA))
            self.assertIn(f"const sourceRevision = '{SHA}';", dart.read_text(encoding="utf8"))
            with self.assertRaises(ValueError):
                stamp(root, SHA)

    def test_final_bytes(self):
        for platform, name in PRIMARY.items():
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                with self.assertRaises(ValueError):
                    manifest(folder, platform, SHA)
                (folder / name).write_bytes(b"abc")
                expected = manifest(folder, platform, SHA)
                self.assertEqual(json.loads(expected)["sha256"], {name: hashlib.sha256(b"abc").hexdigest()})
                (folder / MANIFEST).write_bytes(expected)
                self.assertEqual(manifest(folder, platform, SHA), expected)
                (folder / name).write_bytes(b"changed")
                self.assertNotEqual(manifest(folder, platform, SHA), expected)


if __name__ == "__main__":
    unittest.main()
