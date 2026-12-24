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
    rv = {"name": "Test video", "sources": [(files[0], 0), (files[1], 0)], "verdict": verdict, "files": [],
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
    assert w.cur is not None and w.cur[0]["id"] == 0 and w.cur[1] == 0, "zone was not played"
    assert w.sel and w.sel[0] == "zone"                           # stays highlighted
    w.verdict("fix")
    assert w.zones[0]["st"] == ["fix", "new"] and w.cur is None, w.zones[0]["st"]
    class K: pass
    def ctrl(ks):
        ev = K(); ev.char, ev.keysym, ev.state = "", ks, review.CTRL_MASK; w.on_key(ev)
    ctrl("z"); assert w.zones[0]["st"] == ["new", "new"], w.zones[0]["st"]       # undo
    ctrl("y"); assert w.zones[0]["st"] == ["fix", "new"], w.zones[0]["st"]       # redo
    # a place from the list: unchecked -> played and selected, checked -> shown in green
    w.jump(w.zones[1], 0); assert w.sel and w.sel[2]["id"] == 1 and w.playing
    w.finish(natural=False); w.verdict("ignore")
    w.jump(w.zones[1], 0); assert w.flash and not w.playing
    w.on_down(e); assert w.flash is None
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
    w.toggle_list(); assert w.list_open; w.win.update(); w.set_tab(1); w.win.update(); w.toggle_list()
    # own mark from in-out, removed by a right click
    n0 = len(w.zones); w.active = [False, True]; w.pos = 4.0; key("i"); w.pos = 6.0; key("o")
    assert w.mark_track == 1, w.mark_track                       # the mark goes to the track that is listened to
    e3 = E(); e3.x, e3.y = int(w.tx(5.0)), rows[1] + 10; e3.state = 0
    w.on_right(e3)                                               # right click on the field -> own (orange) place
    assert len(w.zones) == n0 + 1 and w.zones[-1]["st"] == ["none", "user"] and w.mark_in is None
    w.on_right(e3); assert len(w.zones) == n0                      # right click on it again takes it away
    w.pos = 4.0; key("i"); w.pos = 6.0; key("o")
    # the in / out lines can be dragged
    w.mark_track = 1; e5 = E(); e5.x, e5.y, e5.state = int(w.tx(6.0)), rows[1] + 20, 0
    assert w.near_mark(e5.x, e5.y) == "out"; w.on_down(e5); assert w.drag_mark == "out"
    e5.x = int(w.tx(7.0)); w.on_drag(e5); w.on_up(e5); assert 6.8 < w.mark_out < 7.2, w.mark_out
    ctrl("z"); assert abs(w.mark_out - 6.0) < 1e-6
    w.on_right(e3)
    w.rv["report"] = os.path.join(d, "r.txt"); open(w.rv["report"], "w").write("x")
    w.make_report()
    import zipfile; zs = [f for f in os.listdir(d) if f.endswith(".zip")]; assert zs, os.listdir(d)
    assert "r.txt" in zipfile.ZipFile(os.path.join(d, zs[0])).namelist()
    # a single click while playing moves the playing place (the clock must not overwrite the click)
    w.active = [True, False]; w.mark_in = w.mark_out = None; w.pos = 1.0; w.play(1.0)
    for _ in range(5): root.update(); time.sleep(0.05)
    e4 = E(); e4.x, e4.y, e4.state = int(w.tx(8.0)), rows[0] + ph // 2 - 40, 0
    if w.zone_at(e4.x, e4.y): e4.y = rows[0] + 5
    w.on_down(e4); root.update(); time.sleep(0.1); root.update(); w.on_up(e4)
    for _ in range(3): root.update(); time.sleep(0.05)
    assert 7.9 < w.pos < 8.8, w.pos
    w.finish(natural=False); w.pos = 4.0; key("i"); w.pos = 6.0; key("o")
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
    assert saved and saved[0]["verdict"] == "fix" and saved[0]["track"] == 1, saved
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
