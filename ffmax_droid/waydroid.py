import configparser
import re
import time
from pathlib import Path

CFG_PATH = Path("/var/lib/waydroid/waydroid.cfg")
SYSCTL_PATH = Path("/etc/sysctl.d/99-ffmax-droid.conf")
SYSCTL_CONTENT = "net.ipv4.ip_forward = 1\n"
PERSIST_PROPS = [
    ("persist.waydroid.suspend", "false"),
    ("persist.waydroid.width", "1920"),
    ("persist.waydroid.height", "1080"),
    ("persist.waydroid.width_padding", "0"),
    ("persist.waydroid.height_padding", "0"),
]


def parse_cfg_text(text):
    parser = configparser.ConfigParser(strict=False)
    parser.optionxform = str
    parser.read_string(text)
    waydroid_section = dict(parser["waydroid"]) if parser.has_section("waydroid") else {}
    properties = dict(parser["properties"]) if parser.has_section("properties") else {}
    return {
        "nvidia_driver_mode": waydroid_section.get("nvidia_driver_mode"),
        "drm_device": waydroid_section.get("drm_device"),
        "waydroid": waydroid_section,
        "properties": properties,
    }


def read_cfg(path=CFG_PATH):
    path = Path(path)
    if not path.exists():
        return None
    return parse_cfg_text(path.read_text(encoding="utf-8", errors="replace"))


def parse_waydroid_status(text):
    state = "UNKNOWN"
    ip = None
    for line in text.splitlines():
        if "Session:" in line:
            value = line.split("Session:", 1)[1].strip().upper()
            if value.startswith("RUNNING"):
                state = "RUNNING"
            elif value.startswith("STOPPED"):
                state = "STOPPED"
        if "IP address:" in line:
            match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line.split("IP address:", 1)[1])
            if match:
                ip = match.group(1)
    return {"state": state, "ip": ip}


def parse_ufw_status(text):
    return "Status: active" in text


def ensure_waydroid_init(root_runner, cfg_path=CFG_PATH):
    if Path(cfg_path).exists():
        return False
    root_runner.run(["waydroid", "init", "-s", "VANILLA"], check=True)
    return True


def ensure_network_prereqs(root_runner, sysctl_path=SYSCTL_PATH, logger=None):
    root_runner.run(["tee", str(sysctl_path)], input_text=SYSCTL_CONTENT, check=True)
    root_runner.run(["sysctl", "-w", "net.ipv4.ip_forward=1"], check=True)
    status = root_runner.run(["ufw", "status"])
    if status.returncode != 0:
        if logger:
            logger.warning("ufw check skipped: %s", (status.stderr or status.stdout).strip())
        return
    if parse_ufw_status(status.stdout):
        root_runner.run(["ufw", "allow", "in", "on", "waydroid0"], check=True)
        root_runner.run(["ufw", "route", "allow", "in", "on", "waydroid0"], check=True)


def get_status(runner):
    result = runner.run(["waydroid", "status"])
    return parse_waydroid_status(result.stdout)


def start_session(runner):
    return runner.popen(["waydroid", "session", "start"])


def stop_session(runner):
    return runner.run(["waydroid", "session", "stop"])


def set_persist_props(runner, logger=None):
    ok = True
    for key, value in PERSIST_PROPS:
        result = runner.run(["waydroid", "prop", "set", key, value])
        if result.returncode != 0:
            ok = False
            if logger:
                logger.warning("could not set %s=%s: %s", key, value, (result.stderr or result.stdout).strip())
    return ok


def persist_props_action(state):
    return "set" if state == "RUNNING" else "start-session"


def wait_for_ip(runner, attempts=30, delay=1, sleep=time.sleep):
    for _ in range(attempts):
        status = get_status(runner)
        if status.get("ip"):
            return status["ip"]
        if delay:
            sleep(delay)
    return None


def ensure_persist_props(runner, logger=None, sleep=time.sleep):
    status = get_status(runner)
    if persist_props_action(status["state"]) == "set":
        return set_persist_props(runner, logger=logger)
    started = False
    try:
        start_session(runner)
        started = True
        ip = wait_for_ip(runner, sleep=sleep)
        if ip:
            wait_for_boot(runner, ip, sleep=sleep)
        return set_persist_props(runner, logger=logger)
    except (RuntimeError, OSError) as error:
        if logger:
            logger.warning("persist props skipped: %s", error)
        return False
    finally:
        if started:
            stop_session(runner)


def wait_for_boot(runner, ip, attempts=45, delay=1, sleep=time.sleep):
    if not ip:
        return False
    for _ in range(attempts):
        runner.run(["adb", "connect", f"{ip}:5555"])
        result = runner.run(["adb", "-s", f"{ip}:5555", "shell", "getprop", "sys.boot_completed"])
        if result.stdout.strip() == "1":
            return True
        if delay:
            sleep(delay)
    return False
