import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "ffmax-droid-setup")


def run_cli(args, home):
    env = dict(os.environ)
    env["HOME"] = str(home)
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("XDG_SESSION_TYPE", None)
    env["PYTHONPATH"] = ROOT
    return subprocess.run([sys.executable, SCRIPT] + args, cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=60)


class TestCliSubprocess(unittest.TestCase):
    def test_help(self):
        with tempfile.TemporaryDirectory() as temp:
            result = run_cli(["--help"], Path(temp))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--dry-run", result.stdout)
            self.assertIn("--doctor", result.stdout)
            self.assertIn("--uninstall", result.stdout)
            self.assertIn("--gpu", result.stdout)

    def test_version(self):
        with tempfile.TemporaryDirectory() as temp:
            result = run_cli(["--version"], Path(temp))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("ffmax-droid-setup 0.1.0", result.stdout)

    def test_dry_run_no_wayland_no_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            result = run_cli(["--dry-run"], home)
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertIn("[dry-run]", output)
            self.assertIn("WARN:", output)
            # dry-run must never write files under the (temp) HOME
            created = [p for p in home.rglob("*")]
            self.assertEqual(created, [], f"dry-run wrote files: {created}")

    def test_doctor_and_uninstall_without_root_tools(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home"
            empty_path = Path(temp) / "bin"
            empty_path.mkdir()
            env = dict(os.environ)
            env["HOME"] = str(home)
            env["PATH"] = str(empty_path)
            env["PYTHONPATH"] = ROOT
            env.pop("WAYLAND_DISPLAY", None)
            env.pop("XDG_SESSION_TYPE", None)
            doctor = subprocess.run([sys.executable, SCRIPT, "--doctor"], cwd=ROOT, env=env,
                                    capture_output=True, text=True, timeout=60)
            output = doctor.stdout + doctor.stderr
            self.assertNotIn("privilege escalation", output)
            self.assertIn("package manager", output)
            uninstall = subprocess.run([sys.executable, SCRIPT, "--uninstall", "--dry-run"], cwd=ROOT, env=env,
                                       capture_output=True, text=True, timeout=60)
            self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
            self.assertNotIn("privilege escalation", uninstall.stdout + uninstall.stderr)

    def test_doctor_uninstall_exclusive(self):
        with tempfile.TemporaryDirectory() as temp:
            result = run_cli(["--doctor", "--uninstall"], Path(temp))
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
