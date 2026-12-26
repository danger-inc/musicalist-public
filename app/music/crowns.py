"""Kronen sichtbar: Vitrine im Profil und die zwei Wochen-DJs auf der Startseite (wie ui/Crowns.kt am Handy)."""
from gi.repository import Gtk

import localmusic
import tui
from tui import label, hbox, vbox

# Rubriken wie auf dem Server (crowns.go)
CATS = (("h", "󰔛", "hörzeit"), ("rep", "󰑖", "wiederholungen"), ("n", "󰝚", "titel"), ("ar", "󰠃", "künstler·innen"),
        ("art", "󰋑", "lieblingskünstler"), ("sk", "󰒭", "durchhörer"), ("dv", "󰓫", "vielfalt"), ("nw", "󰍉", "entdecker"),
        ("sn", "󰈸", "serie"))

CSS = """
button.cv-tile { background: alpha(@foreground, 0.04); border: 1px solid transparent; border-radius: 6px; box-shadow: none; padding: 9px 11px; min-height: 40px; min-width: 0; color: @foreground; }
button.cv-tile:hover, button.cv-tile.sel { border-color: @primary; }
window.mus .cv-icon { font-size: 20px; color: alpha(@foreground, 0.3); }
window.mus .won .cv-icon { color: @tertiary; }
"""


def vitrine(account, cr, name=None, sort=None):
    """Kronen-Vitrine: ein Feld je Rubrik; gewonnene leuchten, Klick zeigt die Wochen. name: Vitrine einer Freund·in."""
    from parts import Sec
    total = int((cr or {}).get("total") or 0)
    sec = Sec("kronen-vitrine", note=f"{total} insgesamt" if total else "")
    if account is None or not account.on:
        sec.body.append(label("kronen gibt es mit konto (einstellungen → konto & geräte).", "m", wrap=True))
        return sec
    if cr is None:
        sec.body.append(label("wird geladen …", "m"))
        return sec
    weeks = cr.get("weeks") or []
    flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=9, row_spacing=9, min_children_per_line=2, max_children_per_line=5)
    flow.add_css_class("opts")
    info = label("", "m", "sm", wrap=True)
    info.set_visible(False)
    tiles = []

    def tile(title, n, text, tip):
        lb = label(title, "m", "sm", ellipsize=True)
        lb.set_max_width_chars(1)
        b = Gtk.Button(focus_on_click=False, child=hbox(label("󰆥", "cv-icon"), vbox(label(n, "h"), lb, spacing=0, hexpand=True), spacing=9), tooltip_text=tip)
        b.add_css_class("cv-tile")
        b.set_size_request(140, -1)
        if n not in ("0×", "–"):
            b.add_css_class("won")

        def pick(btn):
            on = not btn.has_css_class("sel")
            for t in tiles:
                t.remove_css_class("sel")
            if on:
                btn.add_css_class("sel")
                info.set_label(text)
            info.set_visible(on)
        b.connect("clicked", pick)
        tiles.append(b)
        flow.append(Gtk.FlowBoxChild(child=b, focusable=False))
    for key, _glyph, title in CATS:
        won = [w.get("period", "") for w in weeks if key in (w.get("cats") or [])]
        tile(title, f"{len(won)}×", "gewonnen: " + " · ".join(f"kw {p.split('W')[-1]}/{p[:4]}" for p in won) if won else "noch keine. wer eine woche lang hier vorn liegt, holt sie.", title)
    wk = (getattr(account, "dj", None) or {}).get("week") or {}
    is_dj = str(wk.get("name") or "").lower() == str(name or account.name).lower() and bool(wk)
    tile("wochen-dj", "jetzt" if is_dj else "–", "jede woche eine krone je rubrik für die beste person, ausgewertet montags. die meisten kronen machen dich zum wochen-dj.", "wochen-dj")
    sec.body.append(flow)
    sec.body.append(info)
    return sec


def dj_tracks(pick, friends):
    """Titel des Sets; ohne eigenes Set die Top-Titel, die die Person ohnehin mit mir teilt."""
    def of(rows, key):
        return [{"videoId": r[key], "title": r.get("t") or "?", "artist": r.get("a") or "", "duration": 0, "album": "",
                 "thumb": f"https://i.ytimg.com/vi/{r[key]}/hqdefault.jpg"}
                for r in rows or [] if len(str(r.get(key) or "")) == 11]
    out = of((pick.get("set") or {}).get("tracks"), "id")
    if out:
        return out
    name = str(pick.get("name") or "").lower()
    f = next((x for x in friends if str(x.get("name") or "").lower() == name), None)
    return of((((f or {}).get("prof") or {}).get("pf") or {}).get("trk"), "i")


def dj_rows(win):
    """Die Wochen-DJs als Zeilen für die Startseite: Klick spielt das Set. Ohne Konto oder mit älterem Server leer."""
    from parts import Pic, btn, item
    p = win.p
    ac = getattr(p, "account", None)
    dj = getattr(ac, "dj", None) if ac is not None and ac.on else None
    friends = list(getattr(getattr(p, "friends", None), "friends", None) or [])
    out = []
    for key, kind in (("week", "wochen-dj"), ("total", "dj aller zeiten")):
        pk = (dj or {}).get(key)
        if not pk:
            continue
        name = str(pk.get("name") or "?")
        me = name.lower() == ac.name.lower()
        tracks = dj_tracks(pk, friends)

        def play(tracks=tracks, name=name):
            if tracks:
                p.play_tracks([dict(t) for t in tracks], src=("freunde", name))
            else:
                win.say(f"{name} hat noch kein set")
        n = pk.get("crowns", 0)
        acts = [btn("󰐊", play, tip="set abspielen")]
        if me:
            edit = btn("󰏫", None, "q", tip="mein set")
            edit.connect("clicked", lambda b, has=bool(pk.get("set")): set_menu(win, b, has))
            acts.insert(0, edit)
        out.append(item(Pic(40, tracks[0]["thumb"] if tracks else None, "󰆥"), f"{kind} · {'du' if me else name}",
                        f"{len(tracks)} titel · {n} {'krone' if n == 1 else 'kronen'}" if tracks else f"noch kein set · {n} kronen", fn=play, acts=acts, height=52,
                        tip=(pk.get("set") or {}).get("title")))
    return out


def set_menu(win, anchor, has):
    p, seen, now = win.p, set(), []
    for t in p.queue[max(0, p.index):]:
        v = t.get("videoId")
        if v and v not in seen and not localmusic.is_local(v) and len(now) < 40:
            seen.add(v)
            now.append(t)
    pop = win.songs._popover(anchor)
    box = vbox(label("mein dj-set", "kp-head"), spacing=1)
    pop.set_child(box)
    if now:
        win.songs._item(box, pop, "󰲸", f"warteschlange als set ({len(now)})", lambda: save(win, f"set von {p.account.name}", now))
    if has:
        win.songs._item(box, pop, "✕", "set entfernen", lambda: save(win, "", []), danger=True)
    if not now and not has:
        box.append(label("leg erst titel in die warteschlange", "kp-empty"))
    pop.popup()


def save(win, title, tracks):
    ac = win.p.account
    body = {"title": title, "tracks": [{"id": t["videoId"], "t": t.get("title") or "", "a": t.get("artist") or ""} for t in tracks]}

    def done(res):
        if isinstance(res, Exception):
            win.say(f"set: {res}", error=True)
        else:
            win.say("󰆥 dein dj-set steht" if tracks else "set entfernt")
    tui.background(ac.put_dj, body, done=done)
