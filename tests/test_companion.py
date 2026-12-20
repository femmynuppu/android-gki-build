"""Run companion artifact checks on generated in-memory ZIPs without network access."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from companion import prepare
from test_packages import zipped, meta


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.name = "BakaSU_v1.0_12345-arm64-v8a-release.apk"
        self.apk = zipped({"AndroidManifest.xml": b"manifest", "lib/arm64-v8a/libexample.so": b"test"})
        self.module = zipped({"module.prop": b"id=susfs4ksu\nversion=v1.0-example\n"})

    def parse(self, kind, data):
        return prepare(kind, data, meta(data, 5, "fixture"))

    def test_only_phone_arm64(self):
        data = zipped({self.name: self.apk, "BakaSU_v1.0_12345-universal-release.apk": self.apk,
                       "BakaSU_v1.0_12345-wear-arm64-v8a-release.apk": self.apk})
        self.assertEqual(self.parse("manager", data), (self.name, "12345", self.apk))

    def test_no_debug_or_watch(self):
        for name in ["BakaSU_v1.0_12345-arm64-v8a-debug.apk", "Wear-Manager-release.apk"]:
            with self.assertRaisesRegex(ValueError, "ARM64 release APK"):
                self.parse("manager", zipped({name: self.apk}))

    def test_architecture(self):
        with self.assertRaisesRegex(ValueError, "architecture"):
            self.parse("manager", zipped({self.name: zipped({"AndroidManifest.xml": b"android"})}))

    def test_nested_and_flat_modules(self):
        for data in [self.module, zipped({"module.zip": self.module})]:
            self.assertEqual(self.parse("module", data), ("ksu_module_susfs.zip", "v1.0-example", self.module))

    def test_module_id(self):
        with self.assertRaisesRegex(ValueError, "module ID"):
            self.parse("module", zipped({"module.prop": b"id=wrong\nversion=1\n"}))

    def test_version_must_be_safe(self):
        with self.assertRaisesRegex(ValueError, "module version"):
            self.parse("module", zipped({"module.prop": b"id=susfs4ksu\nversion=../../other\n"}))


if __name__ == "__main__":
    unittest.main()
