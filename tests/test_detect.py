import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffmax_droid import detect
from ffmax_droid import gpu
from ffmax_droid import translation
from ffmax_droid import waydroid


class TestOsDetection(unittest.TestCase):
    def test_arch_ids(self):
        for distro_id in ("arch", "artix", "manjaro", "endeavouros"):
            text = f'ID={distro_id}\n'
            self.assertEqual(detect.detect_package_manager(text), "pacman")

    def test_arch_like(self):
        self.assertEqual(detect.detect_package_manager('ID=garuda\nID_LIKE=arch\n'), "pacman")

    def test_debian_ubuntu(self):
        self.assertEqual(detect.detect_package_manager('ID=ubuntu\nID_LIKE=debian\n'), "apt")
        self.assertEqual(detect.detect_package_manager('ID=debian\n'), "apt")

    def test_fedora_rhel(self):
        self.assertEqual(detect.detect_package_manager('ID=fedora\n'), "dnf")
        self.assertEqual(detect.detect_package_manager('ID=rhel\nID_LIKE="fedora"\n'), "dnf")

    def test_opensuse_sles(self):
        self.assertEqual(detect.detect_package_manager('ID=opensuse-tumbleweed\n'), "zypper")
        self.assertEqual(detect.detect_package_manager('ID=sles\n'), "zypper")

    def test_binary_fallback(self):
        self.assertEqual(detect.detect_package_manager('ID=unknown\n', {"dnf"}), "dnf")
        self.assertEqual(detect.detect_package_manager('ID=unknown\n', {"apt-get"}), "apt")
        self.assertIsNone(detect.detect_package_manager('ID=unknown\n', set()))


class TestInitCpuWaylandBinder(unittest.TestCase):
    def test_init(self):
        self.assertEqual(detect.detect_init("systemd\n"), "systemd")
        self.assertEqual(detect.detect_init("runit\n"), "runit")
        self.assertEqual(detect.detect_init("runit-init\n"), "runit")
        self.assertEqual(detect.detect_init("openrc-init\n"), "openrc")
        self.assertEqual(detect.detect_init("init\n", has_run_runit=True), "runit")
        self.assertEqual(detect.detect_init("init\n", has_run_openrc=True), "openrc")
        self.assertEqual(detect.detect_init("s6-svscan\n"), "s6")
        self.assertEqual(detect.detect_init("s6-init\n"), "s6")
        self.assertEqual(detect.detect_init("init\n"), "unknown")
        self.assertEqual(detect.detect_init("bogus\n"), "unknown")

    def test_cpu(self):
        self.assertEqual(detect.parse_cpu_vendor("vendor_id\t: GenuineIntel\n"), "intel")
        self.assertEqual(detect.parse_cpu_vendor("vendor_id\t: AuthenticAMD\n"), "amd")
        self.assertEqual(detect.parse_cpu_vendor("vendor_id\t: Other\n"), "unknown")
        self.assertEqual(detect.parse_cpu_vendor(""), "unknown")

    def test_wayland(self):
        self.assertTrue(detect.is_wayland({"WAYLAND_DISPLAY": "wayland-1"}))
        self.assertTrue(detect.is_wayland({"XDG_SESSION_TYPE": "wayland"}))
        self.assertFalse(detect.is_wayland({"XDG_SESSION_TYPE": "x11"}))
        self.assertFalse(detect.is_wayland({}))

    def test_binder(self):
        self.assertTrue(detect.binder_available(["/dev/binderfs"]))
        self.assertTrue(detect.binder_available(["/dev/binder"]))
        self.assertTrue(detect.binder_available(["/dev/anbox-binder"]))
        self.assertFalse(detect.binder_available(["/dev/null"]))


