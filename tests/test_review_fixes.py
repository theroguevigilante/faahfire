import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffmax_droid import apk, gpu, helper, launcher, translation, util, waydroid
from ffmax_droid.cli import build_dry_run_plan, build_step_plan, is_nvidia_bin_installed
from ffmax_droid.services import ServiceManager, runit_service_files


def result(stdout="", returncode=0):
    return type("R", (), {"returncode": returncode, "stdout": stdout, "stderr": ""})()


class FakeRunner:
    def __init__(self, handler=None, dry_run=False):
        self.handler = handler
        self.dry_run = dry_run
        self.calls = []
        self.popen_calls = []

    def run(self, command, cwd=None, env=None, input_text=None, check=False):
        command = [str(part) for part in command]
        self.calls.append({"command": command, "cwd": cwd, "env": env, "input_text": input_text})
        if self.handler:
            return self.handler(command)
        return result()

    def popen(self, command, cwd=None, env=None):
        self.popen_calls.append([str(part) for part in command])
        return object()


class StopStub:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class TestDataHomePaths(unittest.TestCase):
    def test_paths_under_temp_home(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            base = home / ".local" / "share" / "ffmax-droid"
            self.assertEqual(util.data_home(home), base)
            self.assertEqual(util.default_log_path(home), base / "setup.log")
            self.assertEqual(helper.downloads_dir(home), base / "downloads")
            self.assertEqual(helper.appdir_path(home), base / "AppDir")
            self.assertEqual(translation.default_clone_dir(home), base / "waydroid_script")
            self.assertEqual(apk.downloads_dir(home), base / "downloads")


class TestTranslationFixes(unittest.TestCase):
    def test_libndk_bridge_value(self):
        cfg = {"properties": {"ro.dalvik.vm.native.bridge": "libndk_translation.so"}}
        self.assertEqual(translation.installed_translation(cfg), "libndk")
        self.assertTrue(translation.is_translation_installed(cfg, "amd"))

    def test_build_install_command_absolute(self):
        with tempfile.TemporaryDirectory() as temp:
            clone = Path(temp) / "waydroid_script"
            command = translation.build_translation_install_command(clone, "libhoudini")
            self.assertEqual(command, [str(clone / "venv" / "bin" / "python3"),
                                       str(clone / "main.py"), "install", "libhoudini"])

    def test_should_checkout(self):
        self.assertFalse(translation.should_checkout(translation.SCRIPT_COMMIT))
        self.assertTrue(translation.should_checkout("deadbeef"))
        self.assertTrue(translation.should_checkout(""))

    def test_clone_fetches_before_checkout_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            clone = Path(temp) / "clone"
            (clone / ".git").mkdir(parents=True)
            runner = FakeRunner(lambda cmd: result(translation.SCRIPT_COMMIT + "\n")
                                if "rev-parse" in cmd else result())
            translation.ensure_script_clone(runner, clone)
            commands = [" ".join(call["command"]) for call in runner.calls]
            self.assertTrue(any("fetch origin" in c for c in commands))
            self.assertFalse(any("checkout" in c for c in commands))
            self.assertLess(next(i for i, c in enumerate(commands) if "fetch" in c),
                            next(i for i, c in enumerate(commands) if "rev-parse" in c))

    def test_clone_checkouts_when_head_differs(self):
        with tempfile.TemporaryDirectory() as temp:
            clone = Path(temp) / "clone"
            (clone / ".git").mkdir(parents=True)
            runner = FakeRunner(lambda cmd: result("othercommit\n")
                                if "rev-parse" in cmd else result())
            translation.ensure_script_clone(runner, clone)
            commands = [" ".join(call["command"]) for call in runner.calls]
            self.assertTrue(any("fetch origin" in c for c in commands))
            self.assertTrue(any(f"checkout {translation.SCRIPT_COMMIT}" in c for c in commands))


class TestGpuInitHandling(unittest.TestCase):
    def test_validate_rejects_openrc(self):
        with self.assertRaises(RuntimeError) as caught:
            gpu.validate_nvidia_prerequisites("pacman", "openrc", "Y", [{"driver": "nvidia"}])
        self.assertIn("needs systemd or runit", str(caught.exception))

    def test_systemd_runs_without_shim(self):
        runner = FakeRunner()
        services = StopStub()
        gpu.run_nvidia_setup(runner, services, "systemd")
        self.assertTrue(services.stopped)
        self.assertEqual(len(runner.calls), 1)
        self.assertIsNone(runner.calls[0]["env"])
        self.assertIn("waydroid-nvidia-setup", runner.calls[0]["command"][0])

    def test_runit_runs_with_shim(self):
        runner = FakeRunner()
        gpu.run_nvidia_setup(runner, StopStub(), "runit")
        self.assertEqual(len(runner.calls), 1)
        env = runner.calls[0]["env"]
        self.assertIsNotNone(env)
        self.assertIn("ffmax-systemctl-shim", env["PATH"])

    def test_openrc_run_nvidia_setup_raises(self):
        with self.assertRaises(RuntimeError):
            gpu.run_nvidia_setup(FakeRunner(), StopStub(), "openrc")


class TestStepPlan(unittest.TestCase):
    def test_pacman_nvidia_package_before_init_and_service(self):
        plan = build_step_plan("pacman", "nvidia")
        self.assertLess(plan.index("nvidia-package"), plan.index("waydroid-init"))
        self.assertLess(plan.index("nvidia-package"), plan.index("service-start"))
        self.assertLess(plan.index("packages"), plan.index("nvidia-package"))

    def test_other_combinations_have_no_nvidia_package_step(self):
        for family, mode in (("pacman", "mesa"), ("pacman", "auto"), ("apt", "nvidia"), ("dnf", "mesa")):
            self.assertNotIn("nvidia-package", build_step_plan(family, mode))


class TestPersistPropsEnsure(unittest.TestCase):
    def test_action_decision(self):
        self.assertEqual(waydroid.persist_props_action("RUNNING"), "set")
        self.assertEqual(waydroid.persist_props_action("STOPPED"), "start-session")

    def test_running_session_sets_without_temp_session(self):
        def handler(cmd):
            if cmd[:2] == ["waydroid", "status"]:
                return result("Session: RUNNING\nIP address: 192.168.240.112\n")
            return result()
        runner = FakeRunner(handler)
        self.assertTrue(waydroid.ensure_persist_props(runner, sleep=lambda s: None))
        self.assertEqual(runner.popen_calls, [])
        prop_calls = [c for c in runner.calls if c["command"][:3] == ["waydroid", "prop", "set"]]
        self.assertEqual(len(prop_calls), len(waydroid.PERSIST_PROPS))
        self.assertFalse(any("session" in c["command"] and "stop" in c["command"] for c in runner.calls))

    def test_stopped_session_temp_session_stopped_afterwards(self):
        state = {"status_calls": 0}

        def handler(cmd):
            if cmd[:2] == ["waydroid", "status"]:
                state["status_calls"] += 1
                if state["status_calls"] == 1:
                    return result("Session: STOPPED\n")
                return result("Session: RUNNING\nIP address: 192.168.240.112\n")
            if "getprop" in cmd:
                return result("1\n")
            return result()

        runner = FakeRunner(handler)
        self.assertTrue(waydroid.ensure_persist_props(runner, sleep=lambda s: None))
        self.assertEqual(runner.popen_calls, [["waydroid", "session", "start"]])
        self.assertTrue(any(c["command"] == ["waydroid", "session", "stop"] for c in runner.calls))
        self.assertTrue(any(c["command"][:3] == ["waydroid", "prop", "set"] for c in runner.calls))


class TestApkFixes(unittest.TestCase):
    def _make_xapk(self, path, split_apks=()):
        with zipfile.ZipFile(path, "w") as archive:
            manifest = {"package_name": "com.dts.freefiremax", "split_apks": list(split_apks)}
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("com.dts.freefiremax.apk", b"base")
            archive.writestr("config.arm64_v8a.apk", b"arm64")
            archive.writestr("config.mdpi.apk", b"mdpi")
            archive.writestr("config.xxhdpi.apk", b"xxhdpi")
            archive.writestr("sub/evil.apk", b"evil")
            archive.writestr("icon.png", b"icon")

    def test_extract_only_wanted_root_apks(self):
        with tempfile.TemporaryDirectory() as temp:
            xapk = Path(temp) / "game.xapk"
            self._make_xapk(xapk, split_apks=["config.mdpi.apk", "../evil.apk"])
            manifest = apk.validate_xapk(xapk)
            dest = Path(temp) / "out"
            extracted = apk.extract_split_apks(xapk, manifest, dest)
            self.assertEqual([p.name for p in extracted],
                             ["com.dts.freefiremax.apk", "config.arm64_v8a.apk", "config.mdpi.apk"])
            self.assertEqual((dest / "config.mdpi.apk").read_bytes(), b"mdpi")
            self.assertFalse((dest / "evil.apk").exists())
            self.assertFalse((dest / "config.xxhdpi.apk").exists())

    def test_adb_command_includes_serial(self):
        self.assertEqual(apk.adb_command("192.168.240.112", "install-multiple", "-r", "a.apk"),
                         ["adb", "-s", "192.168.240.112:5555", "install-multiple", "-r", "a.apk"])
        self.assertEqual(apk.adb_command(None, "install-multiple"), ["adb", "install-multiple"])

    def test_download_failure_removes_part(self):
        with tempfile.TemporaryDirectory() as temp:
            runner = FakeRunner(lambda cmd: result(returncode=1))
            with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
                with self.assertRaises(RuntimeError):
                    apk.download_xapk(Path(temp), runner)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_install_running_session_uses_serial_and_returns_not_started(self):
        def handler(cmd):
            if cmd[:2] == ["waydroid", "status"]:
                return result("Session: RUNNING\nIP address: 192.168.240.112\n")
            if "getprop" in cmd:
                return result("1\n")
            if "dumpsys" in cmd:
                return result("primaryCpuAbi=arm64-v8a\n")
            return result()

        with tempfile.TemporaryDirectory() as temp:
            xapk = Path(temp) / "game.xapk"
            self._make_xapk(xapk)
            runner = FakeRunner(handler)
            started = apk.install_xapk(xapk, runner, Path(temp), sleep=lambda s: None)
            self.assertFalse(started)
            adb_calls = [c["command"] for c in runner.calls if c["command"][0] == "adb"]
            self.assertTrue(adb_calls)
            for command in adb_calls:
                if command[1:2] in (["keygen"], ["connect"]):
                    continue
                self.assertIn("-s", command)
                self.assertIn("192.168.240.112:5555", command)
            self.assertTrue(any("install-multiple" in c for c in adb_calls))
            self.assertTrue(any(c["command"][:3] == ["waydroid", "prop", "set"] for c in runner.calls))


class TestRunitServiceCreation(unittest.TestCase):
    def test_service_file_contents(self):
        files = runit_service_files()
        self.assertEqual(files["run"], "#!/bin/sh\nexec waydroid container start 2>&1\n")
        self.assertEqual(files["finish"], "#!/bin/sh\nwaydroid container stop\n")

    def test_missing_definition_created_via_runner(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "sv" / "waydroid-container"
            link = Path(temp) / "run" / "waydroid-container"
            runner = FakeRunner()
            manager = ServiceManager("runit", runner, runit_target=str(target), runit_link=str(link))
            manager.ensure_enabled()
            tee_inputs = {Path(c["command"][1]).name: c["input_text"]
                          for c in runner.calls if c["command"][0] == "tee"}
            self.assertEqual(tee_inputs["run"], runit_service_files()["run"])
            self.assertEqual(tee_inputs["finish"], runit_service_files()["finish"])
            chmod_calls = [c["command"] for c in runner.calls if c["command"][0] == "chmod"]
            self.assertTrue(any("755" in c for c in chmod_calls))
            self.assertTrue(any(c["command"][0] == "ln" for c in runner.calls))

    def test_dry_run_creates_nothing(self):
        from ffmax_droid.util import Runner
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "sv" / "waydroid-container"
            link = Path(temp) / "run" / "waydroid-container"
            manager = ServiceManager("runit", Runner(dry_run=True), runit_target=str(target), runit_link=str(link))
            manager.ensure_enabled()
            self.assertFalse(target.exists())
            self.assertFalse(link.exists() or link.is_symlink())


class TestEnsureHelperSkipsDownload(unittest.TestCase):
    def test_existing_appdir_no_download(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            appdir = helper.appdir_path(home)
            window = appdir / helper.WINDOW_PATH
            viewport = appdir / helper.VIEWPORT_PATH
            window.parent.mkdir(parents=True, exist_ok=True)
            viewport.parent.mkdir(parents=True, exist_ok=True)
            window.write_text(helper.OLD_RESIZABLE + "\n" + helper.OLD_FULLSCREEN + "\n", encoding="utf-8")
            viewport.write_text(helper.OLD_OFFLOAD + "\n", encoding="utf-8")
            with mock.patch.object(helper, "download_helper",
                                   side_effect=AssertionError("download must not be called")) as download:
                result = helper.ensure_helper(object(), home=home, logger=None)
            self.assertEqual(result, appdir)
            download.assert_not_called()
            self.assertIn(helper.NEW_RESIZABLE, window.read_text(encoding="utf-8"))
            self.assertIn(helper.NEW_OFFLOAD, viewport.read_text(encoding="utf-8"))


class TestEnsureVenvPipArgv(unittest.TestCase):
    def test_pip_command_absolute(self):
        with tempfile.TemporaryDirectory() as temp:
            clone = Path(temp) / "clone"
            clone.mkdir()
            runner = FakeRunner()
            translation.ensure_venv(runner, clone)
            commands = [call["command"] for call in runner.calls]
            self.assertIn([str(clone / "venv" / "bin" / "pip"), "install", "-r",
                           str(clone / "requirements.txt")], commands)


LEGACY_LAUNCHER = """#!/usr/bin/env bash
set -u
EMULATOR_PATTERN="waydroid-helper --emulator"
say() { printf '[ffmax-droid] %s\\n' "$*"; }
mmsg dispatch "tag,3" "client,1" >/dev/null 2>&1 || true
"""


class TestLauncherOverwriteGuards(unittest.TestCase):
    def _write_target(self, home, content):
        target = launcher.launcher_path(home)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def test_refuses_foreign_file_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            target = self._write_target(home, "#!/bin/sh\necho mine\n")
            with self.assertRaises(RuntimeError):
                launcher.ensure_launcher(home)
            self.assertEqual(target.read_text(encoding="utf-8"), "#!/bin/sh\necho mine\n")

    def test_overwrites_our_marker_file(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            target = self._write_target(home, "#!/usr/bin/env bash\n# generated by ffmax-droid-setup\necho old\n")
            launcher.ensure_launcher(home)
            self.assertIn("# generated by ffmax-droid-setup", target.read_text(encoding="utf-8"))

    def test_overwrites_legacy_signature_file(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            target = self._write_target(home, LEGACY_LAUNCHER)
            self.assertTrue(launcher.is_legacy_launcher(target))
            launcher.ensure_launcher(home)
            self.assertIn("# generated by ffmax-droid-setup", target.read_text(encoding="utf-8"))

    def test_partial_signature_refused_untouched(self):
        partial = ('#!/usr/bin/env bash\nEMULATOR_PATTERN="waydroid-helper --emulator"\n'
                   "say() { printf '[ffmax-droid] %s\\n' \"$*\"; }\n")
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            target = self._write_target(home, partial)
            self.assertFalse(launcher.is_legacy_launcher(target))
            with self.assertRaises(RuntimeError):
                launcher.ensure_launcher(home)
            self.assertEqual(target.read_text(encoding="utf-8"), partial)


class TestDryRunNvidiaBinStep(unittest.TestCase):
    def _ctx(self):
        return {"family": "pacman", "init": "runit", "cfg": None, "cpu": "intel", "gpus": []}

    def test_installed_branch_skips_aur(self):
        from types import SimpleNamespace
        args = SimpleNamespace(skip_apk=False, xapk=None)
        steps = build_dry_run_plan(self._ctx(), args, "nvidia", nvidia_bin_installed=True)
        self.assertTrue(any("waydroid-nvidia-bin already installed, skipping AUR install" in s for s in steps))
        self.assertFalse(any("install AUR package" in s for s in steps))

    def test_not_installed_branch_shows_aur(self):
        from types import SimpleNamespace
        args = SimpleNamespace(skip_apk=False, xapk=None)
        steps = build_dry_run_plan(self._ctx(), args, "nvidia", nvidia_bin_installed=False)
        self.assertTrue(any("install AUR package as user" in s for s in steps))

    def test_is_nvidia_bin_installed_with_injected_runner(self):
        self.assertTrue(is_nvidia_bin_installed(FakeRunner(lambda cmd: result(returncode=0))))
        self.assertFalse(is_nvidia_bin_installed(FakeRunner(lambda cmd: result(returncode=1))))

        class RaisingRunner:
            def run(self, command, **kwargs):
                raise FileNotFoundError("pacman missing")

        self.assertFalse(is_nvidia_bin_installed(RaisingRunner()))


if __name__ == "__main__":
    unittest.main()
