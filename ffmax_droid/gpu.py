import os
import shutil
import tempfile
from pathlib import Path

from . import detect

NVIDIA_MODES = ("venus", "nvidia-prolapse", "glibc-shim")
INTEL_DRIVERS = ("i915", "xe")
AMD_DRIVERS = ("amdgpu", "radeon")
AUR_PACKAGES = ["waydroid-nvidia-bin"]
AUR_FLAGS = ["-S", "--noconfirm", "--answerclean", "None", "--answerdiff", "None",
             "--answeredit", "None", "--answerupgrade", "None"]

NVIDIA_INITS = ("systemd", "runit")

SYSTEMCTL_SHIM = """#!/bin/bash
# waydroid-nvidia-setup is systemd-only; on runit hosts translate its
# systemctl container calls to sv so the NVIDIA setup can run unchanged.
if [ "$*" = "is-active --quiet waydroid-container.service" ]; then
    exit 1
fi
case "$1" in
    is-active)
        exit 0
        ;;
    start)
        case "$*" in
            *waydroid-container*) exec sv start waydroid-container ;;
            *) exit 0 ;;
        esac
        ;;
    stop)
        case "$*" in
            *waydroid-container*) exec sv stop waydroid-container ;;
            *) exit 0 ;;
        esac
        ;;
    enable)
        case "$*" in
            *waydroid-container*) exec sv start waydroid-container ;;
            *) exit 0 ;;
        esac
        ;;
    daemon-reload)
        exit 0
        ;;
esac
exit 0
"""


def is_nvidia_configured(cfg):
    if not cfg:
        return False
    return cfg.get("nvidia_driver_mode") in NVIDIA_MODES and bool(cfg.get("drm_device"))


def decide_gpu_mode(cfg, gpus, requested="auto"):
    requested = (requested or "auto").lower()
    if requested not in ("auto", "intel", "amd", "nvidia", "mesa"):
        raise ValueError(f"unsupported GPU mode: {requested!r}")
    if requested != "auto":
        return requested
    if is_nvidia_configured(cfg):
        return "nvidia"
    drivers = detect.driver_names(gpus)
    for driver in drivers:
        if driver in INTEL_DRIVERS:
            return "intel"
        if driver in AMD_DRIVERS:
            return "amd"
    if "nvidia" in drivers:
        return "nvidia"
    return "mesa"


def find_aur_helper(which=shutil.which):
    for name in ("yay", "paru"):
        found = which(name)
        if found:
            return name
    return None


def validate_nvidia_prerequisites(family, init_name, modeset, gpus=(), logger=None):
    if modeset != "Y":
        raise RuntimeError(
            "NVIDIA mode requires nvidia-drm.modeset=1 (nvidia-drm modeset is "
            f"{modeset or 'missing'}). Add nvidia_drm.modeset=1 to your kernel parameters or modprobe.d and reboot.")
    if "nvidia" not in detect.driver_names(gpus) and logger:
        logger.warning("no NVIDIA render node detected; NVIDIA driver/module may not be loaded yet")
    if family != "pacman":
        raise RuntimeError(
            "NVIDIA backend (waydroid-nvidia) is only supported by ffmax-droid-setup on Arch-family (pacman) systems. "
            "On other distros install Waydroid from your distro repositories and configure the NVIDIA vendor image manually, "
            "or choose --gpu mesa/intel/amd for stock Waydroid.")
    if init_name not in NVIDIA_INITS:
        raise RuntimeError(
            f"NVIDIA backend needs systemd or runit (init system is {init_name!r}); "
            "OpenRC and other inits are not supported for NVIDIA mode. "
            "Use stock Mesa Waydroid or configure NVIDIA manually.")


def ensure_nvidia_package(runner, aur_helper=None, which=shutil.which):
    checked = runner.run(["pacman", "-Q", "waydroid-nvidia-bin"])
    if checked.returncode == 0:
        return False
    helper = aur_helper or find_aur_helper(which)
    if not helper:
        raise RuntimeError(
            "waydroid-nvidia-bin is an AUR package and no AUR helper (yay/paru) was found. "
            "Install an AUR helper, or install manually: yay -S waydroid-nvidia-bin")
    runner.run([helper] + AUR_FLAGS + AUR_PACKAGES, check=True)
    return True


def run_nvidia_setup(root_runner, services, init_name, logger=None):
    if init_name not in NVIDIA_INITS:
        raise RuntimeError(
            f"NVIDIA backend needs systemd or runit (init system is {init_name!r}); "
            "OpenRC and other inits are not supported for NVIDIA mode.")
    if services is not None:
        services.stop()
    command = ["/usr/bin/waydroid-nvidia-setup", "--mode", "nvidia-prolapse"]
    if init_name == "systemd":
        root_runner.run(command, check=True)
    else:
        shim_dir = tempfile.mkdtemp(prefix="ffmax-systemctl-shim-")
        try:
            shim_path = Path(shim_dir) / "systemctl"
            shim_path.write_text(SYSTEMCTL_SHIM, encoding="utf-8")
            shim_path.chmod(0o755)
            env = {"PATH": shim_dir + os.pathsep + os.environ.get("PATH", "")}
            root_runner.run(command, env=env, check=True)
        finally:
            shutil.rmtree(shim_dir, ignore_errors=True)
    if logger:
        logger.info("NVIDIA Waydroid setup finished")


def ensure_nvidia_backend(runner, root_runner, services, cfg, family, init_name, gpus, logger=None):
    if is_nvidia_configured(cfg):
        if logger:
            logger.info("NVIDIA Waydroid already configured, skipping reinstall/re-setup")
        return False
    validate_nvidia_prerequisites(family, init_name, detect.read_nvidia_modeset(), gpus, logger=logger)
    ensure_nvidia_package(runner)
    run_nvidia_setup(root_runner, services, init_name, logger=logger)
    return True
