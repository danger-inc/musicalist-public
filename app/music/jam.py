# musicalist – Jam im WLAN, wie auf dem Handy (Jam.kt): starten (Gastgeber) oder beitreten (Gast).
# Gastgeber: kleiner HTTP-Server auf Port 37530 mit 4-stelligem Code, mDNS-Eintrag _musicalist-jam._tcp (zeroconf),
# Browser-Seite für Gäste ohne App (gleich wie auf dem Handy). Gäste dürfen nur hinzufügen; ihre Titel landen vor
# Radio/Autoplay. Gast: Jam per mDNS finden oder Adresse eintippen; solange beigetreten, schicken „abspielen“,
# „als nächstes“ und „anhängen“ den Titel an den Gastgeber statt ihn selbst zu spielen (Player.jam_route).
# Protokoll (identisch mit der Handy-App): GET /api/state, GET /api/search?q=, POST /api/add {t, next},
# POST /api/ctl {op: next|prev|toggle|remove|seek, id} (nur Gäste mit Rechten; seek: id = Millisekunden; Ultra-Gäste zusätzlich
# play {t: Titel} = sofort spielen, jump {id} = in der Warteschlange anspringen, volume {id: 0–100}, move {id, to: Platz im Stand
# der Gäste (0 = läuft)}; Stand: you.ultra bzw. ultras); immer ?c=<code>&n=<name>&d=<geräte-kennung>.
# Titel als {id, t, a, al, d, th, src, sn}. Der Gastgeber kann Rechte geben, Geräte dafür merken (Einstellung
# jam_trusted), Gäste entfernen und die Jam umbenennen (jam_title). Im Stand stehen Rechte/Entfernte nur als Kurzform.
import base64, hashlib, json, os, secrets, socket, threading, time, urllib.parse, urllib.request

from gi.repository import GLib

import engine
from friends import relay_open

PORT = 37530
TYPE = "_musicalist-jam._tcp.local."
ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # ohne 0/O, 1/I
WEB = "https://musicserver.tailf63251.ts.net/jam#"   # Gastseite ohne App (Code nach „#“ geht nie an den Server)
RELAY = "https://ntfy.sh"                       # Internet-Weg (Ende-zu-Ende verschlüsselt, wie Jam.kt)


def norm_code(c):
    return "".join(ch for ch in (c or "").upper() if ch in ALPHA)


def _topic(code):
    return "mjam-" + hashlib.sha256(f"musicalist-jam-topic|{code}".encode()).hexdigest()[:24]


def _key(code):
    return hashlib.sha256(f"musicalist-jam-key|{code}".encode()).digest()


def _seal(code, obj):
    from handy_sync import box
    return base64.b64encode(box(_key(code), json.dumps(obj, ensure_ascii=False).encode())).decode()


def _open(code, msg):
    from handy_sync import unbox
    try:
        return json.loads(unbox(_key(code), base64.b64decode(msg)))
    except Exception:  # noqa: BLE001 – fremde/kaputte Nachricht
        return None


def _publish(code, obj):
    req = urllib.request.Request(f"{RELAY}/{_topic(code)}", data=_seal(code, obj).encode(), method="POST",
                                 headers={"Content-Type": "text/plain"})
    with relay_open(req, timeout=10) as r:
        r.read()


def slim(t):
    if not t:
        return None
    o = {"id": t.get("id"), "t": (t.get("t") or "")[:70], "a": (t.get("a") or "")[:50]}
    if t.get("src") == "jam":
        o["src"], o["sn"] = "jam", (t.get("sn") or "")[:24]
    elif t.get("src") in ("radio", "autoplay"):
        o["src"] = t["src"]
    return o


PERSON_HUES = (4, 32, 52, 135, 175, 205, 262, 316)


def person_hue(name):
    """Feste Farbe je Person (wer hat den Titel eingereiht) – gleiche Rechnung wie Handy-App und Browser-Seite."""
    h = 0
    for ch in (name or "").lower():
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return PERSON_HUES[h % len(PERSON_HUES)]


def person_color(name, dark=True):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(person_hue(name) / 360, 0.70 if dark else 0.40, 0.70 if dark else 0.62)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def remote_pos(st):
    """Stelle (s) im laufenden Titel des Gastgebers: st = Startzeit (spielt), pp = Stelle bei Pause (beides ms)."""
    now = time.time() * 1000
    if st.get("playing") and st.get("st"):
        p = now - st["st"]
    elif "pp" in st:
        p = st["pp"]
    else:
        p = (st.get("pos") or 0) + ((now - st.get("_at", now)) if st.get("playing") else 0)
    d = st.get("du") or 0
    p = max(0, min(p, d)) if d else max(0, p)
    return p / 1000


def to_proto(t):
    """engine-Titel → Protokoll."""
    src = t.get("_src") or ()
    o = {"id": t["videoId"], "t": t.get("title") or "?", "a": t.get("artist") or "", "al": t.get("album") or None,
         "d": int(t.get("duration") or 0), "th": t.get("thumb") or f"https://i.ytimg.com/vi/{t['videoId']}/hqdefault.jpg"}
    if src:
        o["src"] = src[0]
        if len(src) > 1 and src[1]:
            o["sn"] = str(src[1])
    return o


def from_proto(o):
    return {"videoId": o["id"], "title": o.get("t") or "?", "artist": o.get("a") or "", "album": o.get("al") or "",
            "duration": int(o.get("d") or 0), "thumb": o.get("th") or "", "artistId": None, "albumId": None}


def person_id():
    """Kurzkennung der Person (aus dem Konto-Namen, verrät ihn nicht): alle Geräte eines Kontos haben dieselbe – so zählt der
    Gastgeber PC + Handy derselben Person in einer Marmelade nur einmal."""
    try:
        import account
        a = account._ACCT
        n = (a.name if a is not None and a.on else "") or ""
    except Exception:  # noqa: BLE001
        n = ""
    return hashlib.sha256(f"musicalist-person|{n.lower()}".encode()).hexdigest()[:12] if n else ""


def host_name():
    """Anzeigename dieses Geräts (nur zum Unterscheiden der eigenen Geräte): selbst gewählt, sonst „<anmeldename> pc“, ohne Konto der Rechnername."""
    own = (engine.setting("device_name") or "").strip().lower()
    if own:
        return own[:30]
    try:
        import account
        a = account._ACCT
        who = (a.name if a is not None and a.on else "") or ""
    except Exception:  # noqa: BLE001
        who = ""
    return f"{who} pc" if who else (socket.gethostname().split(".")[0] or "pc").lower()


def jam_title():
    return (engine.setting("jam_title") or "").strip() or f"marmelade von {host_name()}"


def device_id():
    """Eigene zufällige Geräte-Kennung (bleibt) – daran erkennt ein Gastgeber gemerkte Geräte."""
    d = engine.setting("device_id")
    if not d:
        d = secrets.token_hex(10)
        engine.set_setting("device_id", d)
    return d


