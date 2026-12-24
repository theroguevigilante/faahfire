import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffmax_droid import managers
from ffmax_droid.services import UnsupportedInitError, parse_sv_status, service_commands


class TestPackageCommands(unittest.TestCase):
    def test_pacman(self):
        cmd = managers.build_install_command("pacman", ["waydroid", "lxc"])
        self.assertEqual(cmd, ["pacman", "-S", "--needed", "--noconfirm", "waydroid", "lxc"])
        packages = managers.packages_for("pacman")
        self.assertEqual(packages[0], "waydroid")
        self.assertIn("python-gbinder", packages)
        self.assertIn("nftables", packages)

    def test_pacman_nvidia_base(self):
        packages = managers.packages_for("pacman", nvidia=True)
        self.assertEqual(packages[0], "waydroid-nvidia-bin")
        self.assertNotIn("waydroid", packages)

    def test_apt(self):
        cmd = managers.build_install_command("apt", managers.packages_for("apt"))
        self.assertEqual(cmd[:3], ["apt-get", "install", "-y"])
        self.assertIn("python3-gbinder", cmd)
        self.assertIn("ca-certificates", cmd)

    def test_dnf(self):
        cmd = managers.build_install_command("dnf", managers.packages_for("dnf"))
        self.assertEqual(cmd[:3], ["dnf", "install", "-y"])
        self.assertIn("android-tools", cmd)

    def test_zypper(self):
        cmd = managers.build_install_command("zypper", managers.packages_for("zypper"))
        self.assertEqual(cmd[:3], ["zypper", "--non-interactive", "install"])

    def test_installed_checks(self):
        self.assertEqual(managers.build_installed_check_command("pacman", "waydroid"), ["pacman", "-Q", "waydroid"])
        self.assertEqual(managers.build_installed_check_command("apt", "waydroid"), ["dpkg", "-s", "waydroid"])
        self.assertEqual(managers.build_installed_check_command("dnf", "waydroid"), ["rpm", "-q", "waydroid"])
        self.assertEqual(managers.build_installed_check_command("zypper", "waydroid"), ["rpm", "-q", "waydroid"])

    def test_apt_candidate_missing(self):
        self.assertTrue(managers.apt_candidate_missing("waydroid:\n  Candidate: (none)\n"))
        self.assertFalse(managers.apt_candidate_missing("waydroid:\n  Candidate: 1.5.0\n"))

    def test_git_and_venv_packages(self):
        for manager in ("pacman", "apt", "dnf", "zypper"):
            self.assertIn("git", managers.packages_for(manager), manager)
        for manager in ("apt", "dnf", "zypper"):
            packages = managers.packages_for(manager)
            self.assertIn("python3-venv", packages, manager)
            self.assertIn("python3-pip", packages, manager)
        pacman_packages = managers.packages_for("pacman")
        self.assertIn("python", pacman_packages)
        self.assertNotIn("python3-venv", pacman_packages)
        self.assertIn("git", managers.packages_for("pacman", nvidia=True))

    def test_unknown_manager(self):
        with self.assertRaises(ValueError):
            managers.build_install_command("emerge", ["waydroid"])


class TestServiceCommands(unittest.TestCase):
    def test_systemd(self):
        self.assertEqual(service_commands("systemd", "start"),
                         [["systemctl", "enable", "--now", "waydroid-container"]])
        self.assertEqual(service_commands("systemd", "enable"),
                         [["systemctl", "enable", "--now", "waydroid-container"]])
        self.assertEqual(service_commands("systemd", "stop"),
                         [["systemctl", "stop", "waydroid-container"]])
        self.assertEqual(service_commands("systemd", "status"),
                         [["systemctl", "is-active", "--quiet", "waydroid-container"]])

    def test_runit(self):
        self.assertEqual(service_commands("runit", "enable"),
                         [["ln", "-s", "/etc/runit/sv/waydroid-container", "/run/runit/service/waydroid-container"]])
        self.assertEqual(service_commands("runit", "start"), [["sv", "start", "waydroid-container"]])
        self.assertEqual(service_commands("runit", "stop"), [["sv", "stop", "waydroid-container"]])
        self.assertEqual(service_commands("runit", "status"), [["sv", "status", "waydroid-container"]])
        self.assertTrue(parse_sv_status("run: waydroid-container: (pid 123) 5s"))
        self.assertFalse(parse_sv_status("down: waydroid-container: 0s"))

    def test_openrc(self):
        self.assertEqual(service_commands("openrc", "enable"),
                         [["rc-update", "add", "waydroid-container", "default"]])
        self.assertEqual(service_commands("openrc", "start"),
                         [["rc-service", "waydroid-container", "start"]])
        self.assertEqual(service_commands("openrc", "stop"),
                         [["rc-service", "waydroid-container", "stop"]])
        self.assertEqual(service_commands("openrc", "status"),
                         [["rc-service", "waydroid-container", "status"]])

    def test_s6_and_unknown_error(self):
        for init_name in ("s6", "unknown", "bogus"):
            with self.assertRaises(UnsupportedInitError):
                service_commands(init_name, "start")


if __name__ == "__main__":
    unittest.main()
