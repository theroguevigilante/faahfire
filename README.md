# ffmax-droid

Run **Free Fire MAX** on a Linux PC with Waydroid, real GPU acceleration
(Intel/AMD/NVIDIA), and a built-in keyboard + mouse keymapper.

## Requirements

- x86_64 Linux with a Wayland desktop
- ~10 GB free disk, kernel `binder` support
- One-time root access (`sudo`, `doas`, or `pkexec`)
- **Intel/AMD GPU:** Arch/Artix, Debian/Ubuntu, Fedora, openSUSE
- **NVIDIA GPU:** Arch-family only, systemd or runit, `nvidia-drm.modeset=1`

## Install

```bash
cd faahfiree
./bin/ffmax-droid-setup --dry-run   # see what it will do
./bin/ffmax-droid-setup             # install everything
```

The installer sets up Waydroid, ARM translation (Houdini on Intel, libndk on
AMD), the embedded Waydroid Helper keymapper, downloads and installs the latest
Free Fire MAX ARM64 APK, and creates the `ffmax-droid` launcher.

On later runs use `--skip-apk` if the game is already installed.

## Play

```bash
ffmax-droid     # or: ffmax
```

| Input | Action |
|---|---|
| `W A S D` | Move |
| Right-click | Toggle mouse aim |
| Left-click | Fire (while aiming) |
| `Space` | Jump / vault |
| `C` / `Z` | Crouch / prone |
| `E` / `H` | Scope / heal |

- `F1` — edit key bindings
- `Super+3` — game window, `Super+1` — terminal
- `F11` or `Super+F` — fullscreen
- Log in with Garena / Facebook / guest; the VANILLA image has no Play Store.

## Troubleshooting

```bash
./bin/ffmax-droid-setup --doctor     # check install and GPU renderer
./bin/ffmax-droid-setup --repair     # re-run the idempotent setup
./bin/ffmax-droid-setup --uninstall  # show uninstall plan
```

More details: [docs/FFMAX-DROID-SETUP.md](docs/FFMAX-DROID-SETUP.md)

## Safety

No APKs, OBBs, or anti-cheat bypasses are included. Use a burner account.
On Arch-family NVIDIA systems the setup installs `waydroid-nvidia-bin`, which
replaces the stock `waydroid` package; restore instructions are printed by
`--uninstall`.
