# Console Mode for Omarchy-A

A standalone, toggleable alternative desktop session for [Omarchy-A](https://github.com/OrchardLinux/omarchy-a) (Arch Linux ARM on Apple devices) that mimics Linux single-user mode:

![Console mode for Omarchy A](docs/screenshot.png)

## Features

- **No PIN lock screen, no wallpaper, no status bar, no Quickshell, no auto-rotation**
- **Borderless black monospace `foot` terminal** running as your normal user (`tablet` with `sudo`), with automatic shell respawn on exit
- **Always-visible on-screen keyboard (`wvkbd`)** docked at the bottom with the terminal fitted cleanly above it (plus `kbd hide|show|toggle|refit` and a bottom-edge swipe-up safety net)
- **Manual orientation switching** (`orient`) via `wlr-randr`, with automatic touchscreen coordinate rotation inherited from Omarchy-A's `arch-ipad-touch-output` (defaults to landscape on tablets, portrait on phones)
- **Text-based Wi-Fi, power, and stay-awake tools** (`wifi`, `pwr`, `awake`) supporting both scriptable CLI flags and interactive plain-text menus
- **Instant screen blank/wake on the Power button with no PIN lock** via a tiny UNIX-socket IPC lock shim for `omarchy-powerd`
- **100% outside the Orchard / Omarchy-A baseline** — modifies no system packages and switches cleanly back and forth with stock Omarchy-A without rebooting

## Installation

### Option 1: Arch package (`PKGBUILD`, recommended on Omarchy-A)

Because every file is architecture-independent (`arch=('any')`), the package works on both 64-bit and 32-bit Omarchy-A devices.

```bash
git clone https://github.com/thisiscamk/omarchy-console-mode.git
cd omarchy-console-mode
makepkg -si
```

Then toggle console mode for your user (no reboot required — Labwc restarts cleanly inside `arch-ipad-login-session`):

```bash
omarchy-console console   # Switch to console mode
omarchy-console desktop   # Restore stock Omarchy-A desktop
omarchy-console toggle    # Flip between console and desktop
omarchy-console status    # Show active mode and stock backup state
```

Inside console mode, `wifi`, `pwr`, `orient`, `kbd`, `awake`, and `session-mode` are directly on `PATH` (from `/usr/lib/omarchy-console`), keeping `/usr/bin` free of short-name collisions. Removing the package with `pacman -R omarchy-console-mode` automatically restores any backed-up stock `~/.config/labwc` files.

### Option 2: User-local script (no root required)

Install into `~/.local/bin` and `~/.config/omarchy-console`:

```bash
git clone https://github.com/thisiscamk/omarchy-console-mode.git
cd omarchy-console-mode
./install.sh --enable
```

Or deploy remotely over SSH from another host:

```bash
./install.sh --remote tablet@<device-ip> --enable
```

Switch modes or uninstall anytime:

```bash
session-mode console      # Switch to console mode
session-mode desktop      # Restore stock Omarchy-A desktop
./install.sh --uninstall  # Restore stock desktop and remove user-local files
```

## Commands

### `orient` — Manual display orientation & scale
```bash
orient                     # Interactive menu
orient status              # Show output, mode, orientation, scale
orient landscape           # 90 (tablet default)
orient landscape-flipped   # 270
orient portrait            # 0 / normal (phone default)
orient portrait-flipped    # 180
orient cw | ccw | flip     # Relative rotation
orient scale 2             # Adjust logical scale (1.0..4.0)
```
The last chosen orientation persists in `~/.local/state/omarchy-console/orientation`. Changing orientation automatically refits the terminal above the on-screen keyboard.

### `wifi` — Text-based Wi-Fi (wraps `nmcli`)
```bash
wifi                       # Interactive menu
wifi status [--oneline]    # Show current Wi-Fi status
wifi scan                  # Rescan and list visible networks
wifi list                  # List cached scan results
wifi connect <SSID> [PASS] # Connect (prompts hidden password if needed)
wifi disconnect            # Disconnect active Wi-Fi interface
wifi saved                 # List saved Wi-Fi profiles
wifi forget <NAME>         # Delete a saved profile
wifi on | off              # Toggle Wi-Fi radio
```

### `pwr` — Text-based power, battery, backlight, volume & buttons
```bash
pwr                                # Interactive menu
pwr status [--oneline]             # Battery, current/voltage/power, external power, brightness, volume, awake, powerd
pwr brightness [1..100|+5%|-5%]    # Get or set panel brightness (alias: pwr b)
pwr vol [0..100|+5%|-5%|mute]      # Get or set audio volume via wpctl
pwr keys [brightness|volume]       # Configure what physical Volume buttons control
pwr awake [on|off|toggle|status]   # Toggle stay-awake mode
pwr blank                          # Blank screen now via omarchy-powerd (wake with Power/Home)
pwr wake                           # Wake screen via omarchy-powerd
pwr sleep                          # Suspend via systemctl
pwr reboot                         # Reboot (returns to iOS / bootloader)
pwr poweroff                       # Power off
```

### `awake` — Toggle stay-awake mode (stop idle screen sleep)
```bash
awake                      # Toggle awake mode ON / OFF
awake on                   # Keep screen awake (sends `idle-config 0 0` to omarchy-powerd)
awake off                  # Restore normal 300s idle blanking (`idle-config 300 300`)
awake status               # Show current awake mode
```
Persists via `~/.local/state/omarchy/indicators/stay-awake` (shared with stock Omarchy-A) and re-applies on console startup.

### `kbd` — On-screen keyboard (`wvkbd`)
```bash
kbd status                 # Show running/visibility status
kbd hide                   # Hide OSK (e.g. when using a Bluetooth/USB keyboard)
kbd show                   # Show OSK
kbd toggle                 # Toggle visibility
kbd refit                  # Re-assert exclusive zone so terminal fits above OSK
kbd restart                # Restart OSK process
```
Swipe up from the bottom edge of the screen anytime to restore the keyboard if hidden.

## Hardware Buttons & Power Behavior

- **Power button**: `omarchy-powerd` fades the backlight off and back on immediately. `omarchy-console-lockshim` answers `omarchy-powerd`'s `omarchy-shell` IPC requests so the screen stays dark and wakes directly back into the terminal with **no PIN lock**.
- **Home button**: Wakes a dark screen; safe no-op while awake (does not trigger overview or dock).
- **Volume Up / Down**: Controlled by `pwr keys` (defaults to `brightness` in 5% steps; run `pwr keys volume` to switch to audio volume).
- **Shell exit**: Exiting `bash` inside the console terminal immediately opens a fresh shell, just like Linux single-user / getty.

## Development & Offline Tests

Run the host test suite (Python 3 stdlib only; mocks `wlr-randr`, `nmcli`, `wpctl`, sysfs, and `omarchy-powerd` UNIX sockets):

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
