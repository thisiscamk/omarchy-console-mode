# Maintainer: thisiscamk <100883750+thisiscamk@users.noreply.github.com>
pkgname=omarchy-console-mode
pkgver=0.1.0
pkgrel=1
pkgdesc='Minimal single-user-style console mode for Omarchy-A (borderless terminal, OSK, text-based Wi-Fi/power/orientation)'
arch=('any')
url='https://github.com/thisiscamk/omarchy-console-mode'
license=('MIT')
depends=(
  'bash'
  'foot'
  'labwc'
  'networkmanager'
  'python'
  'wlr-randr'
)
optdepends=(
  'wireplumber: audio volume control via pwr vol'
)
install=omarchy-console-mode.install

_render() {
  local src="$1" dst="$2"
  sed 's|@BIN_DIR@|/usr/lib/omarchy-console|g' "$src" > "$dst"
}

check() {
  python3 -m unittest discover -s "$startdir/tests" -v
}

package() {
  local libdir="$pkgdir/usr/lib/omarchy-console"
  local sharedir="$pkgdir/usr/share/omarchy-console"

  install -dm755 "$libdir" "$sharedir" "$pkgdir/usr/bin" \
    "$pkgdir/usr/share/licenses/$pkgname" "$pkgdir/usr/share/doc/$pkgname"

  for tool in awake kbd omarchy-console-lockshim omarchy-console-terminal orient pwr session-mode wifi; do
    install -m755 "$startdir/bin/$tool" "$libdir/$tool"
  done

  install -m755 "$startdir/bin/omarchy-console" "$pkgdir/usr/bin/omarchy-console"

  _render "$startdir/config/labwc-rc.xml" "$sharedir/labwc-rc.xml"
  chmod 644 "$sharedir/labwc-rc.xml"

  _render "$startdir/config/labwc-autostart" "$sharedir/labwc-autostart"
  chmod 755 "$sharedir/labwc-autostart"

  _render "$startdir/config/bashrc-console" "$sharedir/bashrc-console"
  chmod 644 "$sharedir/bashrc-console"

  install -m644 "$startdir/config/foot.ini" "$sharedir/foot.ini"
  install -m644 "$startdir/README.md" "$pkgdir/usr/share/doc/$pkgname/README.md"
  install -m644 "$startdir/LICENSE" "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
