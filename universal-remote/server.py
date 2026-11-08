#!/usr/bin/env python3
"""Universal-Fernbedienung: Webserver fürs Handy. Nur Python-Standardbibliothek.

Start:  python3 server.py            (Port 8080, Konfig: config.json)
Handy:  im selben WLAN  http://<PC-IP>:8080  öffnen -> "Zum Startbildschirm".
"""
import json, os, socket, subprocess, sys, urllib.request, hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("REMOTE_CONFIG", os.path.join(BASE, "config.json"))

# Standard-Tasten -> Android-Keycode (ADB) bzw. Roku-Key (ECP)
ADB_KEYS = {"power": 26, "up": 19, "down": 20, "left": 21, "right": 22, "ok": 23,
            "back": 4, "home": 3, "menu": 82, "vol_up": 24, "vol_down": 25,
            "mute": 164, "play": 85, "next": 87, "prev": 88, "ch_up": 166, "ch_down": 167}
ROKU_KEYS = {"power": "Power", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
             "ok": "Select", "back": "Back", "home": "Home", "menu": "Info",
             "vol_up": "VolumeUp", "vol_down": "VolumeDown", "mute": "VolumeMute",
             "play": "Play", "next": "Fwd", "prev": "Rev", "ch_up": "ChannelUp", "ch_down": "ChannelDown"}


def load():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def wol(mac):
    mac = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(b"\xff" * 6 + mac * 16, ("255.255.255.255", 9))


def http_call(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status


def send(device, key):
    """Sendet Taste `key` an `device`. Gibt Meldung zurück oder wirft Exception."""
    t = device["type"]
    if t == "demo":
        return "demo"
    if t == "roku":
        if key not in ROKU_KEYS:
            raise ValueError("Taste nicht unterstützt")
        return http_call(f"http://{device['host']}:8060/keypress/{ROKU_KEYS[key]}", "POST")
    if t == "adb":  # Android TV / Fire TV / Shield (ADB-Debugging am Gerät aktivieren)
        if key not in ADB_KEYS:
            raise ValueError("Taste nicht unterstützt")
        target = f"{device['host']}:{device.get('port', 5555)}"
        subprocess.run(["adb", "connect", target], capture_output=True, timeout=5)
        subprocess.run(["adb", "-s", target, "shell", "input", "keyevent", str(ADB_KEYS[key])],
                       check=True, capture_output=True, timeout=5)
        return "ok"
    if t == "wol":  # nur Einschalten
        if key != "power":
            raise ValueError("WOL kann nur 'power'")
        wol(device["mac"])
        return "ok"
    if t == "http":  # beliebig: Home Assistant, Shelly, Tasmota, IR-Bridge (Broadlink etc.)
        cmd = device["commands"].get(key)
        if not cmd:
            raise ValueError("Taste nicht belegt")
        return http_call(cmd["url"], cmd.get("method", "GET"), cmd.get("body"))
    raise ValueError(f"Unbekannter Typ {t}")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _auth(self):
        pin = str(load().get("pin", ""))
        return not pin or hmac.compare_digest(self.headers.get("X-Pin", ""), pin)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/devices":
            if not self._auth():
                return self._json(401, {"error": "PIN falsch"})
            return self._json(200, [{"id": k, "name": d["name"], "type": d["type"],
                                     "keys": sorted(d["commands"]) if d["type"] == "http" else None}
                                    for k, d in load()["devices"].items()])
        if path == "/api/status":
            return self._json(200, {"pin_required": bool(load().get("pin"))})
        files = {"/": ("index.html", "text/html; charset=utf-8"),
                 "/manifest.json": ("manifest.json", "application/manifest+json"),
                 "/icon.svg": ("icon.svg", "image/svg+xml")}
        if path in files:
            n, ct = files[path]
            b = open(os.path.join(BASE, "static", n), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/send":
            return self._json(404, {"error": "not found"})
        if not self._auth():
            return self._json(401, {"error": "PIN falsch"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            dev = load()["devices"][body["device"]]
            send(dev, body["key"])
            self._json(200, {"ok": True})
        except KeyError:
            self._json(400, {"error": "Gerät unbekannt"})
        except Exception as e:
            self._json(502, {"error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except OSError:
        ip = "<PC-IP>"
    print(f"Fernbedienung läuft: http://{ip}:{port}  (Handy im selben WLAN)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
