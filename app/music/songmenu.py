# musicalist – Rechtsklick-Menü für jeden Titel (jetzt, warteschlange, suche, bibliothek, hörverlauf) und die
# Playlist-Auswahl („zu playlist hinzufügen“). Im Stil des Kontomenüs (.kpop): Kopf, Rubriken mit Linie,
# Einträge mit Symbol und Taste rechts. Die Playlist-Liste ist eine zweite Seite im selben Popover.
# Außerdem: Maus länger als 0,18 s auf einem Titel → Stream-Adresse vorwärmen (Klick spielt dann sofort).
import os, subprocess, time

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

import engine
import localmusic
import tui
from tui import label, hbox, vbox

CSS = """
popover.kpop.smenu > contents { min-width: 270px; }
popover.kpop .kp-title { font-size: 13px; font-weight: bold; margin: 2px 10px 0 10px; }
popover.kpop button.opt.pl-new { color: @primary; }
popover.kpop button.opt.pl-has { color: @primary; }
popover.kpop button.opt.pl-new:hover { color: @on_primary; }
popover.kpop entry.tentry { margin: 2px 8px 4px 8px; }
popover.kpop .kp-empty { color: alpha(@foreground, 0.5); font-size: 11px; margin: 4px 10px; }
"""
PL_TTL = 300          # Playlist-Liste so lange (s) wiederverwenden