def hid(dev):
    """Öffentliche Kurzform einer Kennung (steht im Stand; die Kennung selbst nicht)."""
    return hashlib.sha256(f"musicalist-jam-dev|{dev}".encode()).hexdigest()[:12]


def _gkey(name, dev):
    dev = (dev or "").strip()[:40]
    return dev if len(dev) >= 8 else f"n:{name}"


def trusted(own=True):
    """Gemerkte Geräte (Kennung → Name). own: dazu die eigenen, per Handy-Abgleich gekoppelten Geräte – die haben immer Rechte."""
    t = dict(engine.setting("jam_trusted") or {})
    if own:
        try:
            import json as _j
            with open(os.path.join(engine.DATA, "handy.json")) as f:
                for d in _j.load(f).values():
                    if d.get("jam"):
                        t.setdefault(d["jam"], (d.get("name") or "handy") + " (gekoppelt)")
        except (OSError, ValueError, AttributeError):
            pass
        for d in (engine.setting("acct_devs") or {}).values():          # alle Geräte des Kontos (Handy, weitere Rechner)
            if isinstance(d, dict) and len(str(d.get("jd") or "")) >= 8:
                t.setdefault(d["jd"], (d.get("name") or "gerät") + " (gekoppelt)")
    return t


def local_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return ips


def _on_main(fn, timeout=3):
    """fn im GTK-Thread ausführen und auf das Ergebnis warten (der Player ist nicht threadsicher)."""
    if threading.current_thread() is threading.main_thread():
        return fn()
    box, ev = {}, threading.Event()

    def run():
        try:
            box["r"] = fn()
        except Exception as e:  # noqa: BLE001
            box["e"] = e
        ev.set()
        return False
    GLib.idle_add(run)
    if not ev.wait(timeout):
        raise TimeoutError("player antwortet nicht")
    if "e" in box:
        raise box["e"]
    return box.get("r")


