import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffmax_droid import apk


def make_xapk(path, package="com.dts.freefiremax", include_base=True, include_config=True, manifest=True):
    with zipfile.ZipFile(path, "w") as archive:
        if manifest:
            archive.writestr("manifest.json", json.dumps({"package_name": package}))
        if include_base:
            archive.writestr("com.dts.freefiremax.apk", b"base")
        if include_config:
            archive.writestr("config.arm64_v8a.apk", b"config")
        archive.writestr("config.arm64_v8a.apk.sig", b"sig")


class TestXapkValidation(unittest.TestCase):
    def test_good_xapk(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            make_xapk(path)
            result = apk.validate_xapk(path)
            self.assertEqual(result["package_name"], "com.dts.freefiremax")

    def test_wrong_package(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            make_xapk(path, package="com.example.other")
            with self.assertRaises(RuntimeError):
                apk.validate_xapk(path)

    def test_missing_base(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            make_xapk(path, include_base=False)
            with self.assertRaises(RuntimeError):
                apk.validate_xapk(path)

    def test_missing_config(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            make_xapk(path, include_config=False)
            with self.assertRaises(RuntimeError):
                apk.validate_xapk(path)

    def test_missing_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            make_xapk(path, manifest=False)
            with self.assertRaises(RuntimeError):
                apk.validate_xapk(path)

    def test_not_a_zip(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "game.xapk"
            path.write_bytes(b"not zip")
            with self.assertRaises(RuntimeError):
                apk.validate_xapk(path)

    def test_split_ordering_base_first(self):
        names = ["config.arm64_v8a.apk", "config.mdpi.apk", "com.dts.freefiremax.apk", "icon.png"]
        ordered = apk.ordered_split_apks(names)
        self.assertEqual(ordered[0], "com.dts.freefiremax.apk")
        self.assertEqual(ordered[1], "config.arm64_v8a.apk")
        self.assertNotIn("icon.png", ordered)

    def test_parse_primary_cpu_abi(self):
        text = "    primaryCpuAbi=arm64-v8a\n    secondaryCpuAbi=null\n"
        self.assertEqual(apk.parse_primary_cpu_abi(text), "arm64-v8a")


if __name__ == "__main__":
    unittest.main()
