import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffmax_droid import helper

WINDOW_FIXTURE = '''        self.set_resizable(False)
        remembered = self.preferences.get_int("emulator-window-width")
        self._set_width(remembered)
'''

FULLSCREEN_FIXTURE = '''        if not fullscreen:
            self.set_resizable(False)
            self._set_width(self.windowed_width)
        self._update_resize_handles()
'''

VIEWPORT_FIXTURE = '''        self.can_offload = (
            hasattr(Gtk, "GraphicsOffload")
            and is_wayland(self.get_display())
        )
        self.compositor = compositor
'''


def write_fixture_appdir(root):
    window = root / helper.WINDOW_PATH
    viewport = root / helper.VIEWPORT_PATH
    window.parent.mkdir(parents=True, exist_ok=True)
    viewport.parent.mkdir(parents=True, exist_ok=True)
    window.write_text(WINDOW_FIXTURE + FULLSCREEN_FIXTURE, encoding="utf-8")
    viewport.write_text(VIEWPORT_FIXTURE, encoding="utf-8")
    return window, viewport


class TestHelperPatches(unittest.TestCase):
    def test_apply_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            window, viewport = write_fixture_appdir(root)
            changed = helper.apply_patches(root)
            self.assertEqual(len(changed), 2)
            window_text = window.read_text(encoding="utf-8")
            self.assertIn('self.set_resizable(True)\n        remembered =', window_text)
            self.assertIn("if fullscreen:\n            self.set_resizable(True)\n            self.viewport.set_size_request(-1, -1)\n        else:", window_text)
            self.assertNotIn("if not fullscreen:", window_text)
            self.assertEqual(viewport.read_text(encoding="utf-8").strip().splitlines()[0],
                             "self.can_offload = False")
            changed_again = helper.apply_patches(root)
            self.assertEqual(changed_again, [])
            self.assertEqual(window.read_text(encoding="utf-8"), window_text)

    def test_missing_target_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            window, _viewport = write_fixture_appdir(root)
            window.write_text("nothing relevant\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                helper.apply_patches(root)

    def test_patch_files_match_replacements(self):
        data_dir = Path(__file__).resolve().parent.parent / "ffmax_droid" / "data" / "patches"
        window_patch = (data_dir / "emulator_window.py.patch").read_text(encoding="utf-8")
        viewport_patch = (data_dir / "emulator_viewport.py.patch").read_text(encoding="utf-8")
        self.assertTrue(window_patch.startswith("--- a/share/waydroid-helper/"))
        self.assertTrue(viewport_patch.startswith("--- a/share/waydroid-helper/"))
        for old, new in ((helper.OLD_RESIZABLE, helper.NEW_RESIZABLE),
                         (helper.OLD_FULLSCREEN, helper.NEW_FULLSCREEN)):
            for line in old.splitlines():
                if line not in new.splitlines():
                    self.assertIn("-" + line, window_patch)
            for line in new.splitlines():
                if line not in old.splitlines():
                    self.assertIn("+" + line, window_patch)
        for line in helper.OLD_OFFLOAD.splitlines():
            if line not in helper.NEW_OFFLOAD.splitlines():
                self.assertIn("-" + line, viewport_patch)
        self.assertIn("+" + helper.NEW_OFFLOAD, viewport_patch)

    def test_sha256_verify(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "file.bin"
            path.write_bytes(b"hello")
            digest = helper.sha256_file(path)
            self.assertTrue(helper.verify_sha256(path, digest))
            self.assertFalse(helper.verify_sha256(path, "0" * 64))


if __name__ == "__main__":
    unittest.main()
