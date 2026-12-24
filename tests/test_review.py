# -*- coding: utf-8 -*-
"""The listening window: loads two tracks, shows red places, plays one on hover, Fix / Ignore, keys, zoom."""
import os, sys, subprocess, tempfile, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:
    import gui
    root = gui.TkinterDnD.Tk() if getattr(gui, "TkinterDnD", None) else gui.tk.Tk()
except Exception as e:
    print("review test skipped:", e); sys.exit(0)
import core, review

def main():
    ff = core.find_ffmpeg()
    if not ff:
        print("review test skipped: no ffmpeg"); return
    d = tempfile.mkdtemp()
    files = []
    for i, f in enumerate((440, 660)):
        p = os.path.join(d, "t%d.m4a" % i)
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=%d:d=12" % f, "-ac", "2", "-c:a", "aac", p], check=True)
        files.append(p)
    verdict = os.path.join(d, "v.json")
    rv = {"name": "Test video", "sources": [(files[0], 0), (files[1], 0)], "verdict": verdict,
          "zones": [{"kind": "low", "src": 1, "text": "a", "pc": [2.0, 3.0], "mic": [2.5, 3.5]},
                    {"kind": "double", "src": 2, "text": "b", "pc": [8.0, 9.0], "mic": [8.0, 9.0]}]}
    app = gui.App(root)
    root.update()
    w = review.ReviewWindow(app, rv, [(1.0, "x")])
    t0 = time.time()
    while w.loading and time.time() - t0 < 20:
        root.update(); time.sleep(0.05)
    assert not w.loading, "overview did not load"
    assert abs(w.total - 12.0) < 0.3, w.total
    w.win.update()
    # hover over the first zone of track 1 -> plays once, then Fix / Ignore appear
    _, _, x0, x1, ph, rows = w.layout()
    x = int(w.tx(2.5)); y = rows[0] + ph // 2
    class E: pass
    e = E(); e.x, e.y = x, y
    w.on_motion(e)
    assert w.hover and w.hover[0] == "zone" and w.hover[2]["id"] == 0
    time.sleep(0.5); root.update()
    assert not w.playing, "hovering must not play"
    e.state = 0
    w.on_down(e)
    assert w.playing and w.zone_play is not None
    t0 = time.time()
    while w.cur is None and time.time() - t0 < 10:
        root.update(); time.sleep(0.03)
    assert w.cur is not None and w.cur["id"] == 0, "zone was not played"
    w.verdict("fix")
    assert w.zones[0]["state"] == "fix" and w.cur is None
    # keys: in / out / zoom / track toggle / play-stop
    def key(ch, ks=""):
        ev = E(); ev.char, ev.keysym = ch, ks or ch
        w.on_key(ev)
    w.pos = 4.0; key("i"); w.pos = 6.0; key("o")
    assert w.mark_in == 4.0 and w.mark_out == 6.0
    span = w.v1 - w.v0
    key("+"); assert (w.v1 - w.v0) < span
    key("-"); assert abs((w.v1 - w.v0) - span) < 1e-6
    # Alt + wheel zooms around the cursor, the wheel moves, the list opens inside the window
    e2 = E(); e2.x, e2.y, e2.state = int(w.tx(5.0)), rows[0] + 10, review.ALT_MASK
    before = w.v1 - w.v0
    w.wheel(1, e2); assert (w.v1 - w.v0) < before
    w.wheel(-1, e2); assert abs((w.v1 - w.v0) - before) < 1e-6
    w.toggle_list(); assert w.list_open; w.win.update(); w.toggle_list()
    w.set_pos(999); assert w.pos <= w.v1
    key("2"); assert w.active == [True, True]
    key(" ", "space")
    t0 = time.time()
    while time.time() - t0 < 1.0:
        root.update(); time.sleep(0.03)
    assert w.playing and 3.9 < w.pos < 6.1, (w.playing, w.pos)
    key(" ", "space"); assert not w.playing
    w.close()
    saved = json.load(open(verdict))
    assert saved and saved[0]["verdict"] == "fix", saved
    print("REVIEW OK")

try:
    main()
except Exception:
    import traceback
    tb = traceback.format_exc()
    print("::error::" + tb.replace("\n", "%0A"))
    raise
finally:
    try: root.destroy()
    except Exception: pass
