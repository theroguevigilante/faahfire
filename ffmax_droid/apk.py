import json
import tempfile
import time
import zipfile
from pathlib import Path

from . import waydroid as waydroid_module
from .util import data_home

PACKAGE = "com.dts.freefiremax"
BASE_APK = "com.dts.freefiremax.apk"
CONFIG_APK = "config.arm64_v8a.apk"
XAPK_URL = "https://d.apkpure.com/b/XAPK/com.dts.freefiremax?version=latest"
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def validate_xapk(path):
    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"XAPK not found: {path}")
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise RuntimeError(f"not a valid zip/XAPK file: {path} ({error})")
    with archive:
        names = archive.namelist()
        if "manifest.json" not in names:
            raise RuntimeError("invalid XAPK: manifest.json missing")
        try:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        except Exception as error:
            raise RuntimeError(f"invalid XAPK manifest.json: {error}")
        if manifest.get("package_name") != PACKAGE:
            raise RuntimeError(
                f"invalid XAPK: manifest package_name is {manifest.get('package_name')!r}, expected {PACKAGE!r}")
        if BASE_APK not in names:
            raise RuntimeError(f"invalid XAPK: base APK {BASE_APK} missing")
        if CONFIG_APK not in names:
            raise RuntimeError(f"invalid XAPK: arm64 config APK {CONFIG_APK} missing")
        return manifest


def ordered_split_apks(names):
    apk_names = [name for name in names if name.endswith(".apk") and "/" not in name]
    ordered = []
    for preferred in (BASE_APK, CONFIG_APK):
        if preferred in apk_names:
            ordered.append(preferred)
    for name in sorted(apk_names):
        if name not in ordered:
            ordered.append(name)
    return ordered


def wanted_split_apks(manifest, available_names):
    available = {name for name in available_names if "/" not in name and name.endswith(".apk")}
    wanted = []
    for name in (BASE_APK, CONFIG_APK):
        if name in available:
            wanted.append(name)
    for name in (manifest or {}).get("split_apks") or []:
        if name in available and name not in wanted:
            wanted.append(name)
    return ordered_split_apks(wanted)


def extract_split_apks(xapk_path, manifest, dest_dir):
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted = []
    with zipfile.ZipFile(xapk_path) as archive:
        wanted = wanted_split_apks(manifest, archive.namelist())
        for name in wanted:
            destination = dest_dir / Path(name).name
            destination.write_bytes(archive.read(name))
            extracted.append(destination)
    return extracted


def adb_command(ip, *args):
    if ip:
        return ["adb", "-s", f"{ip}:5555"] + list(args)
    return ["adb"] + list(args)


def parse_primary_cpu_abi(text):
    for line in text.splitlines():
        if "primaryCpuAbi" in line and "=" in line:
            return line.split("=", 1)[1].strip()
    return ""


def downloads_dir(home=None):
    return data_home(home) / "downloads"


def download_xapk(cache_dir, runner, url=XAPK_URL):
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / "com.dts.freefiremax-latest.xapk"
    part_path = cache_dir / (destination.name + ".part")
    try:
        try:
            import urllib.request
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request) as response, open(part_path, "wb") as out:
                import shutil
                shutil.copyfileobj(response, out)
        except Exception as urllib_error:
            if part_path.exists():
                part_path.unlink()
            result = runner.run(["curl", "-L", "--fail", "-A", USER_AGENT, "-o", str(part_path), url])
            if result.returncode != 0:
                raise RuntimeError(f"XAPK download failed: urllib: {urllib_error}; curl: {(result.stderr or '').strip()}")
        part_path.replace(destination)
    except Exception:
        if part_path.exists():
            part_path.unlink()
        raise
    return destination


def ensure_adb_key(runner, home):
    home = Path(home)
    key = home / ".android" / "adbkey"
    pub = home / ".android" / "adbkey.pub"
    if not key.exists():
        runner.run(["adb", "keygen", str(key)], check=True)
    if not pub.exists():
        return
    keys_path = home / ".local" / "share" / "waydroid" / "data" / "misc" / "adb" / "adb_keys"
    keys_path.parent.mkdir(parents=True, exist_ok=True)
    pub_text = pub.read_text(encoding="utf-8", errors="replace").strip()
    existing = keys_path.read_text(encoding="utf-8", errors="replace") if keys_path.exists() else ""
    if pub_text and pub_text not in existing:
        with open(keys_path, "a", encoding="utf-8") as handle:
            if existing and not existing.endswith("\n"):
                handle.write("\n")
            handle.write(pub_text + "\n")
    keys_path.chmod(0o600)


def _adb_shell(runner, ip, *args):
    return runner.run(adb_command(ip, "shell", *args))


def _wait_for_ip(runner, attempts=30, delay=1, sleep=time.sleep):
    return waydroid_module.wait_for_ip(runner, attempts=attempts, delay=delay, sleep=sleep)


def install_xapk(xapk_path, runner, home, assume_yes=False, logger=None, sleep=time.sleep):
    manifest = validate_xapk(xapk_path)
    home = Path(home)
    ensure_adb_key(runner, home)
    status = waydroid_module.get_status(runner)
    started_by_tool = False
    ip = status.get("ip")
    if status.get("state") != "RUNNING":
        waydroid_module.start_session(runner)
        started_by_tool = True
        ip = _wait_for_ip(runner, sleep=sleep) or ip
    try:
        if ip:
            booted = waydroid_module.wait_for_boot(runner, ip, sleep=sleep)
            if not booted and logger:
                logger.warning("Android boot did not report sys.boot_completed=1 before APK install")
        with tempfile.TemporaryDirectory(prefix="ffmax-xapk-") as temp_name:
            apk_paths = [str(p) for p in extract_split_apks(xapk_path, manifest, temp_name)]
            result = runner.run(adb_command(ip, "install-multiple", "-r") + apk_paths)
            if result.returncode != 0:
                abi = parse_primary_cpu_abi(_adb_shell(runner, ip, "dumpsys", "package", PACKAGE).stdout)
                detail = (result.stderr or result.stdout).strip()
                if "arm64-v8a" in abi:
                    raise RuntimeError(f"APK install failed: {detail}")
                if not assume_yes:
                    raise RuntimeError(
                        f"APK install failed ({detail}); existing package ABI is {abi or 'unknown'}. "
                        "Re-run with --yes to uninstall the existing package and reinstall.")
                runner.run(adb_command(ip, "uninstall", PACKAGE), check=True)
                retry = runner.run(adb_command(ip, "install-multiple", "-r") + apk_paths)
                if retry.returncode != 0:
                    raise RuntimeError(f"APK install failed after uninstall: {(retry.stderr or retry.stdout).strip()}")
        abi_after = parse_primary_cpu_abi(_adb_shell(runner, ip, "dumpsys", "package", PACKAGE).stdout)
        if abi_after and "arm64-v8a" not in abi_after:
            raise RuntimeError(f"installed package primaryCpuAbi is {abi_after!r}, expected arm64-v8a")
        if not abi_after and logger:
            logger.warning("could not verify primaryCpuAbi from dumpsys package output")
        waydroid_module.set_persist_props(runner, logger=logger)
    finally:
        if started_by_tool:
            waydroid_module.stop_session(runner)
    return started_by_tool
