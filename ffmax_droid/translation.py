from pathlib import Path

from .util import data_home

SCRIPT_URL = "https://github.com/casualsnek/waydroid_script.git"
SCRIPT_COMMIT = "4a50dabd97fcb632a608b1421105258862a5b994"
BRIDGE_TO_TRANSLATION = {
    "libhoudini.so": "libhoudini",
    "libndk_translation.so": "libndk",
    "libndk.so": "libndk",
}


def translation_for_cpu(cpu):
    if cpu == "intel":
        return "libhoudini"
    if cpu == "amd":
        return "libndk"
    raise RuntimeError(f"unknown CPU vendor {cpu!r}; cannot choose libhoudini/libndk automatically, install ARM translation manually")


def installed_translation(cfg):
    if not cfg:
        return None
    bridge = (cfg.get("properties") or {}).get("ro.dalvik.vm.native.bridge", "")
    return BRIDGE_TO_TRANSLATION.get(bridge.strip())


def is_translation_installed(cfg, cpu):
    try:
        wanted = translation_for_cpu(cpu)
    except RuntimeError:
        return False
    return installed_translation(cfg) == wanted


def default_clone_dir(home=None):
    return data_home(home) / "waydroid_script"


def should_checkout(current_head, commit=SCRIPT_COMMIT):
    return (current_head or "").strip() != commit


def build_translation_install_command(clone_dir, cpu_or_name):
    clone_dir = Path(clone_dir)
    name = cpu_or_name
    if name in ("intel", "amd"):
        name = translation_for_cpu(name)
    venv_python = clone_dir / "venv" / "bin" / "python3"
    return [str(venv_python), str(clone_dir / "main.py"), "install", name]


def ensure_script_clone(runner, clone_dir):
    clone_dir = Path(clone_dir)
    if (clone_dir / ".git").exists():
        runner.run(["git", "-C", str(clone_dir), "fetch", "origin"])
        head = runner.run(["git", "-C", str(clone_dir), "rev-parse", "HEAD"])
        current = head.stdout.strip() if head.returncode == 0 else ""
        if should_checkout(current):
            runner.run(["git", "-C", str(clone_dir), "checkout", SCRIPT_COMMIT], check=True)
        return clone_dir
    clone_dir.parent.mkdir(parents=True, exist_ok=True)
    runner.run(["git", "clone", SCRIPT_URL, str(clone_dir)], check=True)
    runner.run(["git", "-C", str(clone_dir), "checkout", SCRIPT_COMMIT], check=True)
    return clone_dir


def ensure_venv(runner, clone_dir):
    clone_dir = Path(clone_dir)
    venv_python = clone_dir / "venv" / "bin" / "python3"
    if venv_python.exists():
        return venv_python
    runner.run(["python3", "-m", "venv", "venv"], cwd=str(clone_dir), check=True)
    pip_command = [str(clone_dir / "venv" / "bin" / "pip"), "install", "-r", str(clone_dir / "requirements.txt")]
    runner.run(pip_command, cwd=str(clone_dir), check=True)
    return venv_python


def install_translation(root_runner, runner, clone_dir, cpu, cfg, logger=None):
    wanted = translation_for_cpu(cpu)
    if is_translation_installed(cfg, cpu):
        if logger:
            logger.info("%s already installed, skipping", wanted)
        return False
    ensure_script_clone(runner, clone_dir)
    ensure_venv(runner, clone_dir)
    command = build_translation_install_command(clone_dir, wanted)
    root_runner.run(command, cwd=str(clone_dir), check=True)
    return True
