import glob
import os
import platform
import re
import shutil
from pathlib import Path


def parse_os_release(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _id_and_likes(os_release):
    distro_id = (os_release.get("ID") or "").lower()
    likes = (os_release.get("ID_LIKE") or "").lower().split()
    return distro_id, likes


def detect_package_manager(os_release_text, available_binaries=()):
    available = set(available_binaries)
    distro_id, likes = _id_and_likes(parse_os_release(os_release_text))
    like_set = set(likes)
    if distro_id in ("arch", "artix", "manjaro", "endeavouros") or "arch" in like_set:
        return "pacman"
    if distro_id in ("debian", "ubuntu") or like_set & {"debian", "ubuntu"}:
        return "apt"
    if distro_id in ("fedora", "rhel", "centos", "rocky", "almalinux") or like_set & {"fedora", "rhel"}:
        return "dnf"
    if distro_id.startswith("opensuse") or distro_id in ("sles", "suse") or like_set & {"sles", "opensuse", "suse"}:
        return "zypper"
    for binary, manager in (("pacman", "pacman"), ("apt-get", "apt"), ("dnf", "dnf"), ("zypper", "zypper")):
        if binary in available:
            return manager
    return None


def detect_init(comm, has_run_runit=False, has_run_openrc=False):
    comm = (comm or "").strip().lower()
    if comm == "systemd":
        return "systemd"
    if comm in ("runit", "runit-init"):
        return "runit"
    if comm == "openrc-init":
        return "openrc"
    if comm in ("s6-svscan", "s6-init", "s6"):
        return "s6"
    if comm == "init" and has_run_runit:
        return "runit"
    if comm == "init" and has_run_openrc:
        return "openrc"
    return "unknown"


def parse_cpu_vendor(cpuinfo_text):
    match = re.search(r"^vendor_id\s*:\s*(\S+)", cpuinfo_text, re.MULTILINE)
    if not match:
        return "unknown"
    vendor = match.group(1)
    if vendor == "GenuineIntel":
        return "intel"
    if vendor == "AuthenticAMD":
        return "amd"
    return "unknown"


def is_wayland(env):
    if env.get("WAYLAND_DISPLAY"):
        return True
    return env.get("XDG_SESSION_TYPE") == "wayland"


def binder_available(existing_paths):
    paths = [str(p) for p in existing_paths]
    if "/dev/binderfs" in paths:
        return True
    for path in paths:
        if path == "/dev/anbox-binder" or os.path.basename(path).startswith("binder"):
            if path.startswith("/dev/"):
                return True
    return False


def detect_gpus(drivers_by_render):
    gpus = []
    for node in sorted(drivers_by_render, key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)]):
        driver = drivers_by_render[node]
        if driver:
            gpus.append({"node": node, "driver": os.path.basename(driver.rstrip("/"))})
    return gpus


def driver_names(gpus):
    names = []
    for gpu in gpus or []:
        if isinstance(gpu, dict):
            names.append(gpu.get("driver", ""))
        else:
            names.append(str(gpu))
    return [name for name in names if name]


def read_os_release(path="/etc/os-release"):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def available_manager_binaries(which=shutil.which):
    return {name for name in ("pacman", "apt-get", "dnf", "zypper") if which(name)}


def read_package_manager():
    return detect_package_manager(read_os_release(), available_manager_binaries())


def read_init():
    try:
        comm = Path("/proc/1/comm").read_text(encoding="utf-8", errors="replace")
    except OSError:
        comm = ""
    return detect_init(comm, Path("/run/runit").exists(), Path("/run/openrc").exists())


def read_cpu():
    try:
        return parse_cpu_vendor(Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return "unknown"


def read_machine():
    return platform.machine()


def read_gpus(drm_dir="/sys/class/drm"):
    drivers = {}
    for device in sorted(Path(drm_dir).glob("renderD*")):
        driver_link = device / "device" / "driver"
        try:
            drivers[device.name] = os.path.basename(os.readlink(driver_link))
        except OSError:
            continue
    return detect_gpus(drivers)


def read_nvidia_modeset(path="/sys/module/nvidia_drm/parameters/modeset"):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def read_binder_available():
    candidates = set()
    if Path("/dev/binderfs").is_dir():
        candidates.add("/dev/binderfs")
    candidates.update(glob.glob("/dev/binder*"))
    candidates.add("/dev/anbox-binder")
    existing = [p for p in candidates if os.path.exists(p)]
    return binder_available(existing)
