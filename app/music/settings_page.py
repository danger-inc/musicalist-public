# musicalist – Einstellungen (Teil von MusicWindow, siehe ui.py): acht Gruppen links, Zeilen rechts, Suche über alle.
import json
import os
import re
import time

from gi.repository import Gio, GLib, Gtk

import engine
import istheme
import tui
import usage
from parts import Bar, Sec, Switch, btn, chips, cls, dialog, grid, margins, srow
from rows import label
from tui import hbox, vbox
from widgets import DESK_POS, PIXEL_LISTENERS, pixel_on, preview_supported, set_pixel

GROUPS = [("account", "󰀄", "konto & geräte"), ("look", "󰏘", "aussehen"), ("sound", "󰓃", "wiedergabe & klang"), ("offline", "󰇚", "musik & offline"),
          ("data", "󰋚", "verlauf & daten"), ("friends", "󰡉", "freigaben"), ("window", "󰍹", "fenster & desktop"), ("about", "󰋽", "über & updates")]
CSS = """
window.mus button.thc { border: 1px solid alpha(@foreground, 0.2); border-radius: 8px; padding: 10px; min-height: 56px; min-width: 100px; box-shadow: none; }
window.mus button.thc.on { border: 2px solid @primary; padding: 9px; }
window.mus button.thc:hover, window.mus button.thc:focus-visible { border-color: @primary; }
window.mus button.thc .bar { min-height: 7px; border-radius: 4px; margin-right: 50px; }
window.mus button.thc.auto { background: @background; }
window.mus button.thc.auto label { color: @primary; }
window.mus button.thc.auto .bar { background: @primary; }
""" + "".join(f"""window.mus button.thc.{k} {{ background: {v[2]}; }}
window.mus button.thc.{k} label {{ color: {v[4]}; }}
window.mus button.thc.{k} .bar {{ background: {v[4]}; }}
""" for k, v in istheme.THEMES.items())


