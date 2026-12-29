#!/bin/bash
# Standalone installer/uninstaller for Omarchy-A Console Mode.
# Keeps all upstream Orchard and Omarchy-A baseline files untouched.
#
# Usage:
#   ./install.sh [--enable] [--no-restart]
#   ./install.sh --uninstall [--no-restart]
#   ./install.sh --remote tablet@<host> [--enable] [--no-restart]
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin_dir="${OMARCHY_CONSOLE_BIN_DIR:-$HOME/.local/bin}"
cfg_home="${XDG_CONFIG_HOME:-$HOME/.config}"
cfg_dir="$cfg_home/omarchy-console"

enable=0
uninstall=0
no_restart=0
remote=""

while [ $# -gt 0 ]; do
  case "$1" in
    --enable) enable=1; shift ;;
    --uninstall) uninstall=1; shift ;;
    --no-restart) no_restart=1; shift ;;
    --remote)
      [ $# -ge 2 ] || { echo "install.sh: --remote requires user@host" >&2; exit 2; }
      remote="$2"; shift 2
      ;;
    -h|--help)
      cat <<'USAGE'
Usage:
  ./install.sh [--enable] [--no-restart]
  ./install.sh --uninstall [--no-restart]
  ./install.sh --remote tablet@<ipad-host> [--enable] [--no-restart]

Installs the standalone console session tools into ~/.local/bin and configs into
~/.config/omarchy-console without modifying Orchard or Omarchy-A system files.

Options:
  --enable       Immediately switch to console mode after installing
  --no-restart   Do not restart labwc when enabling or uninstalling
  --uninstall    Restore stock Omarchy-A desktop and remove console-mode files
  --remote HOST  Copy this directory to HOST over SSH and run install.sh there
USAGE
      exit 0
      ;;
    *)
      echo "install.sh: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ -n "$remote" ]; then
  remote_args=()
  [ "$enable" = "1" ] && remote_args+=(--enable)
  [ "$uninstall" = "1" ] && remote_args+=(--uninstall)
  [ "$no_restart" = "1" ] && remote_args+=(--no-restart)
  ssh_opts=()
  if [ -n "${SSH_OPTS:-}" ]; then
    # shellcheck disable=SC2206
    ssh_opts=($SSH_OPTS)
  fi
  echo "Deploying omarchy-console-session to $remote..."
  tar -C "$script_dir" -cf - bin config install.sh README.md | ssh "${ssh_opts[@]}" "$remote" "
    set -euo pipefail
    tmp=\"\$(mktemp -d)\"
    trap 'rm -rf \"\$tmp\"' EXIT
    tar -C \"\$tmp\" -xf -
    bash \"\$tmp/install.sh\" ${remote_args[*]}
  "
  exit 0
fi

TOOLS=(
  awake
  kbd
  omarchy-console-lockshim
  omarchy-console-terminal
  orient
  pwr
  session-mode
  wifi
)

ensure_path_in_bashrc() {
  local rc="$HOME/.bashrc"
  local marker="# omarchy-console-session PATH"
  if [ -f "$rc" ] && grep -qF "$marker" "$rc"; then
    return 0
  fi
  mkdir -p "$(dirname "$rc")"
  cat >>"$rc" <<EOF

$marker
case ":\$PATH:" in
  *":$bin_dir:"*) ;;
  *) export PATH="$bin_dir:\$PATH" ;;
esac
EOF
}

render_template() {
  local src="$1"
  local dst="$2"
  local escaped_bin
  escaped_bin="$(printf '%s' "$bin_dir" | sed 's/[&|\\]/\\&/g')"
  sed "s|@BIN_DIR@|$escaped_bin|g" "$src" >"$dst.tmp"
  mv "$dst.tmp" "$dst"
}

if [ "$uninstall" = "1" ]; then
  if [ -x "$bin_dir/session-mode" ]; then
    extra=()
    [ "$no_restart" = "1" ] && extra+=(--no-restart)
    "$bin_dir/session-mode" desktop "${extra[@]}" || true
  fi
  for tool in "${TOOLS[@]}"; do
    rm -f "$bin_dir/$tool"
  done
  rm -rf "$cfg_dir"
  echo "Uninstalled omarchy-console-session (stock Omarchy-A desktop restored)."
  exit 0
fi

mkdir -p "$bin_dir" "$cfg_dir"

for tool in "${TOOLS[@]}"; do
  install -m 755 "$script_dir/bin/$tool" "$bin_dir/$tool"
done

render_template "$script_dir/config/labwc-rc.xml" "$cfg_dir/labwc-rc.xml"
render_template "$script_dir/config/labwc-autostart" "$cfg_dir/labwc-autostart"
chmod 755 "$cfg_dir/labwc-autostart"

install -m 644 "$script_dir/config/foot.ini" "$cfg_dir/foot.ini"
render_template "$script_dir/config/bashrc-console" "$cfg_dir/bashrc-console"
chmod 644 "$cfg_dir/bashrc-console"

if [ ! -e "$cfg_dir/config" ]; then
  cat >"$cfg_dir/config" <<'EOF'
# Omarchy-A console mode preferences
volume_keys=brightness
EOF
fi

ensure_path_in_bashrc

echo "Installed omarchy-console-session:"
echo "  tools:  $bin_dir"
echo "  config: $cfg_dir"
echo "Run 'session-mode console' to switch to console mode, or 'session-mode desktop' to return."

if [ "$enable" = "1" ]; then
  extra=()
  [ "$no_restart" = "1" ] && extra+=(--no-restart)
  "$bin_dir/session-mode" console "${extra[@]}"
fi
