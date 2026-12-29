#!/usr/bin/env python3
"""Offline verification tests for omarchy-console-session.

Runs purely on the host with mocked wlr-randr, nmcli, wpctl, fake sysfs,
real UNIX domain sockets, and a temporary HOME directory.
"""
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin"
CONFIG = ROOT / "config"


def make_executable(path: Path, content: str) -> Path:
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class TestConfigValidity(unittest.TestCase):
    def test_labwc_rc_xml_is_valid_and_disables_startup_cover(self):
        tree = ET.parse(CONFIG / "labwc-rc.xml")
        root = tree.getroot()
        self.assertEqual(root.tag, "labwc_config")
        self.assertEqual(root.findtext("./core/startupSignal"), "no")
        self.assertEqual(root.findtext("./core/startupFade"), "no")
        self.assertEqual(root.findtext("./theme/maximizedDecoration"), "none")
        touch = root.find("./touch")
        self.assertIsNotNone(touch)
        self.assertEqual(touch.attrib.get("bottomSwipeOverview"), "no")
        self.assertIn("kbd show", touch.attrib.get("bottomSwipeCommand", ""))

    def test_shell_scripts_pass_bash_syntax_check(self):
        for path in [
            ROOT / "install.sh",
            ROOT / "PKGBUILD",
            ROOT / "omarchy-console-mode.install",
            BIN / "awake",
            BIN / "omarchy-console",
            BIN / "session-mode",
            BIN / "omarchy-console-terminal",
            CONFIG / "labwc-autostart",
            CONFIG / "bashrc-console",
        ]:
            res = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"bash -n failed for {path}: {res.stderr}")


