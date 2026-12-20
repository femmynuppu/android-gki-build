"""Check the 6.12.38 Image/IKCONFIG gates with synthetic binary fixtures."""

import gzip
import os
import unittest
from unittest.mock import patch

import verify


class TestImage(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"VERIFY_" + key: "true" for key in
                                      ("BBG", "SUSFS", "NOMOUNT", "VPNHIDE", "ZRAM")})
        env.start()
        self.addCleanup(env.stop)
        self.config = (
            "CONFIG_ARM64=y\nCONFIG_ARM64_4K_PAGES=y\nCONFIG_KSU=y\nCONFIG_IKCONFIG=y\n"
            'CONFIG_DEFAULT_TCP_CONG="bbr3"\nCONFIG_BBG=y\nCONFIG_BPF_LSM=y\nCONFIG_SECURITY_SELINUX=y\nCONFIG_LSM="selinux,baseband_guard,bpf"\n'
            "CONFIG_KSU_SUSFS=y\nCONFIG_NOMOUNT=y\nCONFIG_VPNHIDE=y\nCONFIG_VPNHIDE_FS_HIDING=y\n"
            'CONFIG_ZRAM_DEF_COMP="lz4kd"\n' +
            "\n".join(verify.KMI_REQUIRED) + "\n" +
            (verify.HERE / "bbr.fragment").read_text() +
            (verify.HERE / "zram.fragment").read_text())
        self.banner = b"Linux version 6.12.38-android16-5-4k (builder@host) clang #1"
        self.data = (bytes(56) + b"ARM\x64" + b"\0Linux version %s (%s)\0" +
                     self.banner + b"\0IKCFG_ST" + gzip.compress(self.config.encode()) + b"IKCFG_ED")

    def test_binary(self):
        release, banner, cfg = verify.decode_image(self.data)
        self.assertEqual(banner.encode(), self.banner)
        self.assertEqual(release, "6.12.38-android16-5-4k")
        self.assertEqual(cfg, self.config)
        self.assertEqual(len(verify.verify_config(cfg)), 50)

    def test_missing_requirement(self):
        for line in verify.verify_config(self.config):
            with self.subTest(missing=line), self.assertRaises(ValueError):
                verify.verify_config(self.config.replace(line + "\n", ""))

    def test_wrong_lsm_or_defaults(self):
        for old, new in ((",bpf", ""), ("selinux,", ""), ("baseband_guard", "baseband_guard_disabled"), ('"bbr3"', '"bbr"'),
                         ('"lz4kd"', '"lz4"'), ("CONFIG_ZRAM=y", "CONFIG_ZRAM=m")):
            with self.subTest(invalid=new), self.assertRaises(ValueError):
                verify.verify_config(self.config.replace(old, new))

    def test_old_protected_export_profile_rejected(self):
        for value in ("CONFIG_TRIM_UNUSED_KSYMS=y", "CONFIG_MODULE_SIG_PROTECT=y",
                      'CONFIG_MODULE_SIG_PROTECT_LIST="protected_module_names_list"',
                      "CONFIG_MODULE_FORCE_LOAD=y", "CONFIG_CFI_PERMISSIVE=y"):
            with self.subTest(unexpected=value), self.assertRaises(ValueError):
                verify.verify_config(self.config + value + "\n")

    def test_invalid_or_truncated_image(self):
        for bad in (self.data[1:], self.data.replace(b"6.12.38", b"6.12.380"), self.data[:-1],
                    self.data + self.data, self.data.replace(b"IKCFG_ST", b"IKCFG_XX")):
            with self.assertRaises(ValueError):
                verify.decode_image(bad)


if __name__ == "__main__":
    unittest.main()
