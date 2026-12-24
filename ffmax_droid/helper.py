import hashlib
import shutil
import urllib.request
from pathlib import Path

from .util import data_home

HELPER_VERSION = "0.3.5"
HELPER_FILENAME = "waydroid-helper-0.3.5-x86_64.AppImage"
HELPER_URL = ("https://github.com/waydroid-helper/waydroid-helper/releases/download/"
              "v0.3.5/waydroid-helper-0.3.5-x86_64.AppImage")
HELPER_SHA256 = "2e637c0a7d9346de278a2f036d432529f54cfbcbf2299304474a2cc8e94bb466"
USER_AGENT = "ffmax-droid-setup/0.1"

WINDOW_PATH = "share/waydroid-helper/waydroid_helper/controller/app/emulator_window.py"
VIEWPORT_PATH = "share/waydroid-helper/waydroid_helper/controller/app/emulator_viewport.py"

OLD_RESIZABLE = '        self.set_resizable(False)\n        remembered = self.preferences.get_int("emulator-window-width")'
NEW_RESIZABLE = '        self.set_resizable(True)\n        remembered = self.preferences.get_int("emulator-window-width")'
OLD_FULLSCREEN = """        if not fullscreen:
            self.set_resizable(False)
            self._set_width(self.windowed_width)"""
NEW_FULLSCREEN = """        if fullscreen:
            self.set_resizable(True)
            self.viewport.set_size_request(-1, -1)
        else:
            self._set_width(self.windowed_width)"""
OLD_OFFLOAD = """        self.can_offload = (
            hasattr(Gtk, "GraphicsOffload")
            and is_wayland(self.get_display())
        )"""
NEW_OFFLOAD = "        self.can_offload = False"

PATCHES = [
    (WINDOW_PATH, [(OLD_RESIZABLE, NEW_RESIZABLE), (OLD_FULLSCREEN, NEW_FULLSCREEN)]),
    (VIEWPORT_PATH, [(OLD_OFFLOAD, NEW_OFFLOAD)]),
]


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path, expected=HELPER_SHA256):
    return Path(path).exists() and sha256_file(path) == expected


def downloads_dir(home=None):
    return data_home(home) / "downloads"


def appdir_path(home=None):
    return data_home(home) / "AppDir"


def download_file(url, destination, runner):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request) as response, open(destination, "wb") as out:
            shutil.copyfileobj(response, out)
        return destination
    except Exception as urllib_error:
        if destination.exists():
            destination.unlink()
        result = runner.run(["curl", "-L", "-o", str(destination), url])
        if result.returncode != 0:
            raise RuntimeError(f"download failed for {url}: urllib: {urllib_error}; curl: {(result.stderr or '').strip()}")
        return destination


def download_helper(runner, home=None):
    directory = downloads_dir(home)
    directory.mkdir(parents=True, exist_ok=True)
    appimage = directory / HELPER_FILENAME
    if verify_sha256(appimage):
        return appimage
    download_file(HELPER_URL, appimage, runner)
    if not verify_sha256(appimage):
        actual = sha256_file(appimage) if appimage.exists() else "missing"
        if appimage.exists():
            appimage.unlink()
        raise RuntimeError(f"Waydroid Helper checksum mismatch (got {actual}, expected {HELPER_SHA256}); deleted download")
    appimage.chmod(0o755)
    return appimage


def apply_replacement(text, old, new, label="file"):
    if old in text:
        if text.count(old) != 1:
            raise RuntimeError(f"patch target not unique in {label}: expected exactly one occurrence")
        return text.replace(old, new)
    if new in text:
        return text
    raise RuntimeError(f"patch target not found in {label} and replacement absent; refusing to guess")


def apply_patches(appdir):
    appdir = Path(appdir)
    changed = []
    for relative, replacements in PATCHES:
        path = appdir / relative
        if not path.exists():
            raise RuntimeError(f"helper file missing: {path}")
        original = path.read_text(encoding="utf-8")
        updated = original
        for old, new in replacements:
            updated = apply_replacement(updated, old, new, label=str(path))
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed.append(str(path))
    return changed


def extract_helper(runner, appimage, home=None):
    appdir = appdir_path(home)
    if appdir.exists():
        return appdir
    directory = Path(appimage).parent
    extracted = directory / "squashfs-root"
    if extracted.exists():
        shutil.rmtree(extracted)
    runner.run([str(appimage), "--appimage-extract"], cwd=str(directory), check=True)
    if not extracted.exists():
        raise RuntimeError(f"AppImage extraction did not create {extracted}")
    shutil.move(str(extracted), str(appdir))
    return appdir


def ensure_helper(runner, home=None, logger=None):
    appdir = appdir_path(home)
    if not appdir.exists():
        appimage = download_helper(runner, home=home)
        appdir = extract_helper(runner, appimage, home=home)
    changed = apply_patches(appdir)
    if logger:
        if changed:
            logger.info("applied Waydroid Helper patches to %s", ", ".join(changed))
        else:
            logger.info("Waydroid Helper already patched")
    return appdir