class SettingsMixin:

    # ---------- Gerüst ----------
    def build_settings(self):
        self.on_hover_changed = None       # setzt musicd: schaltet die Vorschau live ein/aus
        self.on_desk_changed = None        # setzt musicd: Anzeige auf dem Hintergrund an/aus/verschieben
        self.set_cur, self.set_pages, self.set_nav = "account", {}, {}
        self.set_find = tui.Entry("einstellung suchen", activate=None)
        self.set_find.connect("changed", lambda *_: self.fill_set())
        self.set_side = vbox(margins(self.set_find, 0, 0, 8), spacing=2)
        for gid, glyph, name in GROUPS:
            b = cls(Gtk.Button(focus_on_click=False, child=hbox(label(glyph, xalign=0.5), label(name, hexpand=True, ellipsize=True), spacing=10)), "n")
            b.connect("clicked", lambda _b, g=gid: self.set_group(g))
            self.set_nav[gid] = b
            self.set_side.append(b)
        self.set_side.set_size_request(236, -1)
        self.set_side.set_valign(Gtk.Align.START)
        self.set_name_lbl = label("", "h1", ellipsize=True, hexpand=True)
        self.set_list = btn("☰", lambda: self.set_group(None), "q", tip="alle gruppen")
        head = hbox(self.set_list, self.set_name_lbl, btn("✕", self.close_settings, "q", tip="schließen (esc)"), spacing=8)
        head.set_size_request(-1, 44)
        body = vbox(spacing=24, hexpand=True)
        self.set_main = vbox(head, body, spacing=24, hexpand=True)
        for gid, _g, name in GROUPS:
            page = vbox(label(name, "h1", visible=False), spacing=24)
            for sec in getattr(self, f"set_{gid}")():
                if sec is not None:
                    page.append(sec)
            self.set_pages[gid] = page
            body.append(page)
        box = margins(hbox(self.set_side, self.set_main, spacing=40), 14, 40, 22, 26)
        self.set_box = box
        self.add_page("settings", box)
        self.fill_set()

    def open_settings(self, group=None):
        self.show_tab("settings")
        self.set_group(group)

    def set_group(self, g):
        """Gruppe öffnen; None = im schmalen Fenster die Liste der Gruppen."""
        self.set_cur = g
        if self.set_find.get_text():
            self.set_find.set_text("")
        self.fill_set()
        self._page_scroller("settings").get_vadjustment().set_value(0)

    def _stack_rows(self, w, on):
        if w.has_css_class("srow"):
            w.set_orientation(Gtk.Orientation.VERTICAL if on else Gtk.Orientation.HORIZONTAL)
            w.get_last_child().set_halign(Gtk.Align.START if on else Gtk.Align.END)
            return
        for c in self._children(w):
            self._stack_rows(c, on)

    def fit_settings(self):
        self.fill_set()

    def fill_set(self):
        """Gewählte Gruppe zeigen – oder, beim Suchen, alle passenden Zeilen aus allen Gruppen."""
        q = self.set_find.get_text().strip().lower()
        wide = self.page_w() >= 720
        cur = self.set_cur or ("account" if wide else None)
        for m, v in (("start", 26 if wide else 18), ("end", 40 if wide else 18)):
            getattr(self.set_box, f"set_margin_{m}")(v)
        self.set_box.set_orientation(Gtk.Orientation.HORIZONTAL if wide or not q else Gtk.Orientation.VERTICAL)
        self.set_side.set_visible(wide or cur is None or bool(q))
        self.set_side.set_hexpand(not wide)
        self.set_main.set_visible(wide or cur is not None or bool(q))
        self.set_list.set_visible(not wide)
        for page in self._children(self.set_box):                       # ganz schmal: Knöpfe unter den Text
            self._stack_rows(page, self.tile)
        for g, b in self.set_nav.items():
            cls(b, "on", on=g == cur and not q)
            b.set_visible(wide or not q)
        self.set_name_lbl.set_label("suche" if q else next((n for g, _s, n in GROUPS if g == cur), "einstellungen"))
        found = False
        for g, page in self.set_pages.items():
            hit = False
            for sec in list(self._children(page))[1:]:
                rows = list(self._rows_of(sec.body))
                on = False
                for r in rows:
                    ok = not q or all(w in r.find or w in sec.lbl.get_label() for w in q.split())
                    r.set_visible(ok and not getattr(r, "off", False))
                    on = on or ok
                sec.set_visible((on or not q) and not getattr(sec, "off", False))
                hit = hit or on
            page.set_visible(hit if q else g == cur)
            page.get_first_child().set_visible(bool(q))
            found = found or hit
        if q and not found:
            self.set_name_lbl.set_label("nichts gefunden")

    def _rows_of(self, box):
        for c in self._children(box):
            if hasattr(c, "find"):
                yield c
            elif isinstance(c, Gtk.Box):
                yield from self._rows_of(c)

    def confirm_btn(self, text, fn, tip=None):
        """Rote Knöpfe fragen beim ersten Klick nach."""
        b = btn(text, None, danger=True, tip=tip)
        st = {"id": 0}

        def reset():
            st["id"] = 0
            b.set_label(text)
            return False

        def go(*_):
            if st["id"]:
                GLib.source_remove(st["id"])
                reset()
                return fn()
            b.set_label("wirklich?")
            st["id"] = GLib.timeout_add_seconds(4, reset)
        b.connect("clicked", go)
        return b

    # ---------- konto & geräte ----------
    def set_account(self):
        self.set_acct = vbox(spacing=0)
        self._acct_box = vbox(spacing=0)
        ac = getattr(self.p, "account", None)
        self._acct_form = None
        if ac is not None:
            ac.listeners.append(lambda: GLib.idle_add(lambda: (self._acct_fill() if self._acct_box.get_mapped() and not self._acct_form else None, False)[1]))
            self._acct_box.connect("map", lambda *_: self._acct_fill())
        self.fill_settings_account()
        self._acct_fill()
        out = [Sec("youtube music", self.set_acct, spacing=2)]
        if ac is not None:
            out.append(Sec("musicalist-konto", self._acct_box, spacing=2))
        self.dev_sec = self.build_devices()
        out.append(self.dev_sec)
        return out

    def fill_settings_account(self):
        box = getattr(self, "set_acct", None)
        if box is None:
            return
        tui.clear(box)
        if self.account is not None:
            r = srow("● angemeldet", "likes, playlists und persönliche vorschläge", btn("󰑐 neu einlesen", self.login, tip="anmeldung erneut aus zen/firefox übernehmen"),
                     self.confirm_btn("abmelden", self.do_logout))
        elif self.login_expired:
            r = srow("⚠ anmeldung abgelaufen", "likes, bibliothek und radio gehen erst wieder, wenn sie neu eingelesen ist", btn("󰑐 neu einlesen", self.login, "on"))
        else:
            r = srow("○ nicht angemeldet", "musicalist übernimmt die anmeldung aus deinem browser (music.youtube.com)", btn("󰈹 mit zen / firefox anmelden", self.login, "on"))
        box.append(r)

    def _acct_fill(self):
        box, ac = getattr(self, "_acct_box", None), getattr(self.p, "account", None)
        if box is None or ac is None:
            return
        tui.clear(box)
        info = label("", "m", "sm", wrap=True, visible=False)

        def say(msg, err=False):
            info.set_label(msg)
            info.set_visible(bool(msg))
            cls(info, "warn", on=err)

        def run(fn, ok_msg=None):
            def done(res):
                bad = isinstance(res, Exception)
                if not bad:
                    self._acct_form = None
                    self._acct_fill()
                    self.fill_friends()
                self.say(str(res) if bad else res if isinstance(res, str) and res else ok_msg or "fertig", error=bad)
                if bad:
                    say(str(res), True)
            say("einen moment …")
            tui.background(fn, done=done)

        def form(name):
            self._acct_form = None if self._acct_form == name else name
            self._acct_fill()

        def ask(text, *fields_and_go):
            *fields, go = fields_and_go
            for f in fields:
                f.set_hexpand(True)
            box.append(margins(vbox(label(text, "m", "sm", wrap=True) if text else None, hbox(*fields, go, btn("abbrechen", lambda: form(None), "q"), spacing=8), spacing=8), 10, 0))
        if ac.on:
            box.append(srow(f"anmeldename: {ac.name}", "so finden dich freund·innen", btn("ändern", lambda: form("name"))))
            if self._acct_form == "name":
                nn, pw = tui.Entry("neuer anmeldename", text=ac.name), tui.Entry("passwort", password=True)
                ask("3–20 zeichen: a–z, 0–9, . _ -", nn, pw, btn("umbenennen", lambda: run(lambda: (ac.rename(nn.get_text(), pw.get_text()), f"anmeldename: {ac.name}")[1]), "on"))
            box.append(srow("passwort", "", btn("ändern", lambda: form("pw"))))
            if self._acct_form == "pw":
                old, new = tui.Entry("altes passwort", password=True), tui.Entry("neues (mind. 10 zeichen)", password=True)
                ask("", old, new, btn("ändern", lambda: run(lambda: (ac.change_password(old.get_text(), new.get_text()), "passwort geändert, die anderen geräte sind abgemeldet")[1]), "on"))
            box.append(srow("abgleich", "gleicht ab …" if ac.busy else f"zuletzt {ac.last_result}" if ac.last_result else "freund·innen, einstellungen, hörprotokoll und chats auf allen geräten",
                            btn("󰑐 jetzt", lambda: run(lambda: (ac.sync(force=True) or {}).get("error") or "abgleich fertig")),
                            btn("abmelden", lambda: run(lambda: (ac.logout(), "abgemeldet, das konto bleibt auf dem server")[1]))))
        else:
            nm, pw, inv = tui.Entry("name"), tui.Entry("passwort (mind. 10 zeichen)", password=True), tui.Entry("einladungscode")
            for e in (nm, pw, inv):
                e.set_hexpand(True)
            box.append(srow("kein konto", "ein konto verbindet handy und rechner und bringt deine freund·innen mit"))
            box.append(margins(vbox(hbox(nm, pw, inv, spacing=8, homogeneous=True),
                                    hbox(btn("konto erstellen", lambda: run(lambda: (ac.create(nm.get_text(), pw.get_text(), inv.get_text()), "konto angelegt")[1]), "on"),
                                         btn("ich habe schon eins", lambda: run(lambda: ac.login(nm.get_text(), pw.get_text()))), spacing=8), spacing=8), 10, 0))
        srv = str(ac.st.get("server") or "")
        box.append(srow("server", srv or "standard", btn("ändern", lambda: form("srv"))))
        if self._acct_form == "srv":
            e = tui.Entry("adresse (leer = standard)", text=srv)
            ask("", e, btn("speichern", lambda: (ac.set_server(e.get_text()), form(None)), "on"))
        if ac.on:
            box.append(srow("konto löschen", "entfernt alles vom server, hier bleibt alles", btn("löschen …", lambda: form("del"), danger=True)))
            if self._acct_form == "del":
                pw = tui.Entry("passwort zur bestätigung", password=True)
                ask("", pw, btn("endgültig löschen", lambda: run(lambda: (ac.delete_from_server(pw.get_text()), "konto gelöscht")[1]), danger=True))
        box.append(info)

    def devices_to(self, box):
        """Der Abschnitt „geräte“ steht in den Einstellungen (None) und unter „mein profil“: ein Stück, das umzieht."""
        s, box = self.dev_sec, box or self.set_pages["account"]
        if s.get_parent() is not box:
            s.get_parent().remove(s)
            box.append(s)
        self.update_acct_devs()

    def update_acct_devs(self):
        ac = getattr(self.p, "account", None)
        tui.clear(self.acct_list)
        for k, d in sorted((engine.setting("acct_devs") or {}).items() if ac is not None and ac.on else [], key=lambda x: x[1].get("name") or ""):
            def drop(k=k):
                tui.background(ac.remove_device, k, done=lambda r: (self.say(f"entfernen: {r}", error=True) if isinstance(r, Exception) else None, self.update_acct_devs()))
            self.acct_list.append(srow(f"{'󰍹' if d.get('kind') == 'pc' else '󰄜'} {d.get('name') or 'gerät'}", "gleiches konto",
                                       self.confirm_btn("entfernen", drop, tip="aus der liste nehmen. zum abmelden das passwort ändern: danach sind alle anderen geräte draußen")))

    def build_devices(self):
        import jam as jm
        name = tui.Entry(jm.host_name(), text=engine.setting("device_name") or "")
        name.set_size_request(180, -1)

        def save(*_):
            v = name.get_text().strip().lower()[:30]
            if v != (engine.setting("device_name") or ""):
                engine.set_setting("device_name", v)
        fc = Gtk.EventControllerFocus()
        fc.connect("leave", save)
        name.add_controller(fc)
        name.connect("activate", lambda *_: (save(), self.say(f"dieser rechner heißt {jm.host_name()}")))
        self.acct_list, self.handy_list, self.peer_list = vbox(spacing=0), vbox(spacing=0), vbox(spacing=0)
        self.update_acct_devs()
        self.handy_code = label("", "accent", wrap=True, visible=False)
        self.handy_code.set_selectable(True)
        self.handy_btn = btn("code zeigen", self.handy_pair, tip="für das andere gerät: code, 3 minuten gültig")
        self.peer_addr, self.peer_code = tui.Entry("adresse des anderen geräts"), tui.Entry("code (8 zeichen)")
        self.peer_btn = btn("verbinden", self.peer_pair, "on")
        for e in (self.peer_addr, self.peer_code):
            e.set_hexpand(True)
        form = margins(hbox(self.peer_addr, self.peer_code, self.peer_btn, spacing=8, visible=False), 10, 0)
        port = self._handy_port()
        self.handy_row = srow("weiteres gerät", "code für 3 minuten zeigen oder adresse und code eintragen", self.handy_btn, btn("eintragen", lambda: form.set_visible(not form.get_visible())))
        self.handy_row.set_tooltip_text(f"das hörprotokoll aller gekoppelten geräte wird im wlan zusammengeführt, verschlüsselt. braucht port {port}/tcp in der firewall.")
        for what, fn in (("handy", self.update_handy), ("peers", self.update_peers)):
            x = getattr(self.p, what, None)
            if x is not None:
                x.listeners.append(fn)
        self.update_handy()
        self.update_peers()
        return Sec("geräte", vbox(srow("dieser rechner heißt", "steht in der marmelade und in der geräteliste", name), self.acct_list, self.handy_list, self.peer_list, self.handy_row, self.handy_code, form, spacing=0), spacing=2)

    def peer_pair(self):
        pe = getattr(self.p, "peers", None)
        if pe is None:
            return
        addr, code = self.peer_addr.get_text(), self.peer_code.get_text()
        self.say("verbinde …")

        def done(res):
            if isinstance(res, Exception):
                self.say(str(res), error=True)
            else:
                self.peer_code.set_text("")
                self.say(f"mit {res} verbunden – hörprotokoll wird abgeglichen")
        tui.background(pe.pair, addr, code, done=done)

    def _dev_label(self, device):
        """Gekoppelte Geräte teilen den Nutzernamen: „anna (gerätename)“, damit klar ist, was Name und was Gerät ist."""
        fr_ = getattr(self.p, "friends", None)
        return f"{fr_.name} ({device})" if fr_ is not None and fr_.named else device

    def update_peers(self):
        pe = getattr(self.p, "peers", None)
        if pe is None or getattr(self, "peer_list", None) is None:
            return False
        tui.clear(self.peer_list)
        for pid, d in sorted(pe.peers.items(), key=lambda kv: kv[1].get("paired") or 0):
            last = d.get("last")
            when = time.strftime("%d.%m. %H:%M", time.localtime(last)) if last else "noch nie"
            self.peer_list.append(srow(f"󰍹 {self._dev_label(d.get('name') or 'gerät')}", f"⚠ {d['error']}" if d.get("error") else f"gekoppelt · {d.get('got', 0)} einträge abgeglichen · {when}",
                                       btn("󰑐", lambda i=pid: tui.background(pe.sync_peer, i), "q", tip="jetzt abgleichen"), self.confirm_btn("trennen", lambda i=pid: pe.remove(i))))
        return False

    @staticmethod
    def _handy_port():
        import handy_sync
        return handy_sync.PORT

    def handy_pair(self):
        h = getattr(self.p, "handy", None)
        if h is None:
            return
        ok, code, ips = h.start_pairing()
        if not ok:
            self.say(f"abgleich startet nicht: {h.error}")
            return
        self.handy_code.set_label(f"code  {code}   ·   adresse  {', '.join(ips) or '?'}   ·   3 min gültig (am handy: einstellungen → pc-abgleich)")
        self.handy_code.set_visible(True)
        until = time.time() + 180

        def tick():
            if h.pairing is None or time.time() > until:
                self.handy_code.set_visible(False)
                h.stop_pairing()
                return False
            return True
        GLib.timeout_add_seconds(2, tick)
        self.update_handy()

    def update_handy(self):
        h = getattr(self.p, "handy", None)
        if h is None or getattr(self, "handy_list", None) is None:
            return False
        tui.clear(self.handy_list)
        if h.pairing is None:
            self.handy_code.set_visible(False)
        if h.error:
            self.handy_list.append(srow("⚠ abgleich", h.error))
        for dev_id, d in sorted(h.devices.items(), key=lambda kv: kv[1].get("paired") or 0):
            last = d.get("last")
            when = "zuletzt " + time.strftime("%d.%m. %H:%M", time.localtime(last)) if last else "noch nie abgeglichen"
            self.handy_list.append(srow(f"󰄜 {self._dev_label(d.get('name') or 'handy')}", f"gekoppelt · {when} · {d.get('got', 0)} einträge", self.confirm_btn("trennen", lambda i=dev_id: h.remove(i))))
        return False

    # ---------- aussehen ----------
    def set_look(self):
        st = istheme.load()
        cards = grid(5, 9)
        cards.set_homogeneous(True)
        btns = {}

        def pick(k):
            istheme.switch(theme=k)
            for x, b in btns.items():
                cls(b, "on", on=x == k)
            mode.off = k != "auto"
            self.fill_set()
        for k, name in [("auto", "automatisch")] + [(k, v[0].lower()) for k, v in istheme.THEMES.items()]:
            b = btns[k] = cls(Gtk.Button(focus_on_click=False, child=vbox(label(name, "h"), Gtk.Box(vexpand=True), cls(Gtk.Box(), "bar"), spacing=0)), "thc", k)
            cls(b, "on", on=st["theme"] == k)
            b.connect("clicked", lambda _b, k=k: pick(k))
            cards.append(Gtk.FlowBoxChild(child=b, focusable=False))
        mode = srow("hell oder dunkel", "gilt für „automatisch“, für alle -ist-apps gemeinsam", chips([("dark", "dunkel"), ("light", "hell")], st["mode"], lambda m: istheme.switch(mode=m), wrap=False))
        mode.off = st["theme"] != "auto"
        cfg = istheme.swipe_cfg()
        sec_txt = lambda s: f"{s:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " s"
        slbl = label(sec_txt(cfg["sec"]), "m", xalign=1)
        slbl.set_width_chars(6)
        sbar = Bar(10, lambda v: (istheme.swipe_set(sec=0.5 + 0.25 * v), slbl.set_label(sec_txt(0.5 + 0.25 * v))), focus_line=True)
        sbar.set_value(round((cfg["sec"] - 0.5) / 0.25))
        sbar.set_size_request(170, -1)
        sbar.set_hexpand(False)
        scan = srow("scanbalken beim wechsel", "", sbar, slbl, Switch(cfg["on"], lambda on: istheme.swipe_set(on=on), "scanbalken"))
        glass_row = None
        if self.glass_btn.get_visible():
            sw = Switch(self.glass_btn.get_active(), lambda on: self.glass_btn.set_active(on), "fenster aus glas")
            self.glass_btn.connect("toggled", lambda b: sw.set_active(b.get_active()))
            glass_row = srow("󰃝 fenster aus glas", "braucht einen compositor mit unschärfe", sw)
        eco_sw = Switch(istheme.eco(), lambda on: istheme.eco_set(on), "energiesparmodus")
        eco_sw.connect("map", lambda *_: eco_sw.set_active(istheme.eco()))
        look = vbox(margins(cards, 8, 0), mode, scan, glass_row, srow("energiesparmodus", "weniger animationen, energieprofil „stromsparen“, für alle -ist-apps", eco_sw), spacing=0)
        pix = Switch(pixel_on(), set_pixel, "punktraster")
        PIXEL_LISTENERS.append(lambda: pix.set_active(pixel_on()))
        self.eco_chk = Switch(engine.setting("eco_spec"), lambda on: engine.set_setting("eco_spec", on), "spektrum im energiesparmodus")
        self.intern_chk = Switch(engine.setting("spec_src") == "intern", self.set_intern, "ohne cava")
        num = label(str(engine.setting("quick_page") or 9), "h", xalign=0.5)
        num.set_width_chars(3)

        def step(d):
            n = max(3, min(30, (engine.setting("quick_page") or 9) + d))
            engine.set_setting("quick_page", n)
            num.set_label(str(n))
            self.st_fill_grid(self.st_tracks)
        edit = lambda fn: btn("󰏫 bearbeiten", fn)
        return [Sec("design", look, spacing=2),
                Sec("titelbilder", srow("als punktraster zeigen", "aus = echtes foto", btn("raster einstellen", self.pixel_menu), pix), spacing=2),
                Sec("live-spektrum", vbox(srow("im energiesparmodus zeigen", "", self.eco_chk), srow("ohne cava berechnen", "mpv misst selbst, geht auch ohne pipewire", self.intern_chk), spacing=0), spacing=2),
                Sec("anordnen", vbox(srow("knöpfe im spieler unten", "welche, und in welcher reihenfolge", edit(self.edit_player)), srow("knöpfe im kino-modus", "", edit(lambda: self.tv.bar_edit())),
                                     srow("startseite", "regale ein- und ausblenden, verschieben", edit(self.arrange_start)),
                                     srow("schnellauswahl", "kästchen je seite", btn("−", lambda: step(-3), tip="weniger"), num, btn("+", lambda: step(3), tip="mehr")), spacing=0), spacing=2)]

    def set_intern(self, on):
        engine.set_setting("spec_src", "intern" if on else "auto")
        self.p.set_tap(engine.spec_intern_wanted())
        self.cava.want(None, False)
        self.sync_cava()

    # ---------- wiedergabe & klang ----------
    def set_sound(self):
        import audiofx
        self.auto_sw = Switch(self.p.autoplay, self.set_autoplay, "autoplay")
        xl = label("", "m", xalign=1)
        xl.set_width_chars(5)

        def show(v):
            xl.set_label(f"{v} s" if v else "aus")
        xb = Bar(audiofx.CROSSFADE_CHOICES[-1][0], lambda v: (show(v), self.p.set_crossfade(v)))
        xb.set_value(int(engine.setting("crossfade") or 0))
        show(int(engine.setting("crossfade") or 0))
        xb.set_size_request(170, -1)
        xb.set_hexpand(False)
        eq = Switch(self.p.eq["on"], lambda on: self.p.set_eq(dict(self.p.eq, on=on)), "equalizer")
        eq_row = srow("equalizer", "vorlage: eigene", btn("󰓃 regler öffnen  e", None), eq)
        eq_btn = eq.get_prev_sibling()
        eq_btn.connect("clicked", lambda *_: self.sound_menu(eq_btn))

        def sync(*_):                       # Klang-Menü und Taste e ändern dasselbe
            eq.set_active(self.p.eq["on"])
            eq_row.hint.set_label("vorlage: " + audiofx.preset_name(self.p.eq["gains"], engine.setting("eq_custom") or {}))
            xb.set_value(int(engine.setting("crossfade") or 0))
            show(int(engine.setting("crossfade") or 0))
        self.sync_sound = sync
        sync()
        sl = btn("󰒲 stellen  s", None)
        sl.connect("clicked", lambda *_: self.sleep_menu(sl))
        self.sleep_row = srow("schlaf-timer", "gerade aus", sl)
        self.ytdlp_chk = Switch(engine.setting("ytdlp_auto"), lambda on: engine.set_setting("ytdlp_auto", on), "wöchentlich aktualisieren")
        self.ytdlp_row = srow("stand", "–", btn("󰚰 jetzt suchen", lambda: (self.say("prüfe yt-dlp …"), self.p.update_ytdlp(quiet=False), GLib.timeout_add_seconds(20, self.update_ytdlp_info))))
        self.update_ytdlp_info()
        return [Sec("ablauf", vbox(srow("autoplay", "am ende der warteschlange ähnliche titel weiterspielen", self.auto_sw),
                                   srow("überblenden", "nur, wenn der nächste titel schon geladen ist", xb, xl), spacing=0), spacing=2),
                Sec("klang", vbox(eq_row, self.sleep_row, spacing=0), spacing=2),
                Sec("wiedergabe-motor (yt-dlp)", vbox(srow("wöchentlich aktualisieren", "youtube ändert sich oft; geht ein titel nicht, sucht musicalist von selbst nach einer neuen version", self.ytdlp_chk),
                                                      self.ytdlp_row, spacing=0), spacing=2)]

    def update_ytdlp_info(self):
        t = engine.setting("ytdlp_checked") or 0
        when = time.strftime("%d.%m. %H:%M", time.localtime(t)) if t else "noch nie"
        self.ytdlp_row.title.set_label(f"stand {engine.ytdlp_version()}")
        self.ytdlp_row.hint.set_label(f"zuletzt geprüft {when}")
        return False

    # ---------- musik & offline ----------
    OFF_MB = [(0, "unbegrenzt"), (500, "500 mb"), (1024, "1 gb"), (2048, "2 gb"), (5120, "5 gb"), (10240, "10 gb")]

    def set_offline(self):
        self.off_chk = Switch(engine.setting("offline"), self.offline_on, "meistgehörte speichern")
        self.off_n = chips([(k, f"top {k}") for k in (10, 25, 50, 100)], engine.setting("offline_n") or 25, lambda v: self.offline_set("offline_n", v), wrap=False)
        self.off_mb = tui.Select(lambda v: self.offline_set("offline_mb", int(v)), tooltip="höchstens so viel platz")
        self.off_row = srow("höchstens", "belegt: –", btn("󰑐", self.offline_sync, "q", tip="jetzt abgleichen"), self.off_mb)
        self.off_pins = srow("von dir gemerkt", "–", btn("ansehen", lambda: self.open_detail("offline", "")))
        self.p.offline.listeners.append(self.update_offline)
        self.update_offline()
        self.local_chk = Switch(engine.setting("local"), self.set_local_on, "lokale musik")
        self.local_row = srow("–", "–", btn("󰑐", lambda: self.rescan_local(say_done=True), "q", tip="neu einlesen"), btn("󰉋 ordner wählen", self.pick_local_dir))
        self.update_local_info()
        self.sp_pls, self.sp_sel, self.sp_cancel = [], {}, None
        self.sp_list = vbox(spacing=0, visible=False)
        self.sp_go = btn("󰐊 starten", self.spotify_go, "on")
        self.sp_go.set_sensitive(False)
        r1 = srow("1. export auswählen", "spotify → privatsphäre → „deine daten herunterladen“ (kontodaten)", btn("zip", self.spotify_pick), btn("ordner", lambda: self.spotify_pick(True)))
        r2 = srow("2. playlists ankreuzen", "noch kein export gewählt", btn("auswahl", lambda: self.sp_list.set_visible(not self.sp_list.get_visible())))
        self.sp_file, self.sp_state = r1.hint, r2.hint
        return [Sec("offline", vbox(srow("meistgehörte titel speichern", "was du länger nicht hörst, fällt von allein heraus", self.off_chk), srow("anzahl", "", self.off_n), self.off_row, self.off_pins, spacing=0), spacing=2),
                Sec("lokale musik", vbox(srow("ordner abspielen", "mp3, flac, ogg, opus, m4a · ohne radio und likes", self.local_chk), self.local_row, spacing=0), spacing=2),
                Sec("von spotify importieren", vbox(r1, r2, self.sp_list, srow("3. importieren", "sucht jeden titel in youtube music und legt private playlists an; braucht die anmeldung", self.sp_go), spacing=0), spacing=2)]

    def offline_on(self, on):
        self.offline_set("offline", on)
        self.say("meistgehörte werden gespeichert" if on else "offline aus, gespeicherte titel werden gelöscht")

    def offline_set(self, key, v):
        engine.set_setting(key, v)
        self.p.offline.sync()
        self.update_offline()

    def offline_sync(self):
        if not self.p.offline.sync():
            self.say("abgleich läuft schon")
        self.update_offline()

    def update_offline(self):
        off, on, n = self.p.offline, engine.setting("offline"), engine.setting("offline_n") or 25
        self.off_n.set(n)
        self.off_mb.set_options([(str(k), name) for k, name in self.OFF_MB], str(engine.setting("offline_mb") or 0))
        top = off.top(n) if on else []
        have = sum(1 for t, _s, _c in top if off.path(t["videoId"]))
        txt = f"belegt: {off.size() / 1e6:.0f} mb"
        if on:
            txt += f" · {have}/{len(top)} da" if top else " · noch nichts oft genug gehört"
            if off.busy and off.status:
                txt += f" · {off.status}"
        if not engine.setting("history"):
            txt += " · hörverlauf ist aus, es wird nicht gezählt"
        self.off_row.hint.set_label(txt)
        self.off_pins.hint.set_label(f"{len(off.pins)} titel, bleiben bis du sie entfernst" if off.pins else "noch nichts. im titel-menü: offline speichern")
        return False

    # ---------- lokale Musik ----------
    def update_local_info(self):
        lib = self.p.locallib
        d = engine.setting("local_dir") or lib.root or lib.default_root()
        home = os.path.expanduser("~")
        self.local_row.title.set_label("~" + d[len(home):] if d.startswith(home) else d)
        self.local_row.hint.set_label((f"{len(lib.tracks)} titel" if self.local_scanned else "noch nicht eingelesen") if engine.setting("local") else "aus")

    def set_local_on(self, on):
        engine.set_setting("local", on)
        self.render_lib()
        if on:
            self.rescan_local(say_done=True)
        self.update_local_info()

    def pick_local_dir(self):
        dlg = Gtk.FileDialog(title="Musikordner wählen")
        cur = engine.setting("local_dir") or self.p.locallib.default_root()
        if os.path.isdir(cur):
            dlg.set_initial_folder(Gio.File.new_for_path(cur))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            engine.set_setting("local_dir", f.get_path())
            self.local_scanned = False
            self.rescan_local(say_done=True)
        dlg.select_folder(self, None, done)

    # ---------- spotify-import (DSGVO-Datenexport → playlists, spotify_import.py) ----------
    def spotify_pick(self, folder=False):
        dlg = Gtk.FileDialog(title="Spotify-Export wählen")
        home = Gio.File.new_for_path(os.path.expanduser("~/Downloads"))
        if home.query_exists(None):
            dlg.set_initial_folder(home)

        def done(d, res):
            try:
                f = (d.select_folder_finish if folder else d.open_finish)(res)
            except GLib.Error:
                return
            self.spotify_load(f.get_path())
        (dlg.select_folder if folder else dlg.open)(self, None, done)

    def spotify_load(self, path):
        import spotify_import as si
        try:
            self.sp_pls = si.parse(path)
        except Exception as e:  # noqa: BLE001
            self.sp_pls = []
            self.say(f"spotify-export nicht lesbar: {e}", error=True)
        self.sp_file.set_label(os.path.basename(path))
        tui.clear(self.sp_list)
        self.sp_sel = {}
        if not self.sp_pls:
            self.sp_state.set_label("keine playlists gefunden – ist das der export „kontodaten“ (Playlist1.json)?")
            self.sp_go.set_sensitive(False)
            return
        for i, p in enumerate(self.sp_pls):
            self.sp_sel[i] = True
            self.sp_list.append(srow(p["name"], f"{len(p['tracks'])} titel", Switch(True, lambda on, i=i: (self.sp_sel.__setitem__(i, on), self.sp_count()), p["name"])))
        self.sp_count()
        self.sp_go.set_sensitive(True)

    def sp_count(self):
        pick = [p for i, p in enumerate(self.sp_pls) if self.sp_sel.get(i)]
        self.sp_state.set_label(f"{len(pick)} von {len(self.sp_pls)} gewählt · {sum(len(p['tracks']) for p in pick)} titel")

    def spotify_go(self):
        import spotify_import as si
        if not os.path.exists(engine.BROWSER_JSON):
            self.say("zum importieren erst bei youtube music anmelden", error=True)
            return
        if self.sp_cancel is not None:
            self.sp_cancel.set()
            return
        pick = [p for i, p in enumerate(self.sp_pls) if self.sp_sel.get(i)]
        if not pick:
            return
        import threading
        self.sp_cancel = threading.Event()
        self.sp_go.set_label("󰜺 abbrechen")

        def prog(d, t, txt):
            GLib.idle_add(self.sp_state.set_label, txt)

        def work():
            try:
                rep = si.run(self.p.music, pick, prog, self.sp_cancel)
            except Exception as e:  # noqa: BLE001
                rep = {"made": 0, "tracks": 0, "missing": [], "errors": [engine.explain(e)]}
            GLib.idle_add(fin, rep)

        def fin(rep):
            self.sp_cancel = None
            self.sp_go.set_label("󰐊 starten")
            txt = f"{rep['made']} playlists angelegt ({rep['tracks']} titel)"
            if rep["missing"]:
                txt += f" · {len(rep['missing'])} nicht gefunden (Liste: {si.MISSING_FILE})"
            if rep["errors"]:
                txt += " · " + "; ".join(rep["errors"][:2])
            self.sp_state.set_label(txt)
            self.say(txt, error=bool(rep["errors"]))
            if rep["made"] and hasattr(self, "refresh_library"):
                try:
                    self.refresh_library()
                except Exception:  # noqa: BLE001
                    pass
        threading.Thread(target=work, daemon=True).start()

    # ---------- verlauf & daten ----------
    def set_data(self):
        self.hist_chk = Switch(engine.setting("history"), self.set_history, "verlauf")
        self.hist_row = srow("verlauf führen", "–", self.confirm_btn("leeren", self.clear_history), self.hist_chk)
        self.update_hist_info()
        self.yt_chk = Switch(engine.setting("yt_history"), lambda on: (engine.set_setting("yt_history", on), on or setattr(self.p, "_ytr", None)), "an youtube melden")
        rec = srow("protokoll", "grundlage für auswertung, kronen und rückblicke", self.confirm_btn("löschen …", self.an_clear))
        rec.connect("map", lambda *_: rec.hint.set_label("grundlage für auswertung, kronen und rückblicke · " + f"{len(self.p.journal.rows or []):,} einträge".replace(",", " ")))
        show = label("", "m", "sm", wrap=True, visible=False)
        show.set_selectable(True)

        def preview():
            show.set_visible(not show.get_visible())
            if show.get_visible():
                ac = self.p.account
                text = json.dumps(usage.package(self.p.journal.load(), ac._version() if ac else "?"), ensure_ascii=False, indent=1)
                show.set_label(re.sub(r"\[[^\]]*\]", lambda m: " ".join(m.group(0).split()), text))

        def delete():
            ac = self.p.account
            if ac is None or not ac.on:
                return self.say("ohne konto liegt nichts auf dem server")
            tui.background(ac.delete_usage, done=lambda r: self.say(f"löschen: {r}", error=True) if isinstance(r, Exception) else self.say("nutzungsdaten auf dem server gelöscht"))
        use = srow("mit dem entwickler teilen", "unter deinem kontonamen: knöpfe, seiten, woher titel starten, hörzeit je stunde, fehler. keine titel, künstler·innen, suchbegriffe oder chats",
                   Switch(usage.on(), lambda on: (usage.set_on(on), show.set_visible(False)), "nutzungsdaten"))
        return [Sec("hörverlauf", vbox(self.hist_row, srow("an youtube melden", "ab 10 s, wie auf der website; verbessert die vorschläge. braucht die anmeldung", self.yt_chk), spacing=0), spacing=2),
                Sec("hörverhalten", rec, spacing=2),
                Sec("nutzungsdaten", vbox(use, srow("was würde gesendet?", "", btn("heutiges paket ansehen", preview)), show, srow("meine daten", "auf dem server", self.confirm_btn("löschen", delete)), spacing=0), spacing=2)]

    def set_history(self, on):
        engine.set_setting("history", on)
        if not on:
            self.p._hist = None             # laufender Titel wird auch nicht mehr eingetragen
            self.p.journal.cur = None
        self.drawer.set_enabled(on)
        self.update_hist_info()
        self.say("hörverlauf an" if on else "hörverlauf aus, es wird nichts mehr gemerkt")

    def clear_history(self):
        self.p.history.clear()
        self.p.emit("history")
        self.update_hist_info()
        self.say("hörverlauf gelöscht")

    # ---------- freigaben ----------
    def set_friends(self):
        f = self.fr
        if f is None:
            return []
        rc = getattr(f, "recaps", None)
        self.share_sw = Switch(f.share, lambda on: (f.set_share(on), self.fill_friends()), "stand teilen")
        self.level_ch = chips([(k, k) for k in f.LEVELS], f.level, lambda k: (f.set_level(k), self.fill_friends()), wrap=False)
        self.inc_ch = chips([(15, "15 min"), (30, "30 min"), (0, "bis ich ausschalte"), (None, "aus")], -1, lambda m: (f.set_incognito(m), self.fill_friends(), self.fill_friend_settings()), wrap=False)
        self.inc_row = srow("gerade aus", "andere sehen nur, dass du incognito bist", self.inc_ch)
        level = srow("umfang", "minimal: läuft gerade, letzte 5, hörzeit · normal: dazu empfehlungen, top-listen · mehr: dazu typ, vielfalt, serie", self.level_ch)
        out = [Sec("wer sieht was", vbox(srow("meinen stand teilen", "läuft gerade, zuletzt gehört, empfehlungen · nur bestätigte freund·innen", self.share_sw), level,
                                         srow("lesebestätigungen", "„gelesen“ bei den anderen", Switch(f.read_receipts, f.set_read_receipts, "lesebestätigungen")), spacing=0), spacing=2),
               Sec("incognito", self.inc_row, spacing=2)]
        if rc is not None:
            def test():
                self.say("wochenbild wird erstellt …")
                tui.background(lambda: rc.make("w", force=True), done=lambda r: self.say(f"rückblick: {r}", error=True) if isinstance(r, Exception)
                               else (self.show_tab("friends"), self._fr_goto(("recaps", "-"))) if r else self.say("noch keine zahlen für diese woche"))
            out.append(Sec("rückblicke", vbox(srow("bilder von selbst speichern", "~/Pictures/musicalist", Switch(rc.auto, rc.set_auto, "bilder speichern")),
                                              srow("wochenbild testen", "", btn("󰄨 erstellen", test)), spacing=0), spacing=2))
        if self.p.jam is not None:
            b = btn("ansehen", self.trusted_dialog)
            r = srow("gemerkte geräte", "haben in jeder deiner marmeladen sofort rechte", b)
            r.connect("map", lambda *_: b.set_label(f"{len(self._trusted())} ansehen"))
            out.append(Sec("marmelade", r, spacing=2))
        out[0].connect("map", lambda *_: self.fill_friend_settings())
        self.fill_friend_settings()
        return out

    def fill_friend_settings(self):
        f = self.fr
        if f is None or not hasattr(self, "inc_ch"):
            return
        u = f.inc_until
        self.share_sw.set_active(f.share)
        self.level_ch.set(f.level)
        self.inc_row.title.set_label("gerade aus" if not u else "an, bis du es ausschaltest" if u == 1 else f"an bis {time.strftime('%H:%M', time.localtime(u))}")
        self.inc_ch.set(0 if u == 1 else -1)
        self.inc_ch.btns[None].set_visible(bool(u))

    @staticmethod
    def _trusted():
        import jam
        return jam.trusted(False)

    def trusted_dialog(self):
        lst = vbox(spacing=0)

        def drop(k):
            t = self._trusted()
            t.pop(k, None)
            engine.set_setting("jam_trusted", t)
            fill()

        def fill():
            tui.clear(lst)
            for k, n in self._trusted().items():
                lst.append(srow(str(n or "gerät"), "", btn("vergessen", lambda k=k: drop(k))))
            if lst.get_first_child() is None:
                lst.append(label("noch keins. in der marmelade: ⋮ neben einer person → merken", "m", wrap=True))
        fill()
        d = dialog(self, "gemerkte geräte", lst)
        d.present()
        return d

    # ---------- fenster & desktop ----------
    def set_window(self):
        self.bg_chk = Switch(engine.setting("background"), lambda on: engine.set_setting("background", on), "hintergrund")
        ok = preview_supported()
        self.hover_chk = Switch(engine.setting("hover"), self.set_hover, "vorschau-karte")
        self.desk_chk = Switch(engine.setting("desk"), self.set_desk, "anzeige")
        self.desk_pos = tui.Select(self.set_desk_pos, tooltip="wo auf dem bildschirm")
        self.desk_pos.set_options(DESK_POS, engine.setting("desk_pos"))
        for w in (self.hover_chk, self.desk_chk, self.desk_pos):
            w.set_sensitive(ok)
        return [Sec("beim schließen", srow("im hintergrund weiterspielen", "aus: ✕ und q beenden musicalist, die musik stoppt", self.bg_chk), spacing=2),
                Sec("auf dem desktop", vbox(srow("vorschau-karte am unteren rand", "maus an den rand: titel und knöpfe · " + ("braucht wayland mit layer-shell" if ok else "hier nicht verfügbar, braucht gtk4-layer-shell unter wayland"), self.hover_chk),
                                            srow("anzeige auf dem hintergrundbild", "unter den fenstern, sichtbar, wo der hintergrund frei ist", self.desk_pos, self.desk_chk), spacing=0), spacing=2)]

    # ---------- über & updates; versteckter Entwicklermodus (wie am Handy: 7× auf die Version, Passwort = Verwalter-Geheimnis) ----------
    DEV_SECRET = os.path.expanduser("~/.config/musicalist-server/admin-secret")      # liest auch serverist

    def set_about(self):
        ver = self.version()
        self.up_btn = btn("󰚰 nach updates suchen", lambda: getattr(self, "update_btn", None) and self.update_btn.emit("clicked"))
        self.up_row = srow(f"version {ver}", "aktuell", self.up_btn)
        up = getattr(self, "update_btn", None)

        def sync(*_):                       # der Suite-Knopf (changelog.py) kennt den Stand, hier steht er ausgeschrieben
            text, news = up.get_label() or "", up.has_css_class("news")
            self.up_row.hint.set_label((up.get_tooltip_text() or "neue version").lower() if news or len(text) > 2 else "aktuell")
            self.up_btn.set_label(text if len(text) > 2 else "󰚰 nach updates suchen")
            self.up_btn.set_sensitive(up.get_sensitive())
            self.update_badges()
        if up is not None:
            up.connect("notify::label", sync)
            up.connect("notify::sensitive", sync)
        taps = [0]
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self._dev_tap(taps))
        self.up_row.title.add_controller(click)
        self.dev_box = vbox(spacing=8)
        self.set_dev = Sec("für entwickler", self.dev_box, spacing=2)
        self.fill_dev()
        return [Sec("musicalist", vbox(self.up_row, srow("was ist neu", "", btn("änderungen", lambda: self.changelog_btn.emit("clicked"))), srow("tasten", "", btn("alle ansehen  ?", self.show_keys)),
                                       srow("youtube music", "", btn("↗ im browser öffnen", lambda: engine.open_url("https://music.youtube.com"))), spacing=0), spacing=2), self.set_dev]

    def _dev_tap(self, taps):
        taps[0] += 1
        if engine.setting("dev_on"):
            if taps[0] >= 3:
                taps[0] = 0
                self.open_serverist()
        elif taps[0] >= 7:
            taps[0] = 0
            self.fill_dev(ask=True)
        elif taps[0] >= 4:
            self.say(f"noch {7 - taps[0]}× klicken …")

    def fill_dev(self, ask=False):
        box = self.dev_box
        tui.clear(box)
        self.set_dev.off = not (engine.setting("dev_on") or ask)
        self.set_dev.set_visible(not self.set_dev.off)
        if engine.setting("dev_on"):
            box.append(srow("entwicklermodus", "an", btn("serverist öffnen", self.open_serverist), btn("sperren", self.dev_lock)))
        elif ask:
            err = label("", "err", wrap=True, xalign=0)
            ent = tui.Entry("entwickler-passwort", password=True)

            def go():
                pw = ent.get_text().strip()
                if not pw:
                    return
                err.set_label("prüfe …")
                tui.background(self._dev_check, pw, done=lambda r: self._dev_done(r, pw, err))
            ent.connect("activate", lambda *_: go())
            box.append(hbox(ent, btn("freischalten", go), btn("abbrechen", lambda: self.fill_dev()), spacing=8))
            box.append(label("das verwalter-geheimnis deines servers – wird am server geprüft und nur für dich lesbar "
                             "(~/.config/musicalist-server) abgelegt.", "m", "sm", wrap=True))
            box.append(err)
            ent.grab_focus()

    @staticmethod
    def _dev_check(pw):
        import account, urllib.request, urllib.error
        url = (account._ACCT.url if account._ACCT is not None else account.DEFAULT_URL) + "/admin/stats"
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + pw})
        try:
            urllib.request.urlopen(req, timeout=10).read()
        except urllib.error.HTTPError as e:
            raise RuntimeError("das geheimnis stimmt nicht" if e.code == 401 else f"server: {e.code}") from None
        except OSError as e:
            raise RuntimeError(f"server nicht erreichbar: {e}") from None
        return True

    def _dev_done(self, r, pw, err):
        if isinstance(r, Exception):
            err.set_label(str(r))
            return
        path = self.DEV_SECRET
        try:
            old = open(path).read().strip()
        except OSError:
            old = None
        if old != pw:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(pw + "\n")
            os.replace(path + ".tmp", path)
            engine.set_setting("dev_wrote", old is None)       # nur selbst angelegte Datei beim Ausschalten wieder löschen
        engine.set_setting("dev_on", True)
        self.say("entwicklermodus an")
        self.fill_dev()

    def dev_lock(self):
        if engine.setting("dev_wrote"):
            try:
                os.unlink(self.DEV_SECRET)
            except OSError:
                pass
        engine.set_setting("dev_wrote", False)
        engine.set_setting("dev_on", False)
        self.say("entwicklermodus aus")
        self.fill_dev()

    def open_serverist(self):
        import shutil, subprocess, sys
        d = os.path.expanduser("~/.local/share/serverist")
        cmd = [shutil.which("serverist")] if shutil.which("serverist") else \
            ([sys.executable, os.path.join(d, "serverist.py")] if os.path.exists(os.path.join(d, "serverist.py")) else None)
        if cmd is None:
            self.say("serverist ist auf diesem rechner nicht installiert (nur in der vollen ausgabe)", error=True)
            return
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def update_hist_info(self):
        n = len(self.p.history.items)
        on = engine.setting("history")
        self.hist_row.hint.set_label(("die letzten 7 tage in der rechten spalte (h) · " if on else "aus · ") + (f"{n} titel" if n else "nichts gespeichert"))

    def set_desk(self, on):
        engine.set_setting("desk", on)
        if self.on_desk_changed:
            self.on_desk_changed()

    def set_desk_pos(self, v):
        self.desk_pos.set_options(DESK_POS, v)
        engine.set_setting("desk_pos", v)
        if self.on_desk_changed:
            self.on_desk_changed()

    def set_hover(self, on):
        engine.set_setting("hover", on)
        if self.on_hover_changed:
            self.on_hover_changed(on)