class TestOrient(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.state_json = self.dir / "output_state.json"
        self.state_json.write_text(json.dumps([
            {
                "name": "DSI-1",
                "enabled": True,
                "transform": "normal",
                "scale": 2.0,
                "modes": [{"width": 1536, "height": 2048, "current": True}],
            }
        ]))
        self.fake_randr = make_executable(
            self.dir / "wlr-randr",
            f"""#!{sys.executable}
import json, sys
from pathlib import Path
p = Path({str(self.state_json)!r})
data = json.loads(p.read_text())
args = sys.argv[1:]
if args == ["--json"]:
    print(json.dumps(data))
    sys.exit(0)
if "--output" in args:
    out = args[args.index("--output") + 1]
    for item in data:
        if item["name"] == out:
            if "--transform" in args:
                item["transform"] = args[args.index("--transform") + 1]
            if "--scale" in args:
                item["scale"] = float(args[args.index("--scale") + 1])
    p.write_text(json.dumps(data))
    sys.exit(0)
sys.exit(1)
""",
        )
        self.env = os.environ.copy()
        self.env["WLR_RANDR_BIN"] = str(self.fake_randr)
        self.env["ORIENT_STATE_FILE"] = str(self.dir / "saved_orient")
        self.env["ORIENT_NO_REFIT"] = "1"

    def tearDown(self):
        self.tmp.cleanup()

    def run_orient(self, *args, stdin_text=None):
        return subprocess.run(
            [sys.executable, str(BIN / "orient"), *args],
            env=self.env,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_apply_defaults_to_landscape_and_persists(self):
        res = self.run_orient("--apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("landscape (90)", res.stdout)
        data = json.loads(self.state_json.read_text())
        self.assertEqual(data[0]["transform"], "90")
        self.assertEqual((self.dir / "saved_orient").read_text().strip(), "90")

    def test_relative_and_named_rotations_and_scale(self):
        self.assertEqual(self.run_orient("landscape").returncode, 0)
        self.assertEqual(self.run_orient("cw").returncode, 0)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["transform"], "180")
        self.assertEqual(self.run_orient("flip").returncode, 0)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["transform"], "normal")
        self.assertEqual(self.run_orient("ccw").returncode, 0)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["transform"], "270")
        res = self.run_orient("scale", "1.5")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["scale"], 1.5)

    def test_interactive_menu(self):
        res = self.run_orient(stdin_text="1\nq\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["transform"], "90")

    def test_phone_screen_defaults_to_portrait(self):
        self.state_json.write_text(json.dumps([
            {
                "name": "DSI-1",
                "enabled": True,
                "transform": "90",
                "scale": 2.0,
                "modes": [{"width": 750, "height": 1334, "current": True}],
            }
        ]))
        res = self.run_orient("--apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(self.state_json.read_text())[0]["transform"], "normal")


class TestKbd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.sig_log = self.dir / "signals.log"
        # Fake wvkbd that records SIGUSR1/SIGUSR2 and updates WVKBD_STATE_FILE
        self.fake_wvkbd = make_executable(
            self.dir / "wvkbd-fake",
            f"""#!{sys.executable}
import os, signal, sys, time
from pathlib import Path
log = Path({str(self.sig_log)!r})
state = Path(os.environ["WVKBD_STATE_FILE"])
def on_hide(*_):
    log.open("a").write("HIDE\\n")
    state.write_text("0\\n")
def on_show(*_):
    log.open("a").write("SHOW\\n")
    state.write_text("1\\n")
def on_term(*_):
    log.open("a").write("TERM\\n")
    sys.exit(0)
signal.signal(signal.SIGUSR1, on_hide)
signal.signal(signal.SIGUSR2, on_show)
signal.signal(signal.SIGTERM, on_term)
log.open("a").write("START " + " ".join(sys.argv[1:]) + "\\n")
while True:
    time.sleep(0.1)
""",
        )
        self.env = os.environ.copy()
        self.env["XDG_RUNTIME_DIR"] = str(self.dir / "run")
        self.env["KBD_BINARY"] = str(self.fake_wvkbd)

    def tearDown(self):
        subprocess.run([sys.executable, str(BIN / "kbd"), "stop"], env=self.env, capture_output=True)
        self.tmp.cleanup()

    def run_kbd(self, *args):
        return subprocess.run(
            [sys.executable, str(BIN / "kbd"), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_start_hide_show_toggle_stop_lifecycle(self):
        res = self.run_kbd("start")
        self.assertEqual(res.returncode, 0, res.stderr)
        time.sleep(0.2)
        self.assertIn("visible", self.run_kbd("status").stdout)

        res = self.run_kbd("hide")
        self.assertEqual(res.returncode, 0, res.stderr)
        time.sleep(0.15)
        self.assertIn("hidden", self.run_kbd("status").stdout)

        res = self.run_kbd("toggle")
        self.assertEqual(res.returncode, 0, res.stderr)
        time.sleep(0.15)
        self.assertIn("visible", self.run_kbd("status").stdout)

        res = self.run_kbd("refit")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("visible", self.run_kbd("status").stdout)

        res = self.run_kbd("stop")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("stopped", self.run_kbd("status").stdout)

        lines = self.sig_log.read_text().splitlines()
        self.assertTrue(any(line.startswith("START ") and "--hidden" not in line for line in lines))
        self.assertIn("HIDE", lines)
        self.assertIn("SHOW", lines)


class TestWifi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "nmcli.log"
        self.fake_nmcli = make_executable(
            self.dir / "nmcli",
            f"""#!{sys.executable}
import sys
from pathlib import Path
args = sys.argv[1:]
Path({str(self.log)!r}).open("a").write(" ".join(args) + "\\n")
if args == ["radio", "wifi"]:
    print("enabled")
elif args == ["-t", "-f", "DEVICE,TYPE,STATE", "dev", "status"]:
    print("wlan0:wifi:connected")
elif args == ["-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS", "dev", "show", "wlan0"]:
    print("GENERAL.STATE:100 (connected)")
    print("GENERAL.CONNECTION:Lab\\\\:Net")
    print("IP4.ADDRESS[1]:192.0.2.42/24")
elif "wifi" in args and "list" in args and "IN-USE,SIGNAL,FREQ" in args:
    print("*:78:5180 MHz")
elif "wifi" in args and "list" in args:
    print("*:Lab\\\\:Net:78:WPA2:5180 MHz")
    print(" :CafeWiFi:55::2412 MHz")
    print(" :Lab\\\\:Net:40:WPA2:2437 MHz")
elif args == ["-t", "-f", "NAME,TYPE", "con", "show"]:
    print("Lab\\\\:Net:802-11-wireless")
elif args[:3] == ["dev", "wifi", "connect"]:
    print("Device 'wlan0' successfully activated.")
elif args[:2] == ["radio", "wifi"]:
    print("ok")
elif args[:2] == ["con", "delete"]:
    print("Connection deleted")
elif args[:2] == ["dev", "disconnect"]:
    print("Disconnected")
""",
        )
        self.env = os.environ.copy()
        self.env["NMCLI_BIN"] = str(self.fake_nmcli)

    def tearDown(self):
        self.tmp.cleanup()

    def run_wifi(self, *args, stdin_text=None):
        return subprocess.run(
            [sys.executable, str(BIN / "wifi"), *args],
            env=self.env,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_status_escapes_colon_and_scan_deduplicates(self):
        res = self.run_wifi("status")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Lab:Net", res.stdout)
        self.assertIn("192.0.2.42/24", res.stdout)
        self.assertIn("78%", res.stdout)

        scan = self.run_wifi("scan")
        self.assertEqual(scan.returncode, 0, scan.stderr)
        self.assertEqual(scan.stdout.count("Lab:Net"), 1)
        self.assertIn("CafeWiFi", scan.stdout)

    def test_connect_and_radio(self):
        res = self.run_wifi("connect", "CafeWiFi", "secret123")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("dev wifi connect CafeWiFi password secret123", self.log.read_text())

        res = self.run_wifi("off")
        self.assertEqual(res.returncode, 0)
        self.assertIn("radio wifi off", self.log.read_text())


class TestPwr(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

        # Fake /sys/class/power_supply
        ps = self.dir / "power_supply"
        bat = ps / "battery"
        bat.mkdir(parents=True)
        (bat / "type").write_text("Battery\n")
        (bat / "present").write_text("1\n")
        (bat / "capacity").write_text("82\n")
        (bat / "status").write_text("Discharging\n")
        (bat / "current_now").write_text("-161000\n")
        (bat / "voltage_now").write_text("4120000\n")
        usb = ps / "usb"
        usb.mkdir(parents=True)
        (usb / "type").write_text("USB\n")
        (usb / "online").write_text("1\n")

        # Fake /sys/class/backlight
        bl = self.dir / "backlight" / "panel0"
        bl.mkdir(parents=True)
        (bl / "max_brightness").write_text("1000\n")
        (bl / "brightness").write_text("500\n")
        (bl / "actual_brightness").write_text("500\n")
        self.bl_file = bl / "brightness"

        # Fake wpctl
        self.vol_file = self.dir / "vol_state"
        self.vol_file.write_text("Volume: 0.40\n")
        self.fake_wpctl = make_executable(
            self.dir / "wpctl",
            f"""#!{sys.executable}
import sys
from pathlib import Path
vf = Path({str(self.vol_file)!r})
args = sys.argv[1:]
if args[0] == "get-volume":
    print(vf.read_text().strip())
elif args[0] == "set-volume":
    pct = int(args[2].rstrip("%"))
    vf.write_text(f"Volume: {{pct / 100:.2f}}\\n")
elif args[0] == "set-mute":
    cur = vf.read_text().strip()
    vf.write_text(cur.replace(" [MUTED]", "") + "\\n" if "MUTED" in cur else cur + " [MUTED]\\n")
""",
        )

        # Fake omarchy-powerd UNIX socket
        self.powerd_sock = self.dir / "powerd.sock"
        self.powerd_received = []
        self._stop_powerd = False
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.powerd_sock))
        self._server.listen(8)
        self._server.settimeout(0.1)

        def serve():
            while not self._stop_powerd:
                try:
                    conn, _ = self._server.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                with conn:
                    req = conn.recv(64).decode().strip()
                    self.powerd_received.append(req)
                    reply = b"ON\n" if req == "status" else b"ok\n"
                    conn.sendall(reply)

        self._thread = threading.Thread(target=serve, daemon=True)
        self._thread.start()

        self.env = os.environ.copy()
        self.env["OMARCHY_POWER_SUPPLY_PATH"] = str(ps)
        self.env["OMARCHY_BACKLIGHT_DIR"] = str(self.dir / "backlight")
        self.env["OMARCHY_POWERD_SOCK"] = str(self.powerd_sock)
        self.env["WPCTL_BIN"] = str(self.fake_wpctl)
        self.env["OMARCHY_CONSOLE_CONFIG"] = str(self.dir / "console.conf")
        self.env["OMARCHY_STAY_AWAKE_FILE"] = str(self.dir / "stay-awake")

    def tearDown(self):
        self._stop_powerd = True
        self._server.close()
        self._thread.join(timeout=2)
        self.tmp.cleanup()

    def run_pwr(self, *args):
        return subprocess.run(
            [sys.executable, str(BIN / "pwr"), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_status_reports_battery_and_external_power_separately(self):
        res = self.run_pwr("status")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("82% (Discharging)", res.stdout)
        self.assertIn("-161.0 mA", res.stdout)
        self.assertIn("external power: connected", res.stdout)
        self.assertIn("brightness:     50%", res.stdout)
        self.assertIn("powerd state:   ON", res.stdout)

    def test_brightness_and_hw_keys_and_zero_guard(self):
        self.assertEqual(self.run_pwr("brightness", "75").stdout.strip(), "75%")
        self.assertEqual(self.bl_file.read_text().strip(), "750")

        # Default hw-key mode is brightness
        self.assertEqual(self.run_pwr("hw-key", "up").returncode, 0)
        self.assertEqual(self.bl_file.read_text().strip(), "800")

        # Switch hw-key mode to volume
        self.assertEqual(self.run_pwr("keys", "volume").returncode, 0)
        self.assertEqual(self.run_pwr("hw-key", "up").returncode, 0)
        self.assertIn("45%", self.run_pwr("vol").stdout)

        # Zero guard: stepping brightness while dark (0) leaves panel dark
        self.bl_file.write_text("0\n")
        self.assertEqual(self.run_pwr("brightness", "+5%").stdout.strip(), "0%")
        self.assertEqual(self.bl_file.read_text().strip(), "0")

    def test_blank_and_wake_talk_to_powerd(self):
        self.assertEqual(self.run_pwr("blank").returncode, 0)
        self.assertEqual(self.run_pwr("wake").returncode, 0)
        self.assertIn("lock", self.powerd_received)
        self.assertIn("wake", self.powerd_received)

    def test_awake_toggle_on_off_and_apply(self):
        # Toggle ON via standalone `awake` command
        res = subprocess.run([str(BIN / "awake")], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("awake: ON", res.stdout)
        self.assertIn("idle-config 0 0", self.powerd_received)
        self.assertIn("awake mode:     ON", self.run_pwr("status").stdout)

        # Toggle OFF
        res2 = subprocess.run([str(BIN / "awake")], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn("awake: OFF", res2.stdout)
        self.assertIn("idle-config 300 300", self.powerd_received)


class TestLockShim(unittest.TestCase):
    def test_ipc_protocol_matches_omarchy_shell(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            powerd_sock = d / "powerd.sock"
            powerd_msgs = []
            stop = False
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(powerd_sock))
            srv.listen(4)
            srv.settimeout(0.1)

            def serve():
                while not stop:
                    try:
                        c, _ = srv.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    with c:
                        powerd_msgs.append(c.recv(64).decode().strip())
                        c.sendall(b"ok\n")

            t = threading.Thread(target=serve, daemon=True)
            t.start()

            env = os.environ.copy()
            env["XDG_RUNTIME_DIR"] = str(d)
            env["OMARCHY_PATH"] = "/usr/share/omarchy"
            env["WAYLAND_DISPLAY"] = "wayland-0"
            env["OMARCHY_POWERD_SOCK"] = str(powerd_sock)
            env["LABWC_PID"] = "0"

            proc = subprocess.Popen([sys.executable, str(BIN / "omarchy-console-lockshim")], env=env)
            try:
                digest = hashlib.md5(b"/usr/share/omarchy/shell\nwayland-0").hexdigest()[:16]
                display_sock = d / "omarchy-shell-display-wayland-0.sock"
                hash_sock = d / f"omarchy-shell-{digest}.sock"
                for _ in range(40):
                    if display_sock.exists() and hash_sock.exists():
                        break
                    time.sleep(0.05)
                self.assertTrue(display_sock.exists(), "display lockshim socket was not created")
                self.assertTrue(hash_sock.exists(), "hash lockshim socket was not created")

                def send(path: Path, msg: str) -> str:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                        c.settimeout(2.0)
                        c.connect(str(path))
                        c.sendall(msg.encode())
                        return c.recv(256).decode()

                for sock_path in (display_sock, hash_sock):
                    self.assertEqual(send(sock_path, "lock\x1flock\x1e"), "OK\x1fok\x1e")
                    self.assertEqual(send(sock_path, "lock\x1fstatus\x1e"), 'OK\x1f{"secure":true}\x1e')
                    self.assertEqual(send(sock_path, "lock\x1fwoke\x1e"), "OK\x1f\x1e")
                self.assertIn("unlocked", powerd_msgs)
            finally:
                proc.terminate()
                proc.wait(timeout=3)
                stop = True
                srv.close()
                t.join(timeout=2)


class TestInstallAndSessionSwitch(unittest.TestCase):
    def test_install_switch_backup_restore_and_uninstall(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            labwc = home / ".config/labwc"
            labwc.mkdir(parents=True)
            stock_rc = "<labwc_config><stock /></labwc_config>\n"
            stock_auto = "#!/bin/sh\n. /usr/share/omarchy/default/labwc/autostart\n"
            (labwc / "rc.xml").write_text(stock_rc)
            (labwc / "autostart").write_text(stock_auto)

            env = os.environ.copy()
            env["HOME"] = str(home)
            env["XDG_CONFIG_HOME"] = str(home / ".config")
            env["XDG_STATE_HOME"] = str(home / ".local/state")
            env["XDG_RUNTIME_DIR"] = str(home / "run")

            # Install + enable console mode without restarting host processes
            res = subprocess.run(
                ["bash", str(ROOT / "install.sh"), "--enable", "--no-restart"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("omarchy-console-session", (labwc / "rc.xml").read_text())
            self.assertNotIn("@BIN_DIR@", (labwc / "rc.xml").read_text())
            self.assertIn(str(home / ".local/bin"), (labwc / "rc.xml").read_text())
            self.assertEqual((home / ".local/state/omarchy-console/backup/rc.xml").read_text(), stock_rc)

            # Status reports console
            st = subprocess.run([str(home / ".local/bin/session-mode"), "status"], env=env, capture_output=True, text=True)
            self.assertIn("mode:   console", st.stdout)

            # Running console mode a second time must NOT overwrite stock backup
            subprocess.run([str(home / ".local/bin/session-mode"), "console", "--no-restart"], env=env, check=True)
            self.assertEqual((home / ".local/state/omarchy-console/backup/rc.xml").read_text(), stock_rc)

            # Switch back to desktop restores exact stock files
            subprocess.run([str(home / ".local/bin/session-mode"), "desktop", "--no-restart"], env=env, check=True)
            self.assertEqual((labwc / "rc.xml").read_text(), stock_rc)
            self.assertEqual((labwc / "autostart").read_text(), stock_auto)

            # Toggle switches back to console, uninstall restores desktop and cleans up
            subprocess.run([str(home / ".local/bin/session-mode"), "toggle", "--no-restart"], env=env, check=True)
            self.assertIn("omarchy-console-session", (labwc / "rc.xml").read_text())

            un = subprocess.run(
                ["bash", str(ROOT / "install.sh"), "--uninstall", "--no-restart"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(un.returncode, 0, un.stderr)
            self.assertEqual((labwc / "rc.xml").read_text(), stock_rc)
            self.assertFalse((home / ".local/bin/session-mode").exists())
            self.assertFalse((home / ".config/omarchy-console").exists())


if __name__ == "__main__":
    unittest.main()