class Jam:
    def __init__(self, player):
        self.p = player
        self.httpd = None
        self.zc = None
        self.code = ""
        self.guests = {}            # key (Geräte-Kennung oder n:<name>) → {"name", "seen", "added", "admin", "dev"}
        self.kicked = set()
        self.out_dev = ""           # Ausgabegerät: "" = dieser Rechner, sonst Kennung (key) eines gekoppelten Gast-Geräts
        self.events = []
        self.joined = None          # Gast: {"host", "port", "code", "name", "host_name"}
        self.listeners = []         # fn() bei Änderungen (Oberfläche)
        self.colors = ("#faf8ff", "#1b1b21", "#4c5c92")
        self.error = None
        self.say = None             # fn(text) der Oberfläche für Meldungen
        self.lan_ok = False         # auch im WLAN erreichbar (Browser-Gäste)
        self.net_status = ""        # Internet-Weg: verbunden / verbindet … / Fehler
        self._net_gen = 0
        self._net_state = None
        self._net_state_at = 0
        self._kick = False
        self.knocks = {}            # Gastgeber: Anklopfende key → {"name", "at", "state": wait|ok|no}
        self.remote = None          # Gast: letzter Stand des Gastgebers (+ "_at" = abgeholt, ms)
        self._poll_gen = 0
        self._poke_at = 0
        self.offers = {}            # gekoppeltes Gerät hat eine Marmelade gestartet: Dienstname → {"title","host","port","ips","who"}
        self._watch_zc = None

    # ----- Anklopfen (im WLAN gefunden, ohne Code): Gastgeber lässt rein, gemerkte Geräte sofort -----
    def knock(self, name, dev):
        key = _gkey(name, dev)
        if key in self.kicked:
            return {"status": "no"}
        # Rechte = immer reinlassen: gemerkte Geräte und alle, die in dieser Marmelade schon Rechte haben
        if key in trusted() or (self.guests.get(key) or {}).get("admin"):
            return {"status": "ok", "code": self.code}
        now = time.time()
        k = self.knocks.get(key)
        if k is None or (k["state"] == "wait" and now - k["at"] > 120):
            self.knocks = {kk: v for kk, v in self.knocks.items() if now - v["at"] < 120}
            self.knocks[key] = {"name": name, "at": now, "state": "wait"}
            self._event(f"{name} möchte beitreten – „reinlassen“ unter marmelade")
            if self.say:
                GLib.idle_add(lambda: self.say(f"󰌹 {name} möchte der marmelade beitreten (warteschlange → reinlassen)") and False)
            return {"status": "wait"}
        if k["state"] == "ok":
            return {"status": "ok", "code": self.code}
        return {"status": k["state"]}

    def knock_list(self):
        """Wartende Beitrittsanfragen (für Gäste mit Rechten: sie können sie annehmen)."""
        now = time.time()
        return [{"k": k, "n": v["name"]} for k, v in self.knocks.items() if v["state"] == "wait" and now - v["at"] < 120]

    def answer_knock(self, key, ok):
        k = self.knocks.get(key)
        if k:
            k["state"], k["at"] = ("ok" if ok else "no"), time.time()
            self._notify()

    def knock_join(self, found, name, status=None):
        """Gast: gefundene Marmelade ohne Code – anklopfen, warten bis reingelassen (max. 2 min), dann beitreten."""
        nm = (name or host_name()).strip()
        hosts = list(found[3]) if len(found) > 3 else [found[1]]
        last = None
        for h in hosts:
            url = f"http://{h}:{found[2]}/api/knock?" + urllib.parse.urlencode({"n": nm, "d": device_id()})
            end = time.time() + 120
            try:
                while time.time() < end:
                    r = self._get(url, timeout=3)
                    if r.get("status") == "ok":
                        return self.join(h, found[2], r["code"], nm, hosts)
                    if r.get("status") == "no":
                        raise RuntimeError("der gastgeber hat abgelehnt")
                    if status:
                        status("wartet, bis der gastgeber dich reinlässt …")
                    time.sleep(1.5)
                raise RuntimeError("der gastgeber hat nicht reagiert – code eintippen geht auch")
            except RuntimeError as e:
                # ältere Gastgeber kennen /api/knock nicht → „code falsch“ bzw. 404
                if str(e) in ("code falsch", "http 404", "?"):
                    raise RuntimeError("der gastgeber hat eine ältere version – bitte code eintippen") from None
                raise
            except OSError as e:
                last = e
        raise RuntimeError(f"gastgeber im wlan nicht erreichbar ({last})")

    # ----- Gekoppelte Geräte: startet eines eine Marmelade, kommt hier eine Anfrage zum Mitmachen -----
    @staticmethod
    def paired_ids():
        """Marmelade-Kennungen der per Abgleich gekoppelten Geräte (Kennung → Name)."""
        return {k: v.replace(" (gekoppelt)", "") for k, v in trusted(True).items() if str(v).endswith("(gekoppelt)")}

    def watch(self):
        """Im Hintergrund nach Marmeladen im WLAN lauschen; die eines gekoppelten Geräts werden als Anfrage angeboten (self.offers)."""
        if self._watch_zc is not None:
            return
        try:
            from zeroconf import IPVersion, ServiceBrowser, Zeroconf
        except ImportError:
            return
        jam = self

        class L:
            def _take(self, z, typ, name):
                def run():
                    try:
                        info = z.get_service_info(typ, name, timeout=2000)
                        if not info or not info.addresses:
                            return
                        d = (info.properties.get(b"d") or b"").decode("utf-8", "ignore")
                        who = jam.paired_ids().get(d)
                        if not who or d == device_id():
                            return
                        ips = [socket.inet_ntoa(a) for a in info.addresses if len(a) == 4]
                        mine = {i.rsplit(".", 1)[0] for i in local_ips()}
                        ips.sort(key=lambda i: 0 if i.rsplit(".", 1)[0] in mine else 1)
                        if not ips or jam.hosting or jam.joined is not None:
                            return
                        jam.offers[name] = {"title": name.split("._")[0], "host": ips[0], "port": info.port, "ips": ips, "who": who}
                        jam._event(f"{who} hat eine marmelade gestartet – mitmachen?")
                        jam._notify()
                        if jam.say:
                            GLib.idle_add(lambda: jam.say(f"󰀂 {who} hat eine marmelade gestartet – unter marmelade mitmachen") and False)
                    except Exception as e:  # noqa: BLE001
                        engine.log(f"jam watch: {e!r}")
                threading.Thread(target=run, daemon=True).start()

            def add_service(self, z, typ, name):
                self._take(z, typ, name)

            def update_service(self, z, typ, name):
                if name not in jam.offers:
                    self._take(z, typ, name)

            def remove_service(self, z, typ, name):
                if jam.offers.pop(name, None) is not None:
                    jam._notify()
        try:
            self._watch_zc = Zeroconf(ip_version=IPVersion.V4Only)
            ServiceBrowser(self._watch_zc, TYPE, L())
        except Exception as e:  # noqa: BLE001
            engine.log(f"jam watch: {e!r}")
            self._watch_zc = None

    def accept_offer(self, name, status=None):
        """Gast: Angebot eines gekoppelten Geräts annehmen (blockierend). Der Gastgeber lässt gekoppelte Geräte sofort herein."""
        o = self.offers.get(name)
        if not o:
            raise RuntimeError("die marmelade ist schon vorbei")
        found = (o["title"], o["host"], o["port"], o["ips"])
        res = self.knock_join(found, host_name(), status)
        self.offers.pop(name, None)
        self._notify()
        return res

    # ----- Gast: Stand mitlesen und im Player spiegeln („läuft“ zeigt überall dasselbe) -----
    def poke(self):
        """Gleich neu abfragen (nach eigenem Steuerbefehl)."""
        self._poke_at = time.time()

    def _start_poll(self):
        self._poll_gen += 1
        gen = self._poll_gen

        def run():
            last = 0
            while gen == self._poll_gen and self.joined is not None:
                due = 1 if self.joined.get("net") else 2
                if time.time() - last >= due or self._poke_at > last:
                    last = time.time()
                    try:
                        st = self.remote_state()
                    except Exception:  # noqa: BLE001 – Gastgeber kurz weg: alten Stand behalten
                        st = self.remote
                    if gen != self._poll_gen:
                        break
                    if st is not None and st is not self.remote:
                        st = {**st, "_at": time.time() * 1000}
                    self.remote = st
                    fr = getattr(self.p, "friends", None)
                    if fr is not None:
                        try:
                            fr.jam_changed()
                        except Exception:  # noqa: BLE001
                            pass
                time.sleep(0.2)
        threading.Thread(target=run, daemon=True, name="jam-gast").start()

        def tick():
            if gen != self._poll_gen or self.joined is None:
                return False
            st = self.remote
            if st is not None:
                tracks = []
                for o in ([st["now"]] if st.get("now") else []) + list(st.get("queue") or []):
                    try:
                        t = from_proto(o)
                    except (KeyError, TypeError):
                        continue
                    if o.get("src"):
                        t["_src"] = (o["src"], o.get("sn") or "")
                    tracks.append(t)
                dur = (st.get("du") or 0) / 1000 or (tracks[0]["duration"] if tracks else 0)
                self.p.mirror(tracks, bool(st.get("playing")), remote_pos(st), dur, self.am_admin(st), st.get("vol"), audible=self.out_here(st))
            return True
        GLib.timeout_add(500, tick)

    # ----- allgemein -----
    def _notify(self):
        for fn in list(self.listeners):
            GLib.idle_add(lambda f=fn: f() and False)
        fr = getattr(self.p, "friends", None)
        if fr is not None:
            try:
                fr.jam_changed()
            except Exception:  # noqa: BLE001 – Freunde-Meldung darf die Marmelade nie stören
                pass

    _hosting = False

    @property
    def hosting(self):
        return self._hosting

    def url(self):
        ips = local_ips()
        return f"http://{ips[0]}:{PORT}/?c={self.code}" if ips else None

    # ================= Gastgeber =================
    def start(self):
        if self.httpd is not None:
            return True
        from http.server import ThreadingHTTPServer
        self.code = "".join(secrets.choice(ALPHA) for _ in range(6))
        self.guests, self.events, self.error, self.kicked, self.knocks = {}, [], None, set(), {}
        self._hosting = True
        # im WLAN (auch für Browser-Gäste) – geht der Port nicht, läuft die Jam trotzdem übers Internet
        try:
            self.httpd = ThreadingHTTPServer(("0.0.0.0", PORT), self._handler())
            self.httpd.daemon_threads = True
            self.httpd.timeout = 5
            threading.Thread(target=self.httpd.serve_forever, daemon=True, name="jam").start()
            threading.Thread(target=self._announce, daemon=True).start()
            self.lan_ok = True
        except OSError as e:
            self.httpd, self.lan_ok = None, False
            self.error = f"im wlan nicht erreichbar (port {PORT}: {e.strerror}) – läuft übers internet"
        self._net_host()
        self._notify()
        return True

    def stop(self):
        self._hosting = False
        if self.out_dev:
            self.out_dev = ""
            _on_main(lambda: self.p.set_silent(False))
        self._net_stop()
        if self.httpd is not None:
            srv, self.httpd = self.httpd, None
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        if self.zc is not None:
            zc, self.zc = self.zc, None
            threading.Thread(target=lambda: zc.close(), daemon=True).start()
        self._notify()

    def _announce(self):
        try:
            from zeroconf import IPVersion, ServiceInfo, Zeroconf
        except ImportError:
            return
        try:
            ips = local_ips()
            info = ServiceInfo(TYPE, f"{jam_title()[:60]}.{TYPE}", port=PORT,
                               addresses=[socket.inet_aton(i) for i in ips], properties={"v": "1", "d": device_id()},
                               server=f"{host_name()}-jam.local.")
            zc = Zeroconf(ip_version=IPVersion.V4Only)
            zc.register_service(info)
            self.zc = zc
        except Exception as e:  # noqa: BLE001
            engine.log(f"jam mdns: {e}")

    def _event(self, text):
        self.events = ([text] + self.events)[:20]
        self._notify()
        if self.say:
            GLib.idle_add(lambda: self.say(f"󰀂 {text}") and False)

    def _seen(self, name, key, person=""):
        g = self.guests.get(key)
        if g is None:
            tr = key in trusted()
            self._event(f"{name} ist der marmelade beigetreten" + (" (gemerkt: hat rechte)" if tr else ""))
            g = self.guests[key] = {"added": 0, "admin": tr, "dev": None if key.startswith("n:") else key}
        g["name"], g["seen"] = name, time.time()
        if person:
            g["person"] = str(person)[:16]

    def is_admin(self, key):
        return bool((self.guests.get(key) or {}).get("admin")) or key in trusted() or self.is_ultra(key)

    def is_ultra(self, key):
        """Ultra: alle Rechte des Gastgebers fürs Abspielen – zusätzlich zu den Rechten auch Titel sofort spielen und in der
        Warteschlange anspringen. Gilt nur für diese Marmelade (wird nicht gemerkt)."""
        # eigene Geräte (gekoppelt / gleiches Konto) haben immer alle Rechte
        return bool((self.guests.get(key) or {}).get("ultra")) or (len(str(key)) >= 8 and key in self.paired_ids())

    def set_ultra(self, key, on):
        g = self.guests.get(key)
        if not g:
            return
        g["ultra"] = bool(on)
        if on:
            g["admin"] = True
        self._event(f"{g['name']} ist jetzt ultra (alle gastgeber-rechte)" if on else f"{g['name']} ist nicht mehr ultra")
        self._kick = True

    # ----- Gastgeber verwaltet Gäste -----
    def set_admin(self, key, on):
        g = self.guests.get(key)
        if not g:
            return
        if not on and key in trusted(False):
            tr = trusted(False)
            tr.pop(key, None)
            engine.set_setting("jam_trusted", tr)
        g["admin"] = on
        if on and g.get("dev") and g["dev"] not in trusted(False):       # Rechte merken das Gerät: kommt künftig automatisch rein
            tr = trusted(False)
            tr[g["dev"]] = g.get("name") or g["dev"][:6]
            engine.set_setting("jam_trusted", tr)
        if not on:
            g["ultra"] = False
        self._event(f"{g['name']} hat jetzt gastgeber-rechte (kommt künftig automatisch rein)" if on else f"{g['name']} hat keine rechte mehr")
        self._kick = True

    def trust(self, key, on):
        g = self.guests.get(key) or {}
        dev = g.get("dev") or (None if key.startswith("n:") else key)
        if not dev:
            return
        tr = trusted(False)
        if on:
            tr[dev] = g.get("name") or dev[:6]
            if g:
                g["admin"] = True
        else:
            tr.pop(dev, None)
        engine.set_setting("jam_trusted", tr)
        if g:
            self._event(f"{g['name']}: gerät gemerkt (immer rechte)" if on else f"{g['name']}: gerät vergessen")
        self._kick = True

    def kick(self, key):
        g = self.guests.pop(key, None) or {}
        self.kicked.add(key)
        self._event(f"{g.get('name', 'gast')} wurde aus der marmelade entfernt")
        self._kick = True

    def rename(self, title):
        engine.set_setting("jam_title", (title or "").strip()[:40])
        self._kick = True
        self._notify()

    def _groups(self):
        """Gäste nach Person gruppiert (Liste von Listen (Schlüssel, Gast)); eigene Geräte fehlen."""
        own, me = self.paired_ids(), person_id()
        groups = {}
        for k, g in self.guests.items():
            pid = g.get("person") or ""
            if k in own or (me and pid == me):
                continue
            groups.setdefault(pid or k, []).append((k, g))
        return sorted(groups.values(), key=lambda l: (l[0][1].get("name") or "").lower())

    def roles(self, st):
        gs = sorted(self.guests.items(), key=lambda kv: (kv[1].get("name") or "").lower())
        st["title"] = jam_title()
        st["guests"] = [g.get("name") for _, g in gs]
        # Gezählt wird nach Person: Geräte desselben Kontos in dieser Marmelade sind eine Person; eigene Geräte zählen gar nicht.
        # „l“ = hört gerade mit (kürzlich gemeldet)
        now = time.time()
        groups = self._groups()
        st["guests"] = [grp[0][1].get("name") for grp in groups]
        st["people"] = [{"n": (grp[0][1].get("name") or "")[:24], "a": any(self.is_admin(k) for k, _ in grp), "u": any(self.is_ultra(k) for k, _ in grp),
                         "l": any(now - (g.get("seen") or 0) < 20 for _, g in grp), "dv": len(grp)} for grp in groups[:16]]
        st["admins"] = [hid(g["dev"]) for k, g in gs if g.get("dev") and self.is_admin(k)]
        st["ultras"] = [hid(g["dev"]) for k, g in gs if g.get("dev") and self.is_ultra(k)]
        st["kicked"] = [hid(k) for k in self.kicked if not k.startswith("n:")]
        self.check_output()
        g_ = self.guests.get(self.out_dev) or {}
        st["out"] = hid(g_["dev"]) if self.out_dev and g_.get("dev") else ""
        st["devs"] = [{"h": "", "n": host_name(), "on": True}] + [
            {"h": hid(g["dev"]), "n": (g.get("name") or "gerät")[:30], "on": now - (g.get("seen") or 0) < 30}
            for k, g in self.own_devices()]
        return st

    def own_devices(self):
        """Gekoppelte (eigene) Geräte, die gerade als Gast in dieser Marmelade sind: Liste (key, gast)."""
        own = self.paired_ids()
        return sorted(((k, g) for k, g in self.guests.items() if g.get("dev") and k in own),
                      key=lambda kv: (kv[1].get("name") or "").lower())

    def set_output(self, key):
        """Ausgabe auf diesen Rechner ("") oder ein gekoppeltes Gast-Gerät legen; dieser Rechner bleibt dann stumm."""
        if key and not any(k == key for k, _ in self.own_devices()):
            return
        self.out_dev = key
        _on_main(lambda: self.p.set_silent(bool(key)))
        self._event("ausgabe: " + ((self.guests.get(key) or {}).get("name") or "gerät") if key else "ausgabe: dieser rechner")
        self._kick = True

    def check_output(self):
        """Verschwindet das Ausgabegerät (weg/offline), spielt wieder dieser Rechner – sonst bliebe die Marmelade stumm."""
        d = self.out_dev
        if not d:
            return
        g = self.guests.get(d)
        if g is None or time.time() - (g.get("seen") or 0) > 60:
            self.out_dev = ""
            _on_main(lambda: self.p.set_silent(False))
            self._event("ausgabegerät weg – es spielt wieder dieser rechner")
            self._kick = True

    def ctl(self, op, vid, name, t=None, ultra=False, to=None):
        """Steuerbefehl eines Gasts mit Rechten (GTK-Thread). „play“ (Titel t sofort spielen) und „jump“ (Titel mit der
        Kennung vid in der Warteschlange anspringen) nur für Ultra-Gäste."""
        def run():
            p = self.p
            if op in ("play", "jump", "volume", "move", "radio", "shuffle", "out") and not ultra:
                return False
            if op == "out":          # Ausgabe wählen: vid = Kurzform des Geräts, leer = dieser Rechner
                k = ""
                if vid:
                    k = next((k_ for k_, g in self.own_devices() if hid(g["dev"]) == vid), None)
                    if k is None:
                        return False
                self.set_output(k)
                return True
            if op == "volume":
                try:
                    p.set_volume(int(vid))
                except (TypeError, ValueError):
                    return False
            elif op == "move":
                try:
                    dst = p.index + int(to)
                except (TypeError, ValueError):
                    return False
                src = next((k for k in range(p.index + 1, len(p.queue)) if p.queue[k].get("videoId") == vid), None)
                if src is None or not p.index < dst < len(p.queue):
                    return False
                p.move(src, dst)
            elif op == "play":
                try:
                    tr = from_proto(t)
                except (KeyError, TypeError):
                    return False
                tr["_src"] = ("jam", name)
                p.play_now(tr)
            elif op == "jump":
                i = next((k for k in range(p.index + 1, len(p.queue)) if p.queue[k].get("videoId") == vid), None)
                if i is None:
                    return False
                p.jump(i)
            elif op == "next":
                p.next()
            elif op == "prev":
                if p.index > 0:
                    p._why = "zurück"
                    p.index -= 1
                    p.load()
                else:
                    p.seek(0)
            elif op == "toggle":
                p.toggle()
            elif op == "seek":
                try:
                    p.seek(int(vid) / 1000)
                except (TypeError, ValueError):
                    return False
            elif op == "radio":                 # Ultra: Radio zum Titel t (sonst zum laufenden) beim Gastgeber
                try:
                    tr = from_proto(t) if t else None
                except (KeyError, TypeError):
                    return False
                p.start_radio(tr)
            elif op == "shuffle":               # Ultra: Warteschlange des Gastgebers mischen
                p.shuffle_queue()
            elif op == "remove":
                i = next((k for k in range(p.index + 1, len(p.queue)) if p.queue[k].get("videoId") == vid), None)
                if i is None:
                    return False
                p.remove(i)
            else:
                return False
            return True
        if _on_main(run) and op != "seek":
            self._event(f"{name}: " + {"next": "übersprungen", "prev": "zurück", "toggle": "pause/weiter",
                                         "remove": "titel entfernt", "play": "titel sofort gespielt",
                                         "jump": "titel angesprungen", "volume": "lautstärke geändert",
                                         "move": "reihenfolge geändert", "radio": "radio gestartet",
                                         "shuffle": "warteschlange gemischt"}.get(op, op))
            self._kick = True

    def state(self):
        def read():
            p = self.p
            cur = p.current
            q = [to_proto(t) for t in p.queue[p.index + 1:p.index + 31]] if p.index >= 0 else []
            playing = bool(p.started and not p.paused)
            pos = int((p.pos or 0) * 1000)
            o = {"now": to_proto(cur) if cur else None, "playing": playing, "queue": q, "pos": pos,
                 "du": int((p.dur or (cur or {}).get("duration") or 0) * 1000), "vol": int(p.volume)}
            # Gäste rechnen die Stelle selbst weiter: Startzeitpunkt beim Spielen, feste Stelle bei Pause
            if playing:
                o["st"] = int(time.time() * 1000) - pos
            else:
                o["pp"] = pos
            return o
        st = _on_main(read)
        st["host"] = host_name()
        return self.roles(st)

    def search(self, q):
        res = self.p.music.search(q, "songs") if q else []
        return [to_proto(t) for t in (engine.track(r) for r in res) if t][:20]

    def add(self, o, nxt, name, key=None):
        t = from_proto(o)
        t["_src"] = ("jam", name)
        _on_main(lambda: self.p.jam_insert(t, nxt))
        key = key or f"n:{name}"
        self._seen(name, key)
        self.guests[key]["added"] = self.guests[key].get("added", 0) + 1
        self._event(f"{name} hat „{t['title']}“ hinzugefügt")

    def page(self):
        bg, fg, pr = self.colors
        title = jam_title().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return PAGE.replace("{{BG}}", bg).replace("{{FG}}", fg).replace("{{PR}}", pr).replace("{{TITLE}}", title)

    def _handler(self):
        jam = self
        from http.server import BaseHTTPRequestHandler

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 5

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json; charset=utf-8"):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body, ensure_ascii=False).encode()
                elif isinstance(body, str):
                    body = body.encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                self.close_connection = True

            def _route(self, method):
                u = urllib.parse.urlsplit(self.path)
                q = dict(urllib.parse.parse_qsl(u.query))
                if u.path in ("/", "/index.html"):
                    return self._send(200, jam.page(), "text/html; charset=utf-8")
                if u.path == "/api/knock":
                    return self._send(200, jam.knock((q.get("n") or "gast").strip()[:24] or "gast", q.get("d")))
                if norm_code(q.get("c")) != jam.code:
                    return self._send(401, {"error": "code falsch"})
                name = (q.get("n") or "gast").strip()[:24] or "gast"
                key = _gkey(name, q.get("d"))
                if key in jam.kicked:
                    return self._send(403, {"error": "kicked"})
                jam._seen(name, key, q.get("p") or "")
                try:
                    if u.path == "/api/state":
                        adm = jam.is_admin(key)
                        return self._send(200, {**jam.state(), "you": {"admin": adm, "ultra": jam.is_ultra(key)},
                                                **({"knocks": jam.knock_list()} if adm else {})})
                    if u.path == "/api/knock_answer" and method == "POST":
                        if not jam.is_admin(key):
                            return self._send(403, {"error": "keine rechte"})
                        jam.answer_knock(q.get("k") or "", q.get("ok") == "1")
                        return self._send(200, {"ok": True})
                    if u.path == "/api/ctl" and method == "POST":
                        if not jam.is_admin(key):
                            return self._send(403, {"error": "keine rechte"})
                        n = int(self.headers.get("Content-Length") or 0)
                        o = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                        jam.ctl(o.get("op"), o.get("id"), name, o.get("t"), jam.is_ultra(key), o.get("to"))
                        return self._send(200, {"ok": True})
                    if u.path == "/api/search":
                        return self._send(200, {"results": jam.search(q.get("q", ""))})
                    if u.path == "/api/add" and method == "POST":
                        n = int(self.headers.get("Content-Length") or 0)
                        o = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                        jam.add(o["t"], bool(o.get("next")), name, key)
                        return self._send(200, {"ok": True})
                except Exception as e:  # noqa: BLE001
                    engine.log(f"jam: {e!r}")
                    return self._send(500, {"error": str(e)[:200]})
                self._send(404, {"error": "?"})

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

        return H

    # ================= Gast =================
    def discover(self, wait=2.5):
        """Jams im WLAN (blockierend). → [(name, host, port)]"""
        try:
            from zeroconf import IPVersion, ServiceBrowser, Zeroconf
        except ImportError:
            return []
        found = {}
        zc = Zeroconf(ip_version=IPVersion.V4Only)

        class L:
            def add_service(self, z, typ, name):
                info = z.get_service_info(typ, name, timeout=1500)
                if info and info.addresses:
                    # alle Adressen merken, eigenes Netz zuerst (die erste ist oft VPN/Docker → nicht erreichbar)
                    ips = [socket.inet_ntoa(a) for a in info.addresses if len(a) == 4]
                    mine = {i.rsplit(".", 1)[0] for i in local_ips()}
                    ips.sort(key=lambda i: 0 if i.rsplit(".", 1)[0] in mine else 1)
                    if ips:
                        found[name] = (name.split("._")[0], ips[0], info.port, ips)

            def update_service(self, *a):
                pass

            def remove_service(self, *a):
                pass
        try:
            ServiceBrowser(zc, TYPE, L())
            time.sleep(wait)
        finally:
            zc.close()
        own = set(local_ips()) if self.hosting else set()
        return [f for f in found.values() if f[1] not in own]

    def _url(self, j, path, **extra):
        q = {"c": j["code"], "n": j["name"], "d": device_id(), **extra}
        if person_id():
            q["p"] = person_id()
        return f"http://{j['host']}:{j['port']}{path}?" + urllib.parse.urlencode(q)

    def _get(self, url, timeout=6):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                msg = json.load(e).get("error")
            except Exception:  # noqa: BLE001
                msg = None
            raise RuntimeError(msg or f"http {e.code}") from None

    def join(self, host, port, code, name, more=()):
        """Blockierend. Prüft Code + Erreichbarkeit; mehrere Adressen: die erste, die antwortet."""
        err = None
        for h in dict.fromkeys(x.strip() for x in [host, *more] if x and x.strip()):
            j = {"host": h, "port": int(port or PORT), "code": norm_code(code), "name": (name or host_name()).strip()}
            try:
                st = self._get(self._url(j, "/api/state"), timeout=3)
                break
            except RuntimeError:
                raise                   # Code falsch / entfernt – andere Adressen ändern daran nichts
            except OSError as e:
                err = e
        else:
            raise RuntimeError("gastgeber im wlan nicht erreichbar (firewall oder wlan trennt geräte)" if err else "keine adresse")
        j["host_name"] = st.get("host", "jam")
        self.joined = j
        self.remote = {**st, "_at": time.time() * 1000}
        self._start_poll()
        self._notify()
        return j["host_name"]

    def leave(self):
        if self.joined and self.joined.get("net"):
            self._net_stop()
        self.joined = None
        self._poll_gen += 1
        self.remote = None
        GLib.idle_add(lambda: self.p.mirror(None) and False)
        self._notify()

    def _kicked_out(self):
        self.leave()
        if self.say:
            GLib.idle_add(lambda: self.say("󰀂 du wurdest aus der marmelade entfernt") and False)

    def remote_state(self):
        j = self.joined
        if not j:
            return None
        if j.get("net"):
            st = self._net_state if time.time() - self._net_state_at < 90 else None
        else:
            try:
                st = self._get(self._url(j, "/api/state"))
            except RuntimeError as e:
                if str(e) == "kicked":
                    self._kicked_out()
                    return None
                raise
        if st and hid(device_id()) in (st.get("kicked") or []):
            self._kicked_out()
            return None
        return st

    @staticmethod
    def out_here(st):
        """Hat der Gastgeber dieses Gerät als Ausgabe gewählt? Ältere Gastgeber kennen „out“ nicht → nur Anzeige, wie bisher."""
        return bool(st) and st.get("out") is not None and st.get("out") != "" and st.get("out") == hid(device_id())

    @staticmethod
    def am_admin(st):
        if not st:
            return False
        if isinstance(st.get("you"), dict):
            return bool(st["you"].get("admin"))
        return hid(device_id()) in (st.get("admins") or [])

    @staticmethod
    def am_ultra(st):
        if not st:
            return False
        if isinstance(st.get("you"), dict):
            return bool(st["you"].get("ultra"))
        return hid(device_id()) in (st.get("ultras") or [])

    def ctl_remote(self, op, vid=None, t=None, to=None):
        """Blockierend. Gast mit Rechten steuert die Wiedergabe des Gastgebers (t: Titel für „play“, nur Ultra)."""
        j = self.joined
        if not j:
            raise RuntimeError("keine marmelade")
        if j.get("net"):
            _publish(j["code"], {"k": "ctl", "op": op, "id": vid, "t": t, "to": to, "name": j["name"], "dev": device_id()})
            return
        req = urllib.request.Request(self._url(j, "/api/ctl"), data=json.dumps({"op": op, "id": vid, "t": t, "to": to}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.load(e).get("error")
            except Exception:  # noqa: BLE001
                msg = None
            raise RuntimeError(msg or f"http {e.code}") from None

    def add_remote(self, t, nxt):
        j = self.joined
        if not j:
            raise RuntimeError("keine marmelade")
        if j.get("net"):
            o = to_proto(t)
            o.pop("src", None)
            o.pop("sn", None)
            _publish(j["code"], {"k": "add", "name": j["name"], "dev": device_id(), "next": nxt, "t": o})
            return
        o = to_proto(t)
        o.pop("src", None)
        o.pop("sn", None)
        req = urllib.request.Request(self._url(j, "/api/add"), data=json.dumps({"t": o, "next": nxt}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"http {e.code}") from None


# ================= Internet-Weg (Relay) =================
def _listen(jam, code, on_msg):
    """Nachrichten des Themas lesen (Dauerverbindung, verbindet neu), bis _net_stop()."""
    jam._net_gen += 1
    gen = jam._net_gen

    def run():
        since = str(int(time.time()))
        while gen == jam._net_gen:
            try:
                jam.net_status = "verbindet …"
                jam._notify()
                with relay_open(f"{RELAY}/{_topic(code)}/json?since={since}", timeout=90) as r:
                    jam.net_status = "verbunden"
                    jam._notify()
                    for line in r:
                        if gen != jam._net_gen:
                            return
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        if e.get("event") != "message":
                            continue
                        since = e.get("id", since)
                        m = _open(code, e.get("message", ""))
                        if m:
                            on_msg(m)
            except Exception as e:  # noqa: BLE001
                if gen != jam._net_gen:
                    return
                jam.net_status = f"internet: {str(e)[:60]} – neuer versuch …"
                jam._notify()
                time.sleep(3)
    threading.Thread(target=run, daemon=True, name="jam-netz").start()
    return gen


def _net_stop(self):
    self._net_gen += 1
    self._net_state = None
    self.net_status = ""


def _net_host(self):
    code = self.code
    self._net_search_at = {}

    def on_msg(m):
        name = (m.get("name") or "gast")[:24] or "gast"
        key = _gkey(name, m.get("dev"))
        if m.get("k") in ("hello", "add", "ctl", "search") and key in self.kicked:
            return
        if m.get("k") == "search":                 # Browser-Gast übers Internet (Gastseite /jam auf dem Server) sucht über uns
            now = time.time()
            rid, q = str(m.get("rid") or "")[:16], str(m.get("q") or "")[:80].strip()
            if rid and q and now - self._net_search_at.get(key, 0) >= 0.8:
                self._net_search_at[key] = now

                def answer():
                    try:
                        r = [{"id": o["id"], "t": (o.get("t") or "")[:70], "a": (o.get("a") or "")[:50], "d": o.get("d") or 0}
                             for o in self.search(q)[:8]]
                        _publish(code, {"k": "res", "rid": rid, "r": r})
                    except Exception as e:  # noqa: BLE001
                        engine.log(f"jam netz suche: {e!r}")
                threading.Thread(target=answer, daemon=True, name="jam-netz-suche").start()
            return
        if m.get("k") == "hello":
            self._seen(name, key, str(m.get("p") or ""))
            self._kick = True
        elif m.get("k") == "add" and isinstance(m.get("t"), dict):
            try:
                self.add(m["t"], bool(m.get("next")), name, key)
            except Exception as e:  # noqa: BLE001
                engine.log(f"jam netz: {e!r}")
            self._kick = True
        elif m.get("k") == "ctl" and self.is_admin(key):
            try:
                self.ctl(m.get("op"), m.get("id"), name, m.get("t"), self.is_ultra(key), m.get("to"))
            except Exception as e:  # noqa: BLE001
                engine.log(f"jam netz ctl: {e!r}")
    gen = _listen(self, code, on_msg)

    def publisher():
        last, last_at, last_st = None, 0, 0
        while gen == self._net_gen and self._hosting:
            try:
                st = self.state()
                o = self.roles({"k": "state", "host": host_name(), "now": slim(st.get("now")), "playing": st.get("playing"),
                                "queue": [slim(t) for t in (st.get("queue") or [])[:12]], "du": st.get("du", 0), "vol": st.get("vol")})
                sig = json.dumps(o, sort_keys=True)       # st/pp laufen ständig mit → nicht im Vergleich
                timing = {k: st[k] for k in ("st", "pp") if k in st}
                jumped = "st" in timing and abs(timing["st"] - last_st) > 2500        # gespult
                if sig != last or time.time() - last_at > 30 or self._kick or jumped:
                    self._kick = False
                    _publish(code, {**o, **timing, "ts": int(time.time())})
                    last, last_at, last_st = sig, time.time(), timing.get("st", 0)
            except Exception as e:  # noqa: BLE001
                engine.log(f"jam netz stand: {e!r}")
            time.sleep(1.5)
    threading.Thread(target=publisher, daemon=True, name="jam-netz-stand").start()


def _join_net(self, code, name):
    code = norm_code(code)
    if len(code) != 6:
        raise RuntimeError("der code hat 6 zeichen")
    self._net_stop()
    last = None
    with relay_open(f"{RELAY}/{_topic(code)}/json?poll=1&since=2m", timeout=10) as r:
        for line in r.read().decode().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            m = _open(code, e.get("message", ""))
            if m and m.get("k") == "state":
                last = m
    if last is None:
        raise RuntimeError("keine marmelade mit diesem code (oder der gastgeber ist offline)")
    nm = (name or host_name()).strip()
    self._net_state, self._net_state_at = last, time.time()
    self.joined = {"host": "", "port": 0, "code": code, "name": nm, "host_name": last.get("host", "jam"), "net": True}
    self.remote = {**last, "_at": time.time() * 1000}
    self._start_poll()

    def on_msg(m):
        if m.get("k") == "state":
            self._net_state, self._net_state_at = m, time.time()
    _listen(self, code, on_msg)
    try:
        _publish(code, {"k": "hello", "name": nm, "dev": device_id(), "p": person_id()})
    except Exception:  # noqa: BLE001
        pass
    self._notify()
    return self.joined["host_name"]


Jam._net_stop = _net_stop
Jam._net_host = _net_host
Jam.join_net = _join_net


def qr_matrix(data):
    """QR-Code als Matrix (Listen aus bool) oder None ohne qrcode-Paket."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=4)          # 4 Module Rand sind Pflicht – mit weniger erkennen Kameras den Code nicht
    q.add_data(data)
    q.make(fit=True)
    return q.get_matrix()


def qr_palette(c1, c2):
    """(dunkel, hell) aus zwei Farben (Gdk.RGBA, .red/.green/.blue) für den QR-Code: Farben des Designs, aber immer dunkle
    Module auf heller Fläche – nur so lesen alle Kameras ihn (hell auf dunkel nicht), und nie reines Weiß. None = Standard."""
    if c1 is None or c2 is None:
        return None, None
    lum = lambda c: 0.2126 * c.red + 0.7152 * c.green + 0.0722 * c.blue
    return (c1, c2) if lum(c1) < lum(c2) else (c2, c1)


def qr_text(data):
    """QR-Code als Text aus Halbblöcken (▀▄█) – passt in die monospace-Oberfläche. None ohne qrcode-Paket."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=1)
    q.add_data(data)
    q.make(fit=True)
    m = q.get_matrix()
    lines = []
    for y in range(0, len(m), 2):
        top, bot = m[y], m[y + 1] if y + 1 < len(m) else [False] * len(m[y])
        lines.append("".join("█" if a and b else "▀" if a else "▄" if b else " " for a, b in zip(top, bot)))
    return "\n".join(lines)


PAGE = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>marmelade · musicalist</title>
<style>
:root{--bg:{{BG}};--fg:{{FG}};--pr:{{PR}}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 ui-monospace,"JetBrains Mono",Menlo,monospace;padding:14px;max-width:640px;margin:auto}
.panel{position:relative;border:1px solid color-mix(in srgb,var(--pr) 45%,transparent);border-radius:6px;padding:16px 12px 10px;margin:14px 0}
.panel>b.t{position:absolute;top:-10px;left:10px;background:var(--bg);color:var(--pr);padding:0 4px;font-size:12px}
.row{display:flex;gap:10px;align-items:center;padding:6px 0}.row img{width:44px;height:44px;object-fit:cover;border-radius:3px;flex:none}
.row .tx{flex:1;min-width:0}.row .tx div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.dim{opacity:.7;font-size:12px}
button{font:inherit;color:var(--fg);background:none;border:1px solid color-mix(in srgb,var(--pr) 70%,transparent);border-radius:4px;padding:8px 10px;cursor:pointer;min-height:40px}
button.p{background:var(--pr);color:var(--bg)}input{font:inherit;color:var(--fg);background:none;border:1px solid var(--pr);border-radius:4px;padding:10px;width:100%}
h1{font-size:16px;margin:0;color:var(--pr)}#msg{min-height:20px;color:var(--pr);font-size:12px}
.who{font-size:11px;font-weight:bold;padding:1px 5px;border-radius:3px;white-space:nowrap}
</style></head><body>
<h1 id="ttl">♫ {{TITLE}}</h1><div id="msg"></div>
<div id="login" class="panel"><b class="t">beitreten</b>
<input id="name" placeholder="dein name"><div style="height:8px"></div><input id="code" placeholder="code (6 zeichen)" autocapitalize="characters">
<div style="height:8px"></div><button class="p" onclick="go()">beitreten</button></div>
<div id="app" hidden>
<div class="panel"><b class="t">läuft</b><div id="now"></div>
<div id="ctl" hidden style="display:flex;gap:8px;margin-top:6px"><button onclick="ctl('prev')">⏮</button><button class="p" onclick="ctl('toggle')">⏯</button><button onclick="ctl('next')">⏭ überspringen</button></div>
<div id="vl" hidden style="margin-top:8px">🔊 <input id="vol" type="range" min="0" max="100" style="width:70%;vertical-align:middle" onchange="vset(this.value)"></div></div>
<div class="panel"><b class="t">suchen &amp; hinzufügen</b><input id="q" placeholder="titel, künstler …" oninput="typed()"><div id="res"></div></div>
<div class="panel"><b class="t">als nächstes</b><div id="queue"></div></div>
</div>
<script>
const P=new URLSearchParams(location.search);let C=P.get('c')||localStorage.jamCode||'',N=localStorage.jamName||'',A=false,T=null;
let D=localStorage.jamDev;if(!D||D.length<8){D=(crypto.randomUUID?crypto.randomUUID():String(Math.random())+Date.now()).replace(/[^a-f0-9]/gi,'').slice(0,20);localStorage.jamDev=D}
document.getElementById('code').value=C;document.getElementById('name').value=N;
const HUES=[4,32,52,135,175,205,262,316],DARK=(()=>{const c=getComputedStyle(document.body).backgroundColor.match(/\d+/g)||[255,255,255];return (c[0]*.3+c[1]*.59+c[2]*.11)<128})();
function pc(n){let h=0;for(const ch of (n||'').toLowerCase())h=(h*31+ch.codePointAt(0))>>>0;return 'hsl('+HUES[h%8]+','+(DARK?70:62)+'%,'+(DARK?70:40)+'%)'}
function who(n,ex){const c=pc(n);return '<span class="who" style="color:'+c+';background:color-mix(in srgb,'+c+' 16%,transparent)">'+esc(n)+(ex||'')+'</span>'}
const esc=s=>(s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const api=(p,x)=>p+(p.includes('?')?'&':'?')+'c='+encodeURIComponent(C)+'&n='+encodeURIComponent(N)+'&d='+D+(x||'');
function msg(m){document.getElementById('msg').textContent=m;setTimeout(()=>{if(document.getElementById('msg').textContent==m)document.getElementById('msg').textContent=''},4000)}
function row(t,btn){return '<div class="row"><img src="'+esc(t.th)+'" alt=""><div class="tx"><div>'+esc(t.t)+'</div><div class="dim">'+esc(t.a)+'</div></div>'+(btn||'')+'</div>'}
async function go(){N=document.getElementById('name').value.trim()||'gast';C=document.getElementById('code').value.trim().toUpperCase();
 const r=await fetch(api('/api/state'));if(r.status==403){out();return}if(!r.ok){msg('code falsch');return}
 localStorage.jamName=N;localStorage.jamCode=C;document.getElementById('login').hidden=true;document.getElementById('app').hidden=false;show(await r.json());T=setInterval(load,3000)}
function out(){clearInterval(T);document.getElementById('app').hidden=true;document.getElementById('login').hidden=true;msg('du wurdest aus der marmelade entfernt');document.getElementById('msg').textContent='du wurdest aus der marmelade entfernt'}
async function load(){const r=await fetch(api('/api/state'));if(r.status==403){out();return}if(r.ok)show(await r.json())}
let Q=[],U=false;function show(s){A=!!(s.you&&s.you.admin);U=!!(s.you&&s.you.ultra);Q=s.queue||[];if(s.title)document.getElementById('ttl').textContent='♫ '+s.title;
 document.getElementById('vl').hidden=!U;if(U&&s.vol!=null&&document.activeElement!==document.getElementById('vol'))document.getElementById('vol').value=s.vol;document.getElementById('ctl').hidden=!A;document.getElementById('ctl').style.display=A?'flex':'none';
 const ppl=(s.people||[]).map(p=>who(p.n,p.u?' ★★':p.a?' ★':'')).join(' ')||esc((s.guests||[]).join(', '));
 document.getElementById('now').innerHTML=s.now?row(s.now)+'<div class="dim">'+(s.playing?'spielt':'pausiert')+' · gäste: '+ppl+(U?' · du bist ultra: alle rechte des gastgebers':A?' · du hast gastgeber-rechte':'')+'</div>':'nichts läuft';
 document.getElementById('queue').innerHTML=Q.map((t,i)=>row(t,(U?'<button onclick="ctl(\'jump\','+i+')">▶</button><button onclick="mv('+i+',-1)">↑</button><button onclick="mv('+i+',1)">↓</button>':'')+(t.src=='jam'&&t.sn?who(t.sn):(t.src=='radio'||t.src=='autoplay'?'<span class="dim">radio</span>':''))+(A?'<button onclick="ctl(\'remove\','+i+')">✕</button>':''))).join('')||'<div class="dim">leer</div>'}
async function ctl(op,i){const id=i==null?null:Q[i].id;const r=await fetch(api('/api/ctl'),{method:'POST',body:JSON.stringify({op,id})});if(!r.ok)msg('geht nicht (keine rechte?)');setTimeout(load,400)}
let tm;function typed(){clearTimeout(tm);tm=setTimeout(search,400)}
let R=[];async function search(){const q=document.getElementById('q').value.trim();if(!q){document.getElementById('res').innerHTML='';return}
 const r=await fetch(api('/api/search','&q='+encodeURIComponent(q)));R=(await r.json()).results||[];
 document.getElementById('res').innerHTML=R.map((t,i)=>row(t,(U?'<button class="p" onclick="play('+i+')">▶ jetzt</button>':'')+'<button onclick="add('+i+',true)">nächstes</button><button class="p" onclick="add('+i+',false)">+</button>')).join('')}
async function vset(v){const r=await fetch(api('/api/ctl'),{method:'POST',body:JSON.stringify({op:'volume',id:String(v)})});if(!r.ok)msg('geht nicht (nur ultra)')}
async function mv(i,d){const to=i+1+d;if(to<1||to>Q.length)return;const r=await fetch(api('/api/ctl'),{method:'POST',body:JSON.stringify({op:'move',id:Q[i].id,to})});if(!r.ok)msg('geht nicht (nur ultra)');setTimeout(load,400)}
async function play(i){const r=await fetch(api('/api/ctl'),{method:'POST',body:JSON.stringify({op:'play',t:R[i]})});msg(r.ok?'„'+R[i].t+'“ läuft jetzt':'ging nicht');setTimeout(load,400)}
async function add(i,next){const r=await fetch(api('/api/add'),{method:'POST',body:JSON.stringify({t:R[i],next})});msg(r.ok?'„'+R[i].t+'“ hinzugefügt':'ging nicht');load()}
if(C&&N)go();
</script></body></html>"""
