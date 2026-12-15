"""Kronen sichtbar: Vitrine im Profil und die zwei Wochen-DJs auf der Startseite (wie ui/Crowns.kt am Handy)."""
import urllib.parse

from gi.repository import GLib, Gtk

import localmusic
import tui
from tui import label, hbox, vbox

# Rubriken wie auf dem Server (crowns.go)
CATS = (("h", "󰔛", "hörzeit"), ("rep", "󰑖", "wiederholungen"), ("n", "󰝚", "titel"), ("ar", "󰠃", "künstler·innen"),
        ("art", "󰋑", "lieblingskünstler"), ("sk", "󰒭", "durchhörer"), ("dv", "󰓫", "vielfalt"), ("nw", "󰍉", "entdecker"),
        ("sn", "󰈸", "serie"))

CSS = """
button.cv-tile, button.dj-card { border-radius: 12px; box-shadow: none; color: @foreground; min-height: 0; }
button.cv-tile { padding: 8px 4px; background-image: linear-gradient(alpha(@primary, 0.05), alpha(@primary, 0.03));
    border: 1px solid alpha(@primary, 0.15); }
button.cv-tile.won { background-image: linear-gradient(alpha(@primary, 0.34), alpha(@primary, 0.08)); border-color: alpha(@primary, 0.6); }
button.cv-tile.sel { border: 2px solid @primary; }
.cv-icon { font-size: 24px; color: alpha(@foreground, 0.25); }
.won .cv-icon, .won .cv-n { color: @primary; }
.cv-n { font-weight: bold; color: alpha(@foreground, 0.4); }
.cv-name { font-size: 10px; }
button.dj-card { padding: 12px; border: 1px solid alpha(@primary, 0.6); border-radius: 16px;
    background-image: linear-gradient(135deg, alpha(@primary, 0.25), alpha(@primary, 0.06)); }
button.dj-card.first { background-image: linear-gradient(135deg, alpha(@primary, 0.45), alpha(@primary, 0.06)); }
button.dj-card:hover, button.cv-tile:hover { border-color: @primary; }
.dj-kind { color: @primary; font-size: 10px; font-weight: bold; }
.dj-name { font-size: 18px; font-weight: bold; }
"""


def vitrine(account, cr, name=None):
    """Ein Feld je Rubrik; gewonnene leuchten, Klick zeigt die Wochen. name: Vitrine einer Freund·in."""
    box = vbox(spacing=6)
    box.set_margin_top(10)
    box.append(label(f"󰆥  {'vitrine' if name is None else 'vitrine von ' + name} · {int((cr or {}).get('total') or 0)} kronen", "accent"))
    if account is None or not account.on:
        box.append(label("kronen gibt es mit konto (einstellungen → konto).", "dim", wrap=True))
        return box
    if cr is None:
        box.append(label("wird geladen …", "dim"))
        return box
    weeks = cr.get("weeks") or []
    grid = Gtk.Grid(row_spacing=6, column_spacing=6, column_homogeneous=True)
    info = label("", "dim", wrap=True, xalign=0)
    info.set_visible(False)
    tiles = []
    for i, (key, glyph, title) in enumerate(CATS):
        won = [w.get("period", "") for w in weeks if key in (w.get("cats") or [])]
        b = Gtk.Button(focus_on_click=False, child=vbox(label(glyph, "cv-icon", xalign=0.5),
                                                        label(f"󰆥 {len(won)}" if won else "–", "cv-n", xalign=0.5),
                                                        label(title, "cv-name", xalign=0.5, ellipsize=True), spacing=2))
        b.add_css_class("cv-tile")
        if won:
            b.add_css_class("won")

        def pick(btn, won=won):
            on = not btn.has_css_class("sel")
            for t in tiles:
                t.remove_css_class("sel")
            if on:
                btn.add_css_class("sel")
                info.set_label("gewonnen: " + " · ".join(f"kw {p.split('W')[-1]}/{p[:4]}" for p in won) if won
                               else "noch keine – wer eine woche lang hier vorn liegt, holt sie.")
            info.set_visible(on)
        b.connect("clicked", pick)
        tiles.append(b)
        grid.attach(b, i % 3, i // 3, 1, 1)
    box.append(grid)
    box.append(info)
    box.append(label("jede woche eine krone je rubrik für die beste person, ausgewertet montags. die meisten kronen machen dich zum wochen-dj.",
                     "dim", wrap=True, xalign=0))
    return box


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


def dj_cards(win, box):
    """Die zwei Wochen-DJs in box bauen. Ohne Konto oder mit älterem Server bleibt box leer."""
    tui.clear(box)
    p = win.p
    ac = getattr(p, "account", None)
    dj = getattr(ac, "dj", None) if ac is not None and ac.on else None
    picks = [(kind, dj[key]) for key, kind in (("total", "dj aller zeiten"), ("week", "dj der woche")) if dj and dj.get(key)]
    box.set_visible(bool(picks))
    if not picks:
        return
    friends = list(getattr(getattr(p, "friends", None), "friends", None) or [])
    box.append(label("󰆥  wochen-djs", "accent", xalign=0))
    row = Gtk.Box(spacing=8, homogeneous=True)
    mine = [pk for _k, pk in picks if str(pk.get("name", "")).lower() == ac.name.lower()]
    for i, (kind, pk) in enumerate(picks):
        name = pk.get("name", "?")
        tracks = dj_tracks(pk, friends)
        title = (pk.get("set") or {}).get("title") or ("top-titel" if tracks else "noch kein set")
        card = vbox(label(kind, "dj-kind"), label("du" if pk in mine else name, "dj-name", ellipsize=True),
                    label(f"󰆥 {pk.get('crowns', 0)}" + (" diese woche" if kind == "dj der woche" else " kronen"), "dim"),
                    label(f"󰐊 {title}", *(() if tracks else ("dim",)), ellipsize=True), spacing=3)
        b = Gtk.Button(child=card, focus_on_click=False)
        b.add_css_class("dj-card")
        if i == 0:
            b.add_css_class("first")

        def play(_b, tracks=tracks, name=name):
            if tracks:
                p.play_tracks([dict(t) for t in tracks], src=("freunde", name))
            else:
                win.say(f"{name} hat noch kein set")
        b.connect("clicked", play)
        row.append(b)
    box.append(row)
    if mine:
        seen, now = set(), []
        for t in p.queue[max(0, p.index):]:
            v = t.get("videoId")
            if v and v not in seen and not localmusic.is_local(v) and len(now) < 40:
                seen.add(v)
                now.append(t)
        b = tui.Button(f"󰲸 warteschlange als mein set ({len(now)})", lambda: save(win, f"set von {ac.name}", now))
        b.set_sensitive(bool(now))
        line = hbox(b, spacing=8)
        if any(pk.get("set") for pk in mine):
            line.append(tui.Button("set entfernen", lambda: save(win, "", [])))
        box.append(line)


def save(win, title, tracks):
    ac = win.p.account
    body = {"title": title, "tracks": [{"id": t["videoId"], "t": t.get("title") or "", "a": t.get("artist") or ""} for t in tracks]}

    def done(res):
        if isinstance(res, Exception):
            win.say(f"set: {res}", error=True)
        else:
            win.say("󰆥 dein dj-set steht" if tracks else "set entfernt")
    tui.background(ac.put_dj, body, done=done)