class SongMenus:
    def __init__(self, win):
        self.win, self.p = win, win.p
        self.playlists, self.pl_time = None, 0.0
        lp = engine.setting("last_playlist")
        self.last_pl = tuple(lp) if lp else None    # (id, titel) der zuletzt benutzten Playlist – steht oben

    # ---------- an eine Zeile hängen ----------
    def attach(self, row, t, extra=None):
        """Rechtsklick → Menü, Maus drauf → vorwärmen. extra() → zusätzliche Einträge [(symbol, text, fn)]."""
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", lambda g, n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED),
                                                    self.menu(g.get_widget(), x, y, t, extra() if extra else [])))
        row.add_controller(click)
        lp = Gtk.GestureLongPress()        # Touchpad/Touch: lange drücken = Rechtsklick
        lp.connect("pressed", lambda g, x, y: self.menu(g.get_widget(), x, y, t, extra() if extra else []))
        row.add_controller(lp)
        mo = Gtk.EventControllerMotion()
        mo.connect("enter", lambda c, x, y: self._hover(c.get_widget(), t, True))
        mo.connect("leave", lambda c: self._hover(c.get_widget(), t, False))
        row.add_controller(mo)

    # ---------- Album-Menü (Rechtsklick/lange drücken auf eine Album-Zeile) ----------
    def attach_album(self, row, alb):
        """alb: ytmusicapi-Album ({browseId,title,artists,thumbnails,year}) oder {browseId,title,artist,thumb}."""
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", lambda g, n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED), self.album_menu(g.get_widget(), x, y, alb)))
        row.add_controller(click)
        lp = Gtk.GestureLongPress()
        lp.connect("pressed", lambda g, x, y: self.album_menu(g.get_widget(), x, y, alb))
        row.add_controller(lp)

    def album_menu(self, widget, x, y, alb):
        import friends as fr
        w, p = self.win, self.p
        bid = alb.get("browseId")
        if not bid:
            return
        title = alb.get("title") or "?"
        pop = self._popover(widget, x, y)
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=120,
                          vhomogeneous=False, hhomogeneous=True)
        main = vbox(spacing=1)
        head = label(title, "kp-title", ellipsize=True)
        head.set_max_width_chars(34)
        main.append(head)
        main.append(label(fr.album_artist(alb), "kp-sub", ellipsize=True))
        it = lambda *a, **k: self._item(main, pop, *a, **k)
        self._rub(main, "album")
        it("󰀥", "album öffnen", lambda: w.open_detail("album", bid))

        def tracks(fn):
            def done(res):
                if isinstance(res, Exception) or not res[1]:
                    w.say("album ließ sich nicht laden", error=True)
                else:
                    fn(res[1])
            tui.background(p.music.album, bid, done=done)
        it("󰋽", "info", lambda: self.info_popup(widget, x, y, "album", bid, title, fr.album_artist(alb)))
        it("󰐊", "album abspielen", lambda: tracks(lambda ts: p.play_tracks(ts)))
        it("+", "an warteschlange anhängen", lambda: tracks(lambda ts: ([p.add(dict(t)) for t in ts], w.say(f"{len(ts)} titel angehängt"))))
        _on = engine.sammlung_has("album", bid)

        def _heart():
            engine.sammlung_set("album", bid, title, "", not _on)
            w.say(f"„{title}“ ist jetzt in deiner bibliothek (gemerkt)" if not _on else f"„{title}“ aus der bibliothek genommen")
            if hasattr(w, "update_sammlung"):
                w.update_sammlung()
            if getattr(w, "account", None) is not None:
                tui.background(p.music.collection_sync, "album", bid, not _on,
                               done=lambda r: w.say(f"bei youtube music nicht gespeichert: {engine.explain(r)}", error=True) if isinstance(r, Exception) else None)
        it("󰋑" if _on else "󰋕", "aus der bibliothek nehmen" if _on else "in bibliothek merken", _heart)
        if getattr(p, "friends", None) is not None:
            def _all():
                if p.friends.recommend_album(alb):
                    w.say("freunde sehen: album empfohlen" + ("" if p.friends.share else " – sobald du teilen einschaltest"))
            it("󰡉", "teilen", lambda: self._show_share(stack, share_box, pop, _all,
                                                    lambda fx: (p.friends.send_msg(fx, "", alb=alb), w.say(f"album an {fx.get('name') or 'freund'} geschickt")),
                                                    f"„{title}“"), "›", close=False)
        stack.add_named(main, "main")
        share_box = vbox(spacing=1)
        stack.add_named(share_box, "share")
        pop.set_child(stack)
        pop.popup()

    # ---------- Info-Seite (Veröffentlichung groß, darunter Einzelheiten) ----------
    def info_popup(self, widget, x, y, kind, ident, title, sub="", t=None):
        pop = self._popover(widget, x, y)
        box = vbox(spacing=2)
        box.set_size_request(300, -1)
        box.append(label("󰋽  info", "kp-head"))
        h = label(title or "?", "kp-title", ellipsize=True)
        h.set_max_width_chars(34)
        box.append(h)
        if sub:
            box.append(label(sub, "kp-sub", ellipsize=True))
        body = vbox(spacing=2)
        body.append(label("lädt …", "kp-empty"))
        box.append(body)
        pop.set_child(box)
        pop.popup()

        def done(res):
            tui.clear(body)
            if isinstance(res, Exception):
                body.append(label(f"geht nicht: {engine.explain(res)}", "kp-empty", wrap=True))
                return
            body.append(label(res["label"], "kp-rub"))
            big = label(res["date"] or "unbekannt", "accent", xalign=0)
            big.set_markup(f"<span size='x-large' weight='bold'>{GLib.markup_escape_text(res['date'] or 'unbekannt')}</span>")
            big.set_margin_start(10)
            big.set_margin_bottom(6)
            body.append(big)
            for k, v in res["rows"]:
                body.append(hbox(label(k, "dim", xalign=0, hexpand=True), label(v, xalign=1, ellipsize=True), spacing=12))
            if res.get("about"):
                a = label(res["about"][:300], "kp-sub", wrap=True, xalign=0)
                a.set_max_width_chars(40)
                body.append(a)
        tui.background(self.p.music.info, kind, ident, t, done=done)

    def _hover(self, w, t, on):
        tid = getattr(w, "_warm_id", None)
        if tid:
            GLib.source_remove(tid)
            w._warm_id = None
        if on:
            def go():
                w._warm_id = None
                self.p.resolver.warm(t.get("videoId"))
                return False
            w._warm_id = GLib.timeout_add(180, go)

    # ---------- Popover-Grundgerüst ----------
    def _popover(self, widget, x=None, y=None):
        pop = Gtk.Popover(has_arrow=False)
        pop.add_css_class("tpop")
        pop.add_css_class("kpop")
        pop.add_css_class("smenu")
        pop.set_parent(widget)
        if x is not None:                    # an der Mausposition: Menü beginnt dort und geht nach rechts
            pop.set_halign(Gtk.Align.START)
            pop.set_position(Gtk.PositionType.BOTTOM)
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
            pop.set_pointing_to(r)
        self.open_pop = pop
        pop.connect("closed", self._pop_closed)
        return pop

    open_pop = None          # offenes Menü: die Verlauf-Leiste darf dann weder zugehen noch ihre Zeilen neu bauen

    def _pop_closed(self, pop):
        if self.open_pop is pop:
            self.open_pop = None
        GLib.idle_add(lambda: (pop.unparent(), False)[1])

    @staticmethod
    def _rub(box, text=""):
        line = Gtk.Box()
        line.add_css_class("kp-line")
        box.append(line)
        if text:
            box.append(label(text, "kp-rub"))

    @staticmethod
    def _item(box, pop, icon, text, fn, key="", danger=False, close=True, cls=None):
        b = Gtk.Button(focus_on_click=False)
        b.add_css_class("opt")
        if danger:
            b.add_css_class("danger")
        if cls:
            b.add_css_class(cls)
        b.set_child(hbox(label(icon, xalign=0.5), label(text, hexpand=True, ellipsize=True), label(key, "kp-key"),
                         spacing=10))

        def go(*_):
            if close:
                pop.popdown()
                GLib.idle_add(lambda: (fn(), False)[1])
            else:
                fn()
        b.connect("clicked", go)
        box.append(b)
        return b

    # ---------- Titel-Menü ----------
    def menu(self, widget, x, y, t, extra=()):
        w, p = self.win, self.p
        pop = self._popover(widget, x, y)
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=120,
                          vhomogeneous=False, hhomogeneous=True)
        main = vbox(spacing=1)
        head = label(t.get("title") or "?", "kp-title", ellipsize=True)
        head.set_max_width_chars(34)
        main.append(head)
        sub = " · ".join(x for x in (t.get("artist"), t.get("album")) if x)
        if sub:
            s = label(sub, "kp-sub", ellipsize=True)
            s.set_max_width_chars(36)
            main.append(s)
        cur = p.current is not None and p.current.get("videoId") == t.get("videoId")
        loc = localmusic.is_local(t)
        it = lambda *a, **k: self._item(main, pop, *a, **k)
        self._rub(main, "abspielen")
        if not cur:
            it("󰐊", "jetzt abspielen", lambda: (p.play_now(t), p.start_radio(t) if p.autoplay and not loc else None), "klick")
        it("»", "als nächstes", lambda: (p.add(dict(t), next_=True), w.say(f"» {t['title']}")))
        it("+", "an warteschlange anhängen", lambda: (p.add(dict(t)), w.say(f"+ {t['title']}")))
        if not loc:
            it("󰐹", "radio zu diesem titel", lambda: (p.start_radio(t), w.say("radio startet …")))
            self._rub(main, "sammeln")
            it("󰐒", "zu playlist hinzufügen", lambda: self._show_pl(stack, pl_box, pop, [t]), "›", close=False)
            import sharedlist
            for sl in sharedlist.mine()[:4]:          # gemeinsame Playlists direkt im Menü
                def add_shared(sl=sl):
                    me = (p.friends.name if getattr(p, "friends", None) is not None else "") or "ich"
                    tui.background(sharedlist.add, sl["code"], t, me,
                                   done=lambda r, n=sl["name"]: w.say(str(r), error=True) if isinstance(r, Exception) else w.say(f"zu „{n}“ hinzugefügt"))
                it("󰡉", f"zu „{sl['name']}“ (gemeinsam)", add_shared)
        if not loc:
            liked = bool(t.get("liked") or (w.account is None and engine.is_local_liked(t.get("videoId"))))
            it("󰋑" if liked else "󰋕", "gefällt mir nicht mehr" if liked else "gefällt mir",
               lambda: p.rate(t, not liked), "l" if cur else "")
        if not loc:
            dis = engine.is_disliked(t.get("videoId"))
            it("󰔑" if dis else "󰔒", "„gefällt mir nicht“ zurücknehmen" if dis else "gefällt mir nicht",
               lambda: p.dislike(t, not dis), "d" if cur else "")
        if not loc and getattr(p, "friends", None) is not None:
            def _all():
                if p.friends.recommend(t):
                    w.say("freunde sehen: empfohlen" + ("" if p.friends.share else " – sobald du teilen einschaltest (bibliothek → freunde)"))
            it("󰡉", "teilen", lambda: self._show_share(stack, share_box, pop, _all,
                                                    lambda fx: (p.friends.send_to(fx, t), w.say(f"an {fx.get('name') or 'freund'} geschickt")),
                                                    f"„{t.get('title') or '?'}“"), "›", close=False)
        if t.get("artist") or t.get("albumId") or t.get("podcastId"):
            self._rub(main, "öffnen")
            if t.get("podcastId"):
                it("󰦖", f"podcast · {t.get('album') or t.get('artist') or 'öffnen'}", lambda: w.open_detail("podcast", t["podcastId"]))
            elif t.get("artist"):
                it("󰠃", f"künstler · {(t.get('artist') or '').split(',')[0]}", lambda: w.open_artist(t))
            if t.get("albumId"):
                it("󰀥", f"album · {t.get('album') or 'öffnen'}", lambda: w.open_detail("album", t["albumId"]))
        if not loc:
            it("󰋽", "info", lambda: self.info_popup(widget, x, y, "track", t["videoId"], t.get("title"), t.get("artist") or "", t))
        if cur:
            it("󰍰", "lyrics", lambda: w.show_tab("lyrics"), "4")
        self._rub(main)
        if not loc:
            off = p.offline
            if off.is_pinned(t["videoId"]):
                it("󰇚", "offline nicht mehr halten", lambda: (off.unpin([t["videoId"]]), w.say("offline: freigegeben")))
            else:
                it("󰇚", "offline speichern", lambda: (off.pin([t]), w.say(f"offline: {t['title']} wird geladen …")))
        if loc and not localmusic.is_pod(t):
            folder = os.path.dirname(localmusic.path_of(t["videoId"]))
            it("󰉋", "im ordner zeigen", lambda: engine.open_url(folder))
        else:
            url = f"https://music.youtube.com/watch?v={t['videoId']}"
            it("󰆏", "link kopieren", lambda: (Gdk.Display.get_default().get_clipboard().set_content(Gdk.ContentProvider.new_for_value(url)),
                        w.say("link kopiert")))
            it("↗", "im browser öffnen", lambda: engine.open_url(url))
        if extra:
            self._rub(main)
            for e in extra:
                it(e[0], e[1], e[2], danger=len(e) > 3 and e[3])
        stack.add_named(main, "main")
        pl_box = vbox(spacing=1)
        stack.add_named(pl_box, "pl")
        share_box = vbox(spacing=1)
        stack.add_named(share_box, "share")
        pop.set_child(stack)
        pop.popup()
        return pop

    # ---------- Teilen → an … (alle Freunde nur hier, nicht im Hauptmenü) ----------
    def _show_share(self, stack, box, pop, to_all, to_friend, what):
        tui.clear(box)
        self._item(box, pop, "‹", "zurück", lambda: stack.set_visible_child_name("main"), close=False)
        self._rub(box)
        box.append(label("󰡉  teilen → an …", "kp-head"))
        sub = label(what, "kp-sub", ellipsize=True)
        sub.set_max_width_chars(36)
        box.append(sub)
        self._item(box, pop, "󰡉", "an alle freunde empfehlen", to_all)
        self._rub(box)
        fr = sorted(self.p.friends.friends, key=lambda f: (f.get("name") or "").lower())
        lst = vbox(spacing=1)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                    max_content_height=320, child=lst)

        def fill(q=""):
            tui.clear(lst)
            hit = [f for f in fr if q in (f.get("name") or "").lower()]
            for fx in hit:
                self._item(lst, pop, "󰀄", fx.get("name") or "freund", lambda fx=fx: to_friend(fx))
            if not hit:
                lst.append(label("niemand gefunden" if fr else "noch keine freunde", "kp-empty"))
        if len(fr) > 6:
            entry = tui.Entry("freund suchen …")
            entry.connect("changed", lambda e: fill(e.get_text().strip().lower()))
            box.append(entry)
        box.append(scroll)
        fill()
        stack.set_visible_child_name("share")

    # ---------- Playlist-Auswahl ----------
    def picker(self, anchor, tracks, x=None, y=None):
        """Eigenes Popover nur mit der Playlist-Liste (Knopf „󰐒 playlist“, Taste a)."""
        tracks = [t for t in tracks if t]
        if not tracks:
            self.win.say("nichts zum hinzufügen")
            return None
        pop = self._popover(anchor, x, y)
        box = vbox(spacing=1)
        pop.set_child(box)
        self._fill_pl(box, pop, tracks, back=None)
        pop.popup()
        return pop

    def _show_pl(self, stack, box, pop, tracks):
        self._fill_pl(box, pop, tracks, back=lambda: stack.set_visible_child_name("main"))
        stack.set_visible_child_name("pl")

    def _fill_pl(self, box, pop, tracks, back):
        tui.clear(box)
        w = self.win
        n = len(tracks)
        what = f"„{tracks[0]['title']}“" if n == 1 else f"{n} titel"
        if back:
            self._item(box, pop, "‹", "zurück", back, close=False)
            self._rub(box)
        head = label("󰐒  zu playlist hinzufügen", "kp-head")
        box.append(head)
        s = label(what, "kp-sub", ellipsize=True)
        s.set_max_width_chars(36)
        box.append(s)
        if w.account is None:
            box.append(label("dafür erst anmelden (󰀄 konto → mit zen / firefox anmelden)", "kp-empty", wrap=True))
            return
        lst = vbox(spacing=1)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                    max_content_height=320, child=lst)
        box.append(scroll)
        self._rub(box)
        entry = tui.Entry("name der neuen playlist …")
        entry.set_visible(False)
        new_btn = self._item(box, pop, "+", "neue playlist …", lambda: (entry.set_visible(True), entry.grab_focus()),
                             close=False, cls="pl-new")
        box.append(entry)

        def create():
            name = entry.get_text().strip()
            if not name:
                return
            pop.popdown()
            self.create(name, tracks)
        entry.connect("activate", lambda *_: create())
        new_btn.set_tooltip_text("neue (private) playlist mit diesen titeln anlegen")

        def show(pls):
            tui.clear(lst)
            if isinstance(pls, Exception):
                lst.append(label(f"playlists laden ging nicht: {str(pls)[:80]}", "kp-empty", wrap=True))
                return
            if self.last_pl and any(pl["id"] == self.last_pl[0] for pl in pls):
                lst.append(label("zuletzt", "kp-rub"))
                b = self._item(lst, pop, "󰐒", self.last_pl[1], lambda pl=self.last_pl: self.add(pl, tracks))
                GLib.idle_add(lambda: (b.grab_focus(), False)[1])     # „a“, dann Enter
                lst.append(label("alle", "kp-rub"))
            if not pls:
                lst.append(label("noch keine eigenen playlists", "kp-empty"))
            if n == 1:
                self._rows_single(lst, pop, pls, tracks[0])
                return
            for pl in pls:
                self._item(lst, pop, "󰲸", pl["title"], lambda pl=pl: self.add((pl["id"], pl["title"]), tracks),
                           str(pl.get("count") or ""))
        if self.playlists is not None and time.monotonic() - self.pl_time < PL_TTL:
            show(self.playlists)
        else:
            lst.append(label("lädt playlists …", "kp-empty"))

            def done(res):
                if not isinstance(res, Exception):
                    self.playlists, self.pl_time = res, time.monotonic()
                show(res)
            tui.background(self.p.music.editable_playlists, done=done)

    def _rows_single(self, lst, pop, pls, t):
        """Ein Titel: Haken-Liste wie in der Handy-App. Anhaken legt ihn dazu und lässt das Menü offen (mehrere Playlists nacheinander),
        wieder abhaken nimmt ihn zurück; Playlists, in denen er schon liegt, sind abgehakt („schon drin“)."""
        vid, w = t["videoId"], self.win
        inside, added = set(), {}                    # inside: schon vorher drin · added: pid → setVideoId aus dieser Auswahl
        rows = {}

        def mark(pid):
            b = rows.get(pid)
            if b is not None:
                on = pid in inside or pid in added
                b.get_child().get_first_child().set_label("[■]" if on else "[ ]")
                (b.add_css_class if on else b.remove_css_class)("pl-has")

        def toggle(pl):
            pid, title = pl["id"], pl["title"]
            if pid in added:
                sv = added[pid]
                if not sv:
                    w.say("ließ sich nicht zurücknehmen – in der playlist selbst entfernen", error=True)
                    return
                added.pop(pid)
                mark(pid)

                def undone(res):
                    if isinstance(res, Exception):
                        added[pid] = sv
                        mark(pid)
                        w.say(f"playlist: {str(res)[:120]}", error=True)
                    else:
                        self.pl_time = 0.0
                        w.say(f"„{t['title']}“ wieder aus „{title}“ entfernt")
                tui.background(self.p.music.remove_one, pid, vid, sv, done=undone)
            elif pid in inside:
                w.say(f"„{t['title']}“ ist schon in „{title}“ – zum entfernen in der playlist selbst")
            else:
                added[pid] = None
                self.last_pl = (pid, title)
                engine.set_setting("last_playlist", [pid, title])
                mark(pid)

                def done(res):
                    if isinstance(res, Exception):
                        added.pop(pid, None)
                        mark(pid)
                        w.say(f"playlist: {str(res)[:120]}", error=True)
                        return
                    new, sv = res
                    self.pl_time = 0.0
                    if new:
                        added[pid] = sv
                        w.say(f"󰐒 „{t['title']}“ → „{title}“")
                    else:
                        added.pop(pid, None)
                        inside.add(pid)
                        mark(pid)
                        w.say(f"󰀦 bereits in „{title}“", error=True)
                tui.background(self.p.music.add_one, pid, vid, done=done)
        for pl in pls:
            b = self._item(lst, pop, "[ ]", pl["title"], lambda pl=pl: toggle(pl), str(pl.get("count") or ""), close=False)
            rows[pl["id"]] = b

        def got(res):
            if isinstance(res, Exception):
                return
            inside.update(res)
            for pid in rows:
                mark(pid)
        tui.background(self.p.music.playlists_containing, vid, done=got)
        self._rub(lst)
        self._item(lst, pop, "󰄬", "fertig", lambda: None)

    def add(self, pl, tracks):
        pid, title = pl
        self.last_pl = (pid, title)
        engine.set_setting("last_playlist", [pid, title])
        vids = [t["videoId"] for t in tracks]
        self.win.say(f"füge zu „{title}“ hinzu …")

        def done(res):
            if isinstance(res, Exception):
                self.win.say(f"playlist: {str(res)[:120]}", error=True)
            else:
                added, dup = res
                if added:
                    self.pl_time = 0.0                 # Anzahl hat sich geändert
                if not added:
                    self.win.say(f"󰀦 bereits in „{title}“" if len(vids) == 1 else
                                 f"󰀦 alle {len(vids)} titel bereits in „{title}“", error=True)
                elif dup:
                    self.win.say(f"󰐒 {added} → „{title}“ · {dup} bereits drin")
                else:
                    self.win.say(f"󰐒 {added} titel → „{title}“" if added > 1 else
                                 f"󰐒 „{tracks[0]['title']}“ → „{title}“")
        tui.background(self.p.music.add_to_playlist, pid, vids, done=done)

    def create(self, name, tracks):
        vids = [t["videoId"] for t in tracks]
        self.win.say(f"lege „{name}“ an …")

        def done(res):
            if isinstance(res, Exception):
                self.win.say(f"playlist anlegen: {str(res)[:120]}", error=True)
                return
            self.last_pl = (res, name)
            self.pl_time = 0.0
            self.win.say(f"󰐒 neue playlist „{name}“ mit {len(vids)} titel{'n' if len(vids) != 1 else ''}")
            self.win.library_stale = True            # Liste erst beim nächsten Öffnen der Bibliothek neu laden (nicht live)
        tui.background(self.p.music.create_playlist, name, vids, done=done)