class TestGpuDetectionAndAuto(unittest.TestCase):
    def test_detect_gpus_from_drivers(self):
        gpus = detect.detect_gpus({"renderD128": "i915", "renderD129": "nvidia"})
        self.assertEqual(gpus, [{"node": "renderD128", "driver": "i915"},
                                {"node": "renderD129", "driver": "nvidia"}])

    def test_auto_intel_and_amd_before_nvidia(self):
        self.assertEqual(gpu.decide_gpu_mode(None, [{"driver": "i915"}, {"driver": "nvidia"}]), "intel")
        self.assertEqual(gpu.decide_gpu_mode(None, [{"driver": "amdgpu"}]), "amd")
        self.assertEqual(gpu.decide_gpu_mode(None, [{"driver": "xe"}]), "intel")

    def test_auto_nvidia_only(self):
        self.assertEqual(gpu.decide_gpu_mode(None, [{"driver": "nvidia"}]), "nvidia")

    def test_auto_mesa_fallback(self):
        self.assertEqual(gpu.decide_gpu_mode(None, []), "mesa")

    def test_existing_nvidia_config_preserved(self):
        cfg = {"nvidia_driver_mode": "nvidia-prolapse", "drm_device": "/dev/dri/renderD129", "properties": {}}
        self.assertTrue(gpu.is_nvidia_configured(cfg))
        self.assertEqual(gpu.decide_gpu_mode(cfg, [{"driver": "i915"}]), "nvidia")

    def test_all_nvidia_modes_count_as_configured(self):
        for mode in ("venus", "nvidia-prolapse", "glibc-shim"):
            cfg = {"nvidia_driver_mode": mode, "drm_device": "/dev/dri/renderD129"}
            self.assertTrue(gpu.is_nvidia_configured(cfg), mode)

    def test_incomplete_nvidia_config_not_configured(self):
        self.assertFalse(gpu.is_nvidia_configured({"nvidia_driver_mode": "venus"}))
        self.assertFalse(gpu.is_nvidia_configured({"drm_device": "/dev/dri/renderD129"}))
        self.assertFalse(gpu.is_nvidia_configured(None))

    def test_explicit_overrides(self):
        cfg = {"nvidia_driver_mode": "venus", "drm_device": "/dev/dri/renderD1"}
        self.assertEqual(gpu.decide_gpu_mode(cfg, [], "mesa"), "mesa")
        self.assertEqual(gpu.decide_gpu_mode(None, [], "nvidia"), "nvidia")
        self.assertEqual(gpu.decide_gpu_mode(None, [], "intel"), "intel")

    def test_systemctl_shim_behaviour_text(self):
        shim = gpu.SYSTEMCTL_SHIM
        self.assertIn("waydroid-container.service", shim)
        self.assertIn("exit 1", shim)
        self.assertIn("sv start waydroid-container", shim)
        self.assertIn("sv stop waydroid-container", shim)
        self.assertIn("systemd-only", shim)


class TestWaydroidParsing(unittest.TestCase):
    def test_parse_cfg(self):
        cfg = waydroid.parse_cfg_text(
            "[waydroid]\ndrm_device = /dev/dri/renderD129\nnvidia_driver_mode = venus\n\n"
            "[properties]\nro.dalvik.vm.native.bridge = libndk_translation.so\n")
        self.assertEqual(cfg["nvidia_driver_mode"], "venus")
        self.assertEqual(cfg["drm_device"], "/dev/dri/renderD129")
        self.assertEqual(translation.installed_translation(cfg), "libndk")

    def test_installed_translation_houdini(self):
        cfg = {"properties": {"ro.dalvik.vm.native.bridge": "libhoudini.so"}}
        self.assertEqual(translation.installed_translation(cfg), "libhoudini")
        self.assertTrue(translation.is_translation_installed(cfg, "intel"))
        self.assertFalse(translation.is_translation_installed(cfg, "amd"))
        self.assertIsNone(translation.installed_translation(None))

    def test_translation_for_cpu(self):
        self.assertEqual(translation.translation_for_cpu("intel"), "libhoudini")
        self.assertEqual(translation.translation_for_cpu("amd"), "libndk")
        with self.assertRaises(RuntimeError):
            translation.translation_for_cpu("unknown")

    def test_parse_status(self):
        parsed = waydroid.parse_waydroid_status("Session: RUNNING\nIP address: 192.168.240.112\n")
        self.assertEqual(parsed, {"state": "RUNNING", "ip": "192.168.240.112"})
        parsed = waydroid.parse_waydroid_status("Session: STOPPED\n")
        self.assertEqual(parsed["state"], "STOPPED")
        self.assertIsNone(parsed["ip"])

    def test_parse_ufw(self):
        self.assertTrue(waydroid.parse_ufw_status("Status: active\n"))
        self.assertFalse(waydroid.parse_ufw_status("Status: inactive\n"))


if __name__ == "__main__":
    unittest.main()
