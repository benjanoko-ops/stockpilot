#!/usr/bin/env python3
"""Universal-Fernbedienung: Webserver fürs Handy. Nur Python-Standardbibliothek.

Start:  python3 server.py            (Port 8080, Konfig: config.json)
Handy:  im selben WLAN  http://<PC-IP>:8080  öffnen -> "Zum Startbildschirm".
"""
import base64, json, os, socket, ssl, struct, subprocess, sys, time, urllib.request, hmac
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


# Samsung Smart TV (Tizen, ca. 2016+): WebSocket-API. Beim ersten Mal muss am TV "Zulassen" gewählt werden.
SAMSUNG_KEYS = {"power": "KEY_POWER", "up": "KEY_UP", "down": "KEY_DOWN", "left": "KEY_LEFT",
                "right": "KEY_RIGHT", "ok": "KEY_ENTER", "back": "KEY_RETURN", "home": "KEY_HOME",
                "menu": "KEY_MENU", "vol_up": "KEY_VOLUP", "vol_down": "KEY_VOLDOWN", "mute": "KEY_MUTE",
                "play": "KEY_PLAY", "next": "KEY_FF", "prev": "KEY_REWIND", "ch_up": "KEY_CHUP",
                "ch_down": "KEY_CHDOWN", "source": "KEY_SOURCE", "info": "KEY_INFO", "guide": "KEY_GUIDE",
                "pause": "KEY_PAUSE", "stop": "KEY_STOP", "hdmi": "KEY_HDMI"}
TOKENS = os.path.join(BASE, "tokens.json")


def _ws_send(sock, text):
    d = text.encode()
    n = len(d)
    hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
    mask = os.urandom(4)
    sock.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(d)))


def _recvn(sock, n):
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("Verbindung geschlossen")
        buf += c
    return buf


def _ws_recv(sock):
    b1, b2 = _recvn(sock, 2)
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack(">H", _recvn(sock, 2))[0]
    elif n == 127:
        n = struct.unpack(">Q", _recvn(sock, 8))[0]
    return b1 & 0x0F, _recvn(sock, n)


def samsung_send(device, key):
    if key not in SAMSUNG_KEYS:
        raise ValueError("Taste nicht unterstützt")
    host, use_ssl = device["host"], device.get("ssl", True)
    port = device.get("port", 8002 if use_ssl else 8001)
    tokens = json.load(open(TOKENS)) if os.path.exists(TOKENS) else {}
    q = "name=" + base64.b64encode(b"Handy-Fernbedienung").decode()
    if tokens.get(host):
        q += "&token=" + tokens[host]
    try:
        sock = socket.create_connection((host, port), timeout=5)
    except OSError:
        if key == "power" and device.get("mac"):  # TV aus -> per Wake-on-LAN einschalten
            wol(device["mac"])
            return "wol"
        raise
    try:
        if use_ssl:
            ctx = ssl.create_default_context()
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # TV hat selbstsigniertes Zertifikat
            sock = ctx.wrap_socket(sock, server_hostname=host)
        wskey = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET /api/v2/channels/samsung.remote.control?{q} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                      f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {wskey}\r\n"
                      f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        resp = b""
        while not resp.endswith(b"\r\n\r\n"):  # byteweise, damit keine WS-Frames verschluckt werden
            resp += _recvn(sock, 1)
        if b" 101 " not in resp.split(b"\r\n")[0]:
            raise ConnectionError("TV lehnt Verbindung ab (WebSocket)")
        sock.settimeout(30 if not tokens.get(host) else 8)  # 1. Mal: Zeit zum Bestätigen am TV
        deadline = time.time() + sock.gettimeout()
        while True:
            if time.time() > deadline:
                raise TimeoutError("Keine Bestätigung vom TV – am TV 'Zulassen' wählen")
            op, payload = _ws_recv(sock)
            if op != 1:
                continue
            msg = json.loads(payload)
            ev = msg.get("event")
            if ev == "ms.channel.connect":
                tok = (msg.get("data") or {}).get("token")
                if tok:
                    tokens[host] = tok
                    json.dump(tokens, open(TOKENS, "w"))
                break
            if ev in ("ms.channel.timeOut", "ms.error"):
                raise PermissionError("TV hat die Verbindung nicht zugelassen")
        _ws_send(sock, json.dumps({"method": "ms.remote.control", "params": {
            "Cmd": "Click", "DataOfCmd": SAMSUNG_KEYS[key], "Option": "false", "TypeOfRemote": "SendRemoteKey"}}))
        time.sleep(0.15)
        return "ok"
    finally:
        sock.close()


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
    if t == "samsung":
        return samsung_send(device, key)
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
