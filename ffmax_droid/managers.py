PACMAN_EXTRA = [
    "git", "lxc", "python", "python-gbinder", "python-gobject", "nftables", "dnsmasq",
    "gtk3", "python-dbus", "android-tools", "curl", "tar", "lzip", "binutils",
    "e2fsprogs", "util-linux",
]
APT_PACKAGES = [
    "git", "waydroid", "lxc", "python3-gbinder", "python3-gi", "python3-dbus",
    "python3-venv", "python3-pip", "nftables", "dnsmasq", "adb", "curl", "tar",
    "lzip", "ca-certificates",
]
DNF_PACKAGES = [
    "git", "waydroid", "lxc", "python3-gbinder", "python3-gobject", "python3-dbus",
    "python3-venv", "python3-pip", "nftables", "dnsmasq", "android-tools", "curl",
    "tar", "lzip",
]
ZYPPER_PACKAGES = [
    "git", "waydroid", "lxc", "python3-gbinder", "python3-gobject", "python3-dbus",
    "python3-venv", "python3-pip", "nftables", "dnsmasq", "android-tools", "curl",
    "tar", "lzip",
]

APT_WAYDROID_GUIDANCE = (
    "waydroid has no APT candidate. Add the official Waydroid repository first:\n"
    "  curl -s https://repo.waydro.id | sudo bash\n"
    "then re-run ffmax-droid-setup."
)
DNF_COPR_GUIDANCE = (
    "a Waydroid package could not be found. Enable the Waydroid COPR repository, for example:\n"
    "  sudo dnf copr enable aleasto/waydroid\n"
    "then re-run ffmax-droid-setup."
)


def packages_for(manager, nvidia=False):
    if manager == "pacman":
        base = "waydroid-nvidia-bin" if nvidia else "waydroid"
        return [base] + list(PACMAN_EXTRA)
    if manager == "apt":
        return list(APT_PACKAGES)
    if manager == "dnf":
        return list(DNF_PACKAGES)
    if manager == "zypper":
        return list(ZYPPER_PACKAGES)
    raise ValueError(f"unsupported package manager: {manager!r}")


def build_install_command(manager, packages):
    packages = list(packages)
    if manager == "pacman":
        return ["pacman", "-S", "--needed", "--noconfirm"] + packages
    if manager == "apt":
        return ["apt-get", "install", "-y"] + packages
    if manager == "dnf":
        return ["dnf", "install", "-y"] + packages
    if manager == "zypper":
        return ["zypper", "--non-interactive", "install"] + packages
    raise ValueError(f"unsupported package manager: {manager!r}")


def build_installed_check_command(manager, package):
    if manager == "pacman":
        return ["pacman", "-Q", package]
    if manager == "apt":
        return ["dpkg", "-s", package]
    if manager in ("dnf", "zypper"):
        return ["rpm", "-q", package]
    raise ValueError(f"unsupported package manager: {manager!r}")


def build_removal_command(manager, packages):
    packages = list(packages)
    if manager == "pacman":
        return ["pacman", "-R", "--noconfirm"] + packages
    if manager == "apt":
        return ["apt-get", "remove", "-y"] + packages
    if manager == "dnf":
        return ["dnf", "remove", "-y"] + packages
    if manager == "zypper":
        return ["zypper", "--non-interactive", "remove"] + packages
    raise ValueError(f"unsupported package manager: {manager!r}")


def apt_candidate_missing(policy_text):
    for line in policy_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Candidate:"):
            return stripped.split(":", 1)[1].strip() == "(none)"
    return False


def ensure_packages(manager, packages, runner, root_runner, logger=None):
    packages = list(packages)
    if not packages:
        return
    if manager == "apt" and "waydroid" in packages:
        policy = runner.run(["apt-cache", "policy", "waydroid"])
        if policy.returncode == 0 and apt_candidate_missing(policy.stdout):
            raise RuntimeError(APT_WAYDROID_GUIDANCE)
    command = build_install_command(manager, packages)
    result = root_runner.run(command)
    if result.returncode != 0:
        if manager == "dnf":
            raise RuntimeError(f"{DNF_COPR_GUIDANCE}\nfailed command: {' '.join(command)}")
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"package installation failed: {' '.join(command)}\n{detail}")
