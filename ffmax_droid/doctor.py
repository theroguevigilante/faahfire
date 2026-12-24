import shutil
from pathlib import Path

from . import detect
from . import gpu as gpu_module
from . import helper as helper_module
from . import launcher as launcher_module
from . import translation as translation_module
from . import waydroid as waydroid_module
from .util import data_home

OK = "OK"
WARN = "WARN"
FAIL = "FAIL"


def _helper_patched(appdir):
    appdir = Path(appdir)
    if not appdir.exists():
        return WARN, "Waydroid Helper AppDir missing"
    for relative, replacements in helper_module.PATCHES:
        path = appdir / relative
        if not path.exists():
            return WARN, f"helper file missing: {path}"
        text = path.read_text(encoding="utf-8", errors="replace")
        for old, new in replacements:
            if old in text:
                return FAIL, f"unpatched helper file: {relative}"
            if new not in text:
                return WARN, f"helper patch state unclear in {relative}"
    return OK, "helper patches applied"


def _keymap_seeded(home):
    home = Path(home)
    missing = []
    for package in launcher_module.KEYMAP_PACKAGES:
        active = home / ".config" / "waydroid-helper" / "profiles" / package / "keyboard" / "active"
        if not active.exists():
            missing.append(package)
    if missing:
        return WARN, f"missing keymap profile for {', '.join(missing)}"
    return OK, "keymap profiles seeded"


def run_doctor(home=None, family=None, init_name=None, cpu=None, machine=None,
               wayland=None, binder=None, cfg=None, gpus=None, gpu_mode=None,
               runner=None, logger=None):
    home = Path(home) if home else Path.home()
    rows = []

    def add(status, label, detail=""):
        rows.append((status, label, detail))

    add(OK if family else FAIL, "package manager", family or "unsupported/unknown distro")
    add(OK if init_name in ("systemd", "runit", "openrc") else FAIL, "init system", init_name or "unknown")
    add(OK if machine == "x86_64" else FAIL, "architecture", machine or "unknown")
    add(OK if wayland else FAIL, "Wayland session", "wayland" if wayland else "not a Wayland session")
    add(OK if binder else FAIL, "kernel binder", "binder device present" if binder else "no binder device found (/dev/binderfs, /dev/binder*, /dev/anbox-binder)")

    waydroid_binary = shutil.which("waydroid")
    add(OK if waydroid_binary else FAIL, "waydroid installed", waydroid_binary or "waydroid not in PATH")

    if cfg is None:
        cfg = waydroid_module.read_cfg()
    add(OK if cfg else WARN, "waydroid.cfg", "present" if cfg else "missing (run ffmax-droid-setup)")

    if gpus is None:
        gpus = detect.read_gpus()
    if gpu_mode is None:
        gpu_mode = gpu_module.decide_gpu_mode(cfg, gpus, "auto")
    modeset = detect.read_nvidia_modeset()
    if gpu_mode == "nvidia":
        if gpu_module.is_nvidia_configured(cfg):
            add(OK, "GPU mode", "NVIDIA (nvidia_driver_mode/drm_device in waydroid.cfg)")
        else:
            add(WARN, "GPU mode", "NVIDIA selected but not configured in waydroid.cfg")
        add(OK if modeset == "Y" else FAIL, "nvidia-drm.modeset", modeset or "missing")
    else:
        add(OK, "GPU mode", f"stock Mesa ({gpu_mode})")

    try:
        expected = translation_module.translation_for_cpu(cpu) if cpu else None
    except RuntimeError:
        expected = None
    installed = translation_module.installed_translation(cfg)
    if expected and installed == expected:
        add(OK, "ARM translation", installed)
    elif cpu == "unknown":
        add(WARN, "ARM translation", "unknown CPU vendor")
    else:
        add(WARN, "ARM translation", f"installed={installed!r} expected={expected!r}")

    status, detail = _helper_patched(helper_module.appdir_path(home))
    add(status, "Waydroid Helper patched", detail)

    status, detail = _keymap_seeded(home)
    add(status, "keymap profile seeded", detail)

    launcher_file = launcher_module.launcher_path(home)
    add(OK if launcher_module.is_our_launcher(launcher_file) else WARN,
        "launcher present", str(launcher_file) if launcher_file.exists() else "missing")

    session_running = False
    ip = None
    if runner is not None and waydroid_binary:
        status_text = runner.run(["waydroid", "status"])
        parsed = waydroid_module.parse_waydroid_status(status_text.stdout)
        session_running = parsed["state"] == "RUNNING"
        ip = parsed["ip"]
        add(OK if session_running else WARN, "Waydroid session", parsed["state"])
    else:
        add(WARN, "Waydroid session", "not checked")

    if session_running and runner is not None:
        if ip:
            boot = runner.run(["adb", "-s", f"{ip}:5555", "shell", "getprop", "sys.boot_completed"])
            add(OK if boot.stdout.strip() == "1" else WARN, "Android booted", boot.stdout.strip() or "unknown")
        else:
            add(WARN, "Android booted", "no IP from waydroid status")
        packages = runner.run(["waydroid", "shell", "pm", "list", "packages"])
        add(OK if "com.dts.freefiremax" in packages.stdout else WARN,
            "Free Fire MAX installed", "com.dts.freefiremax" if "com.dts.freefiremax" in packages.stdout else "not found")
        if gpu_mode == "nvidia":
            dump = runner.run(["waydroid", "shell", "dumpsys", "SurfaceFlinger"])
            gles_lines = [line for line in dump.stdout.splitlines() if "GLES" in line]
            has_nvidia = any("NVIDIA" in line for line in gles_lines)
            add(OK if has_nvidia else FAIL, "SurfaceFlinger GLES (NVIDIA)",
                gles_lines[0].strip() if gles_lines else "no GLES line")
    else:
        add(WARN, "Android booted", "session not running")
        add(WARN, "Free Fire MAX installed", "session not running")

    exit_code = 1 if any(status == FAIL for status, _label, _detail in rows) else 0
    return rows, exit_code


def format_rows(rows):
    lines = []
    for status, label, detail in rows:
        lines.append(f"{status:4} {label}: {detail}" if detail else f"{status:4} {label}")
    return lines
