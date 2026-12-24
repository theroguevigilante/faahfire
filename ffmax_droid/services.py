from pathlib import Path


class UnsupportedInitError(RuntimeError):
    pass


SERVICE = "waydroid-container"
RUNIT_TARGET = "/etc/runit/sv/waydroid-container"
RUNIT_LINK = "/run/runit/service/waydroid-container"
SUPPORTED_INITS = ("systemd", "runit", "openrc")

RUNIT_RUN_CONTENT = "#!/bin/sh\nexec waydroid container start 2>&1\n"
RUNIT_FINISH_CONTENT = "#!/bin/sh\nwaydroid container stop\n"


def runit_service_files():
    return {"run": RUNIT_RUN_CONTENT, "finish": RUNIT_FINISH_CONTENT}


def create_runit_service_definition(root_runner, target):
    target = Path(target)
    root_runner.run(["mkdir", "-p", str(target)], check=True)
    for name, content in runit_service_files().items():
        path = target / name
        root_runner.run(["tee", str(path)], input_text=content, check=True)
        root_runner.run(["chmod", "755", str(path)], check=True)


def service_commands(init_name, action):
    if action not in ("enable", "start", "stop", "status"):
        raise ValueError(f"unsupported service action: {action!r}")
    if init_name == "systemd":
        if action in ("enable", "start"):
            return [["systemctl", "enable", "--now", SERVICE]]
        if action == "stop":
            return [["systemctl", "stop", SERVICE]]
        return [["systemctl", "is-active", "--quiet", SERVICE]]
    if init_name == "runit":
        if action == "enable":
            return [["ln", "-s", RUNIT_TARGET, RUNIT_LINK]]
        if action == "start":
            return [["sv", "start", SERVICE]]
        if action == "stop":
            return [["sv", "stop", SERVICE]]
        return [["sv", "status", SERVICE]]
    if init_name == "openrc":
        if action == "enable":
            return [["rc-update", "add", SERVICE, "default"]]
        if action == "start":
            return [["rc-service", SERVICE, "start"]]
        if action == "stop":
            return [["rc-service", SERVICE, "stop"]]
        return [["rc-service", SERVICE, "status"]]
    if init_name == "s6":
        raise UnsupportedInitError(
            "s6 is not supported by ffmax-droid-setup; start waydroid-container manually with s6 and re-run with --skip-services concepts documented in docs/FFMAX-DROID-SETUP.md")
    raise UnsupportedInitError(
        f"unsupported init system {init_name!r}; supported inits are systemd, runit, and openrc")


def parse_sv_status(text):
    return "run:" in text


def parse_service_status(init_name, result):
    if init_name == "runit":
        return parse_sv_status(result.stdout + result.stderr)
    return result.returncode == 0


class ServiceManager:
    def __init__(self, init_name, root_runner, logger=None, runit_target=None, runit_link=None):
        self.init_name = init_name
        self.root_runner = root_runner
        self.logger = logger
        self.runit_target = runit_target or RUNIT_TARGET
        self.runit_link = runit_link or RUNIT_LINK
        if init_name == "s6":
            raise UnsupportedInitError(
                "s6 is not supported by ffmax-droid-setup; manage waydroid-container with s6 manually")
        if init_name not in SUPPORTED_INITS:
            raise UnsupportedInitError(
                f"unsupported init system {init_name!r}; supported inits are systemd, runit, and openrc")

    def _run_commands(self, commands, check=True):
        result = None
        for command in commands:
            result = self.root_runner.run(command, check=False)
            if check and result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RuntimeError(f"service command failed: {' '.join(command)}\n{detail}")
        return result

    def ensure_enabled(self):
        if self.init_name == "systemd":
            return
        if self.init_name == "runit":
            target = Path(self.runit_target)
            link = Path(self.runit_link)
            if link.exists() or link.is_symlink():
                return
            if self.root_runner.dry_run:
                if not target.exists():
                    create_runit_service_definition(self.root_runner, target)
                self._run_commands(service_commands("runit", "enable"))
                return
            if not target.exists():
                create_runit_service_definition(self.root_runner, target)
            self.root_runner.run(["mkdir", "-p", str(link.parent)], check=True)
            self._run_commands([["ln", "-s", self.runit_target, self.runit_link]])
            return
        self._run_commands(service_commands(self.init_name, "enable"))

    def start(self):
        if self.init_name == "systemd":
            self._run_commands(service_commands("systemd", "start"))
            return
        self.ensure_enabled()
        self._run_commands(service_commands(self.init_name, "start"))

    def ensure_running(self):
        self.start()

    def stop(self):
        self._run_commands(service_commands(self.init_name, "stop"))

    def status(self):
        result = self.root_runner.run(service_commands(self.init_name, "status")[0])
        return parse_service_status(self.init_name, result)
