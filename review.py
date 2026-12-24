# -*- coding: utf-8 -*-
"""The listening window: two waveforms (PC / mic), the doubtful places in red, play / in / out / zoom.

Opened after a repair (developer mode).  Click a red place to hear it once, then press fix or ignore.
Keys: space = play/stop, I = in, O = out, + / - = zoom, 1 / 2 = switch a track on/off.
Mouse: wheel = move along the tracks, Alt + wheel = zoom, Ctrl + wheel = move faster."""
import io
import json
import os
import tempfile
import threading
import time
import tkinter as tk
import wave

import numpy as np

import core

try:                      # playback is Windows only (no extra libraries needed)
    import winsound
except Exception:         # pragma: no cover
    winsound = None

OV_RATE = 8000            # sample rate of the overview used to draw the waveforms
CHUNK = 20.0              # seconds decoded at once while playing
ALT_MASK = 0x20000 | 0x8  # Windows: Alt = 0x20000, X11: Mod1 = 0x8
CTRL_MASK = 0x4


def fmt(t):
    return "%d:%04.1f" % (int(t) // 60, t - 60 * (int(t) // 60))


class ReviewWindow:
    def __init__(self, app, review, events=None):
        self.app, self.rv = app, review
        self.t, self.k = app.t, app.k
        self.ff = app.ffmpeg
        self.col = dict(bg="#131313", panel="#363636", green="#55D900", white="#FFFFFF", gray="#9A9A9A",
                        red="#FF3B3B", blue="#4D8DFF", hot_red="#7A3333", hot_blue="#2F4C85", side="#222222", orange="#FFA94D", hot_orange="#7A5A2A", hot_green="#2F6B22", dead="#262626")
        self.events = events or []
        self.src = review.get("sources") or []
        self.zones = [dict(z, st=["new", "new"], id=i) for i, z in enumerate(review.get("zones") or [])]
        self.next_id = len(self.zones)
        self.list_tab = 0
        self.drag_list = False
        self.ov = [None, None]                     # overview samples per track
        self.dur = [0.0, 0.0]
        self.active = [True, False]
        self.pos = 0.0
        self.mark_in = self.mark_out = None
        self.mark_track = 0                         # the in-out field lives on one track
        self.last_track = 0
        self.dim = None
        self.sel = None                            # the place that was clicked stays highlighted
        self.flash = None                          # (zone, track) shown in green after a click in the list
        self.undo, self.redo = [], []
        self.drag_mark = None
        self.end_noted = set()
        self.v0, self.v1 = 0.0, 1.0
        self.total = 1.0
        self.playing = False
        self.pl_loop = False
        self.cur = None                            # (zone, track) just listened to (waits for fix / ignore)
        self.hover = None                          # ("zone", track, zone) or ("band",)
        self.zone_play = None
        self.loading = True
        self.hits = []
        self.drag = False
        self.list_open = False
        self.list_off = 0
        self.err = ""
        self.tmp = []                              # temporary wav files of the playback

        k = self.k
        self.win = tk.Toplevel(app.root)
        self.win.title(self.t["rv_title"])
        self.win.configure(bg=self.col["bg"])
        self.win.geometry("%dx%d+%d+%d" % (int(1000 * k), int(600 * k), app.root.winfo_x() + int(30 * k),
                                           app.root.winfo_y() + int(30 * k)))
        self.win.minsize(int(960 * k), int(520 * k))
        self.cv = tk.Canvas(self.win, bg=self.col["bg"], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.focus_set()
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<Button-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_up)
        self.cv.bind("<Motion>", self.on_motion)
        self.cv.bind("<Button-3>", self.on_right)
        self.cv.bind("<Leave>", lambda e: self.set_hover(None))
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Button-4>", lambda e: self.wheel(1, e))
        self.cv.bind("<Button-5>", lambda e: self.wheel(-1, e))
        self.win.bind("<Key>", self.on_key)
        for alt in ("<KeyPress-Alt_L>", "<KeyPress-Alt_R>", "<KeyRelease-Alt_L>", "<KeyRelease-Alt_R>"):
            self.win.bind(alt, lambda e: "break")     # a lone Alt must not steal the focus
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self.load, daemon=True).start()
        self.win.after(100, self.wait_load)
        self.win.after(40, self.tick)

    # ------------------------------------------------------------ loading
    def load(self):
        for i, s in enumerate(self.src):
            if not s:
                continue
            try:
                a = core.decode_pcm(self.ff, s[0], s[1], rate=OV_RATE, ch=1)[:, 0]
            except Exception:
                a = np.zeros(0, dtype=np.int16)
            self.ov[i] = a
            self.dur[i] = len(a) / OV_RATE

    def wait_load(self):
        if any(self.src[i] and self.ov[i] is None for i in range(len(self.src))):
            self.win.after(150, self.wait_load)
            return
        self.loading = False
        self.total = max(max(self.dur), 1.0)
        self.v0, self.v1 = 0.0, self.total
        if not self.src[0] and self.src[1]:
            self.active = [False, True]
        self.redraw()

    # ------------------------------------------------------------ geometry
    def size(self):
        return max(self.cv.winfo_width(), 200), max(self.cv.winfo_height(), 200)

    def layout(self):
        k = self.k
        w, h = self.size()
        x0, x1 = int(72 * k), w - int(24 * k)
        ph = int(max(90, (h - 250 * k) / 2))
        rows = [int(96 * k) + i * (ph + int(46 * k)) for i in range(2)]
        return w, h, x0, x1, ph, rows

    def tx(self, t):
        _, _, x0, x1, _, _ = self.layout()
        return x0 + (t - self.v0) / max(1e-6, self.v1 - self.v0) * (x1 - x0)

    def xt(self, x):
        _, _, x0, x1, _, _ = self.layout()
        return self.v0 + (x - x0) / max(1, x1 - x0) * (self.v1 - self.v0)

    # ------------------------------------------------------------ drawing
    def redraw(self):
        c, col, k, t = self.cv, self.col, self.k, self.t
        c.delete("all")
        self.hits = []
        w, h, x0, x1, ph, rows = self.layout()
        f_big, f_med = self.app.f_big, self.app.f_med
        c.create_text(int(24 * k), int(34 * k), text=self.rv.get("name", ""), fill=col["white"], font=f_big, anchor="w")
        if self.loading:
            c.create_text(w // 2, h // 2, text=t["rv_loading"], fill=col["gray"], font=f_med)
            return
        for i in range(2):
            top = rows[i]
            c.create_text(x0 + int(8 * k), top - int(18 * k), text=t["rv_track"].format(n=i + 1), fill=col["white"],
                          font=f_med, anchor="w")
            self.round(x0, top, x1, top + ph, int(14 * k), col["panel"])
            sq = int(22 * k)
            cy = top + ph // 2
            on = self.active[i] and bool(self.src[i])
            self.round(int(28 * k), cy - sq // 2, int(28 * k) + sq, cy + sq // 2, int(6 * k),
                       col["green"] if on else col["panel"])
            self.hits.append((int(28 * k) - 6, cy - sq // 2 - 6, int(28 * k) + sq + 6, cy + sq // 2 + 6,
                              lambda i=i: self.toggle_track(i)))
            if self.src[i] and self.dur[i] < self.v1:                  # a track shorter than the other one
                xs = max(x0, self.tx(self.dur[i]))
                if xs < x1:
                    c.create_rectangle(xs, top, x1, top + ph, fill=col["dead"], outline="")
                    c.create_text((xs + x1) / 2, top + ph / 2, text=t["rv_end"].format(t=fmt(self.dur[i])),
                                  fill=col["gray"], font=self.app.f_tiny)
            self.draw_hot(i, x0, x1, top, ph)                      # translucent colour under the waveform
            if self.src[i]:
                self.draw_wave(i, x0, x1, top, ph, on)
        self.draw_zone_lines(x0, x1, rows, ph)
        self.draw_marks(x0, x1, rows, ph)
        self.draw_head()
        self.draw_buttons(w, h)
        if self.err:
            c.create_text(w // 2, h - int(14 * k), text=self.err[:140], fill=col["red"], font=self.app.f_tiny)
        elif getattr(self, "note", ""):
            c.create_text(w // 2, h - int(14 * k), text=self.note[:160], fill=col["green"], font=self.app.f_tiny)
        if self.list_open:
            self.draw_list(w, h)

    def round(self, x1, y1, x2, y2, r, fill):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
               x1, y1 + r, x1, y1]
        self.cv.create_polygon(pts, smooth=True, fill=fill, outline="")

    def draw_wave(self, i, x0, x1, top, ph, on):
        a = self.ov[i]
        if a is None or len(a) == 0:
            return
        k = self.k
        step = max(3, int(4 * k))
        s0, s1 = int(self.v0 * OV_RATE), int(self.v1 * OV_RATE)
        s0, s1 = max(0, s0), min(len(a), max(s0 + 1, s1))
        cols = list(range(x0 + 4, x1 - 2, step))
        n = len(cols)
        edges = np.linspace(s0, s1, n + 1).astype(int)
        mid = top + ph / 2
        colr = self.col["green"] if on else self.col["white"]
        seg = np.abs(a[s0:s1].astype(np.float32))
        if len(seg) == 0:
            return
        rel = edges - s0
        idx = np.minimum(rel[:-1], len(seg) - 1)
        ends = np.maximum(rel[1:], idx + 1)
        scale = (ph * 0.46) / 12000.0
        for j in range(n):                       # peak of every bucket (a few hundred of them)
            blk = seg[idx[j]:ends[j]]
            pk = float(blk.max()) if len(blk) else 0.0
            hh = min(ph * 0.46, max(1.0, pk * scale))
            xc = cols[j] + step // 2                 # the bar stands in the middle of the time it shows
            self.cv.create_line(xc, mid - hh, xc, mid + hh, fill=colr, width=max(2, int(2 * k)))

    def shown(self, z, i):
        """Is the place `z` still marked (red / orange) on track i?"""
        return bool(self.src[i]) and z["st"][i] in ("new", "user")

    def draw_hot(self, i, x0, x1, top, ph):
        """Hovered / just-heard red place and the hovered in-out field (under the waveform)."""
        for z in self.zones:
            if not self.shown(z, i):
                continue
            hot = self.hover and self.hover[0] == "zone" and self.hover[1] == i and self.hover[2]["id"] == z["id"]
            hot = hot or (self.sel and self.sel[0] == "zone" and self.sel[1] == i and self.sel[2]["id"] == z["id"])
            if hot or z["kind"] == "user" or (self.zone_play is not None and self.zone_play["id"] == z["id"] and self.zone_track == i):
                a, b = z["pc" if i == 0 else "mic"]
                if b >= self.v0 and a <= self.v1:
                    self.cv.create_rectangle(max(x0, self.tx(a)), top, min(x1, self.tx(b)), top + ph,
                                             fill=self.col["hot_orange"] if z["kind"] == "user" else self.col["hot_red"],
                                             outline="")
        if self.flash and self.flash[1] == i:
            z = self.flash[0]
            a, b = z["pc" if i == 0 else "mic"]
            self.cv.create_rectangle(max(x0, self.tx(a)), top, min(x1, self.tx(b)), top + ph,
                                     fill=self.col["hot_green"], outline="")
        if ((self.hover and self.hover[0] == "band") or (self.sel and self.sel[0] == "band")) and self.band() \
                and i == self.mark_track:
            xa, xb = self.band()
            self.cv.create_rectangle(max(x0, xa), top, min(x1, xb), top + ph, fill=self.col["hot_blue"], outline="")

    def band(self):
        a, b = self.mark_in, self.mark_out
        if a is None or b is None or b <= a:
            return None
        return self.tx(a), self.tx(b)

    def draw_zone_lines(self, x0, x1, rows, ph):
        for z in self.zones:
            for i in range(2):
                if not self.shown(z, i):
                    continue
                a, b = z["pc" if i == 0 else "mic"]
                if b < self.v0 or a > self.v1:
                    continue
                for xx in (max(x0, self.tx(a)), min(x1, self.tx(b))):
                    self.cv.create_line(xx, rows[i], xx, rows[i] + ph, fill=self.col["orange"] if z["kind"] == "user" else self.col["red"],
                                        width=max(1, int(self.k)))

    def draw_marks(self, x0, x1, rows, ph):
        y0, y1 = rows[self.mark_track], rows[self.mark_track] + ph
        for v, name in ((self.mark_in, "in"), (self.mark_out, "out")):
            if v is not None and self.v0 <= v <= self.v1:
                x = self.tx(v)
                self.cv.create_line(x, y0 - 4, x, y1 + 4, fill=self.col["blue"], width=2)
                self.cv.create_text(x + 4, y0 - 8, text=name, fill=self.col["blue"], font=self.app.f_tiny, anchor="w")

    def draw_head(self):
        self.cv.delete("head")
        if not (self.v0 <= self.pos <= self.v1):
            return
        _, _, x0, x1, ph, rows = self.layout()
        k = self.k
        x = self.tx(self.pos)
        y0, y1 = rows[0] - int(14 * k), rows[1] + ph + int(14 * k)
        wcol = self.col["white"]
        self.cv.create_line(x, y0, x, y1, fill=wcol, width=max(2, int(3 * k)), tags="head")
        # the little triangles; an outline of the same colour so that no edge pixel is lost
        for yy, d in ((y0, 1), (y1, -1)):
            self.cv.create_polygon(x - 7 * k, yy, x + 7 * k, yy, x, yy + d * 9 * k, fill=wcol, outline=wcol,
                                   tags="head")

    def pill(self, x1, y1, x2, y2, label, fn, fill=None, color=None, font=None):
        self.round(x1, y1, x2, y2, int((y2 - y1) / 2), fill or self.col["panel"])
        if label:                                       # one font for every button label
            self.cv.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label, fill=color or self.col["white"],
                                font=font or self.app.f_med)
        if fn:
            self.hits.append((x1, y1, x2, y2, fn))

    def draw_buttons(self, w, h):
        k = self.k
        cy = h - int(48 * k)
        bw, bh, gap = int(84 * k), int(46 * k), int(12 * k)      # all the buttons are the same size
        y1, y2 = cy - bh // 2, cy + bh // 2
        play_w = int(120 * k)
        total = 4 * bw + play_w + 4 * gap
        x = (w - total) // 2
        self.pill(x, y1, x + bw, y2, "in", self.set_in)
        x += bw + gap
        self.pill(x, y1, x + bw, y2, "out", self.set_out)
        x += bw + gap
        self.pill(x, y1, x + play_w, y2, "", self.toggle_play, fill=self.col["green"])
        px, s = x + play_w / 2, 7 * k                # the icon is drawn, so that both look the same size
        if self.playing:
            self.cv.create_rectangle(px - s, cy - s, px + s, cy + s, fill=self.col["bg"], outline=self.col["bg"])
        else:
            self.cv.create_polygon(px - s * 0.8, cy - s * 1.1, px - s * 0.8, cy + s * 1.1, px + s * 1.1, cy,
                                   fill=self.col["bg"], outline=self.col["bg"])
        x += play_w + gap
        self.pill(x, y1, x + bw, y2, "+", lambda: self.zoom(2.0))
        x += bw + gap
        self.pill(x, y1, x + bw, y2, "–", lambda: self.zoom(0.5))
        # left: fix / ignore (always there; they work when a place has just been listened to)
        lx = int(28 * k)
        ready = self.cur is not None
        if ready:
            txt = self.t["rv_track"].format(n=self.cur[1] + 1) + ": " + self.cur[0]["text"][:80]
        else:
            n_new = sum(1 for z in self.zones for i in range(2) if self.src[i] and z["st"][i] == "new")
            txt = self.t["rv_hint"].format(n=n_new) if n_new else ""
        if txt:
            self.cv.create_text(lx, cy - int(36 * k), anchor="w", fill=self.col["gray"], font=self.app.f_tiny, text=txt)
        self.pill(lx, y1, lx + bw, y2, "fix", (lambda: self.verdict("fix")) if ready else None,
                  fill=self.col["green"] if ready else self.col["panel"],
                  color=self.col["bg"] if ready else self.col["gray"])
        self.pill(lx + bw + gap, y1, lx + 2 * bw + gap, y2, "ignore", (lambda: self.verdict("ignore")) if ready else None,
                  color=self.col["white"] if ready else self.col["gray"])
        # right: report and list
        self.pill(w - int(28 * k) - bw, y1, w - int(28 * k), y2, self.t["rv_list"], self.toggle_list)
        self.pill(w - int(28 * k) - 2 * bw - gap, y1, w - int(28 * k) - bw - gap, y2, self.t["rv_report"], self.make_report)

    # ------------------------------------------------------------ the list of places (a panel on the right)
    def list_lines(self, i):
        out = []
        for z in self.zones:
            if z["st"][i] == "none" or (z.get("only") is not None and i not in z["only"]) or not self.src[i]:
                continue
            tm = z["pc" if i == 0 else "mic"]
            st = {"fix": "fix", "ignore": "ignore", "user": self.t["rv_own"]}.get(z["st"][i], "")
            out.append((z, i, "%s %s" % (self.t["rv_track"].format(n=i + 1), fmt(tm[0] + 0.5)), z["text"], st))
        out.sort(key=lambda x: (x[0]["pc" if i == 0 else "mic"][0]))
        return out

    def draw_dim(self, w, h):
        """A solid half-transparent black layer over the whole window."""
        try:
            if not self.dim or self.dim[0] != (w, h):
                import base64
                import struct
                import zlib
                raw = b"\x00" + bytes([0, 0, 0, 150])
                def chunk(t, d):
                    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
                png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) +
                       chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
                one = tk.PhotoImage(data=base64.b64encode(png))
                self.dim = ((w, h), one.zoom(w, h), one)
            self.cv.create_image(0, 0, image=self.dim[1], anchor="nw")
        except tk.TclError:
            self.cv.create_rectangle(0, 0, w, h, fill="#0A0A0A", outline="", stipple="gray50")

    def list_geom(self, w, h):
        k = self.k
        pw = int(max(340 * k, w * 0.38))
        px0, px1, py0, py1 = w - pw - int(16 * k), w - int(16 * k), int(16 * k), h - int(16 * k)
        head, foot = int(104 * k), int(64 * k)
        return pw, px0, px1, py0, py1, head, foot

    def draw_list(self, w, h):
        k, col, c = self.k, self.col, self.cv
        self.draw_dim(w, h)                                                              # darkens the player
        self.hits = []                                                                   # nothing below the list can be clicked
        pw, px0, px1, py0, py1, head, foot = self.list_geom(w, h)
        self.round(px0, py0, px1, py1, int(18 * k), col["side"])
        self.panel = (px0, py0, px1, py1)
        tw = (pw - int(36 * k) - int(10 * k)) // 2
        lines = self.list_lines(self.list_tab)
        item_h = int(78 * k)
        total = len(lines) * item_h
        view = py1 - py0 - head - foot
        self.list_off = max(0, min(self.list_off, max(0, total - view)))
        self.list_view, self.list_total = view, total
        y = py0 + head - self.list_off
        tx1 = px1 - int(30 * k)
        for z, i, head_t, text, st in lines:
            if y + item_h > py0 + head and y < py1 - foot:       # partly hidden rows are cut by the masks below
                c.create_text(px0 + int(18 * k), y + int(8 * k), anchor="nw", text=head_t,
                              fill=col["orange"] if z["kind"] == "user" else col["white"], font=self.app.f_tiny)
                c.create_text(px0 + int(18 * k), y + int(28 * k), anchor="nw", text=text[:170],
                              width=tx1 - px0 - int(30 * k), fill=col["gray"], font=self.app.f_tiny)
                if st:
                    c.create_text(tx1 - int(6 * k), y + int(8 * k), anchor="ne", text=st,
                                  fill=col["green"] if st == "fix" else col["gray"], font=self.app.f_tiny)
                c.create_line(px0 + int(18 * k), y + item_h - 4, tx1, y + item_h - 4, fill=col["panel"])
                self.hits.append((px0, max(y, py0 + head), tx1, min(y + item_h, py1 - foot),
                                  lambda z=z, i=i: self.jump(z, i)))
            y += item_h
        # mask the rows that are cut by the header / footer, then draw them again on top
        self.round(px0, py0, px1, py0 + head, int(18 * k), col["side"])
        c.create_rectangle(px0, py0 + int(18 * k), px1, py0 + head - 1, fill=col["side"], outline="")
        c.create_text(px0 + int(18 * k), py0 + int(24 * k), anchor="w", text=self.t["listen_title"], fill=col["white"],
                      font=self.app.f_med)
        c.create_rectangle(px0, py1 - foot, px1, py1 - int(18 * k), fill=col["side"], outline="")
        self.round(px0, py1 - foot - int(10 * k), px1, py1, int(18 * k), col["side"])
        for i in range(2):
            lines_i = self.list_lines(i)
            todo = sum(1 for z, *_ in lines_i if z["st"][i] == "new")
            x1 = px0 + int(18 * k) + i * (tw + int(10 * k))
            on = self.list_tab == i
            self.pill(x1, py0 + int(50 * k), x1 + tw, py0 + int(88 * k),
                      "%s  (%d)" % (self.t["rv_track"].format(n=i + 1), todo),
                      lambda i=i: self.set_tab(i), fill=col["green"] if on else col["panel"],
                      color=col["bg"] if on else col["white"])
        if not lines:
            c.create_text(px0 + int(18 * k), py0 + head + int(10 * k), anchor="nw", text=self.t["listen_none"],
                          fill=col["gray"], font=self.app.f_tiny)
        # one continuous ribbon with a scroll bar
        if total > view:
            sx0, sx1 = px1 - int(20 * k), px1 - int(10 * k)
            sy0, sy1 = py0 + head, py1 - foot
            self.round(sx0, sy0, sx1, sy1, int(5 * k), col["panel"])
            th = max(int(30 * k), int((sy1 - sy0) * view / total))
            ty = sy0 + int((sy1 - sy0 - th) * self.list_off / max(1, total - view))
            self.round(sx0, ty, sx1, ty + th, int(5 * k), col["gray"])
            self.sbar = (sx0 - int(6 * k), sy0, sx1 + int(6 * k), sy1, th)
        else:
            self.sbar = None
        by0, by1 = py1 - foot + int(8 * k), py1 - int(14 * k)
        self.pill(px1 - int(18 * k) - int(120 * k), by0, px1 - int(18 * k), by1, self.t["close"], self.toggle_list,
                  fill=col["green"], color=col["bg"])

    def set_tab(self, i):
        self.list_tab = i
        self.list_off = 0
        self.redraw()

    def sbar_set(self, y):
        if not getattr(self, "sbar", None):
            return
        sx0, sy0, sx1, sy1, th = self.sbar
        frac = (y - sy0 - th / 2) / max(1, (sy1 - sy0 - th))
        self.list_off = int(max(0.0, min(1.0, frac)) * max(0, self.list_total - self.list_view))
        self.redraw()

    def toggle_list(self):
        self.list_open = not self.list_open
        self.list_off = 0
        self.redraw()

    def copy_list(self):
        parts = []
        for i in range(2):
            for _, _, h_, t_, st_ in self.list_lines(i):
                parts.append("%s  %s\n%s" % (h_, st_, t_))
        body = "\n\n".join(parts)
        if self.events:
            body += "\n\n" + "\n".join("%d:%04.1f   %s" % (int(s_) // 60, s_ - 60 * (int(s_) // 60), m_)
                                       for s_, m_ in self.events)
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(body)

    def jump(self, z, i):
        """From the list: go to the place.  A place still to be checked is played, a checked one is shown in green."""
        self.list_open = False
        self.pos = max(0.0, z["pc" if i == 0 else "mic"][0] + 0.5)
        span = min(self.total, 12.0)
        self.v0 = min(max(0.0, self.pos - span / 2), max(0.0, self.total - span))
        self.v1 = self.v0 + span
        if z["st"][i] in ("new", "user"):
            self.select_zone(z, i)
        else:
            self.sel = self.cur = None
            self.flash = (z, i)
            self.redraw()

    # ------------------------------------------------------------ own marks and the report
    def add_user_zone(self):
        """Right click on the in-out field: it becomes an own (orange) place on that track."""
        a, b = self.mark_in, self.mark_out
        if a is None or b is None or b <= a:
            return
        self.push()
        t = self.mark_track
        st = ["user" if i == t else "none" for i in range(2)]
        self.zones.append({"kind": "user", "src": -1, "text": self.t["rv_owntext"], "pc": [a, b], "mic": [a, b],
                           "only": [t], "st": st, "id": self.next_id})
        self.next_id += 1
        self.mark_in = self.mark_out = None
        self.save()
        self.redraw()

    def on_right(self, e):
        if self.loading or self.list_open:
            return
        if self.over_band(e.x, e.y):
            self.add_user_zone()
            return
        zh = self.zone_at(e.x, e.y)
        if zh and zh[2]["kind"] == "user":              # a right click on an own mark takes it away
            self.push()
            self.zones.remove(zh[2])
            self.hover = None
            self.save()
            self.redraw()

    def make_report(self):
        """One zip with everything needed to look at this run: report, features, graph and the verdicts."""
        import zipfile
        self.save()
        files = [f for f in (self.rv.get("files") or []) if f and os.path.exists(f)]
        files += [f for f in (self.rv.get("report"), self.rv.get("verdict")) if f and os.path.exists(f)]
        if not files:
            self.err = self.t["rv_noreport"]
            self.redraw()
            return
        zpath = os.path.join(os.path.dirname(files[0]), os.path.splitext(os.path.basename(
            self.rv.get("verdict") or files[0]))[0].replace("_review", "_package") + ".zip")
        try:
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in files:
                    zf.write(f, os.path.basename(f))
            self.err = ""
            self.note = self.t["rv_reported"].format(p=zpath)
            self.app._open(os.path.dirname(zpath))
        except Exception as ex:
            self.err = "%s: %s" % (self.t["rv_noreport"], ex)
        self.redraw()

    # ------------------------------------------------------------ mouse / keys
    def hit(self, x, y):
        for x1, y1, x2, y2, fn in self.hits:
            if x1 <= x <= x2 and y1 <= y <= y2:
                return fn
        return None

    def zone_at(self, x, y):
        _, _, x0, x1, ph, rows = self.layout()
        for i in range(2):
            if not self.src[i] or not (rows[i] <= y <= rows[i] + ph) or not (x0 <= x <= x1):
                continue
            tt = self.xt(x)
            for z in self.zones:
                if not self.shown(z, i):
                    continue
                a, b = z["pc" if i == 0 else "mic"]
                if a <= tt <= b:
                    return ("zone", i, z)
        return None

    def over_band(self, x, y):
        b = self.band()
        _, _, x0, x1, ph, rows = self.layout()
        t = self.mark_track
        return bool(b and b[0] <= x <= b[1] and x0 <= x <= x1 and rows[t] <= y <= rows[t] + ph)

    def set_hover(self, hv):
        old = self.hover
        same = (hv is None and old is None) or (hv and old and hv[0] == old[0] and
                                                (hv[0] == "band" or (hv[1] == old[1] and hv[2]["id"] == old[2]["id"])))
        if not same:
            self.hover = hv
            self.redraw()

    def on_motion(self, e):
        if self.loading or self.list_open:
            self.set_hover(None)
            return
        self.cv.config(cursor="sb_h_double_arrow" if self.near_mark(e.x, e.y) else "")
        zh = self.zone_at(e.x, e.y)
        self.set_hover(zh or (("band",) if self.over_band(e.x, e.y) else None))

    def on_down(self, e):
        self.cv.focus_set()
        self.flash = None
        fn = self.hit(e.x, e.y)
        if self.list_open:
            if getattr(self, "sbar", None) and self.sbar[0] <= e.x <= self.sbar[2] and self.sbar[1] <= e.y <= self.sbar[3]:
                self.drag_list = True
                self.sbar_set(e.y)
            elif fn:
                fn()
            elif not (self.panel[0] <= e.x <= self.panel[2] and self.panel[1] <= e.y <= self.panel[3]):
                self.toggle_list()                    # a click on the darkened player closes the list
            return
        if fn:                                         # buttons keep the selected place (fix / ignore need it)
            fn()
            return
        if self.loading:
            return
        _, _, x0, x1, ph, rows = self.layout()
        in_area = x0 <= e.x <= x1 and rows[0] - 22 * self.k <= e.y <= rows[1] + ph + 22 * self.k
        if not in_area:
            return
        m = self.near_mark(e.x, e.y)
        if m:                                          # grab the in / out line
            self.push()
            self.drag_mark = m
            return
        near_head = abs(e.x - self.tx(self.pos)) <= 9 * self.k
        if not near_head:
            zh = self.zone_at(e.x, e.y)
            if zh:                                     # click on a marked place: select it and hear it once
                self.select_zone(zh[2], zh[1])
                return
            if self.over_band(e.x, e.y):               # click on the in-out field: play it (continuously)
                self.sel = ("band",)
                self.cur = None
                self.play(self.mark_in, self.mark_out, tracks=[self.mark_track])
                self.pl_loop = True
                self.redraw()
                return
        if self.sel or self.cur:                       # a click anywhere else lets go of the selection
            self.sel = self.cur = None
            self.redraw()
        self.drag = True
        if self.zone_play:
            self.finish(natural=False)
        self.set_pos(self.xt(e.x))

    def select_zone(self, z, i):
        """Select a place (it stays highlighted), play it once; fix / ignore now refer to it."""
        a, b = z["pc" if i == 0 else "mic"]
        self.sel = ("zone", i, z)
        self.cur = (z, i)
        self.play(a, min(b, self.total), tracks=[i], zone=z)
        self.redraw()

    def near_mark(self, x, y):
        _, _, x0, x1, ph, rows = self.layout()
        t = self.mark_track
        if not (rows[t] - 12 * self.k <= y <= rows[t] + ph + 12 * self.k):
            return None
        for name, v in (("in", self.mark_in), ("out", self.mark_out)):
            if v is not None and self.v0 <= v <= self.v1 and abs(x - self.tx(v)) <= 8 * self.k:
                return name
        return None

    def on_drag(self, e):
        if self.drag_mark:
            v = min(max(self.xt(e.x), self.v0), min(self.v1, self.total))
            if self.drag_mark == "in":
                self.mark_in = min(v, (self.mark_out - 0.05) if self.mark_out is not None else v)
            else:
                self.mark_out = max(v, (self.mark_in + 0.05) if self.mark_in is not None else v)
            self.redraw()
        elif self.drag_list:
            self.sbar_set(e.y)
        elif self.drag:
            self.set_pos(self.xt(e.x))

    def on_up(self, e):
        self.drag_list = False
        self.drag_mark = None
        if self.drag:
            self.drag = False
            if self.playing:
                self.play(self.pos, self.mark_out if (self.mark_out and self.pos < self.mark_out) else None)
                self.pl_loop = self.pl_loop_wanted()

    def pl_loop_wanted(self):
        return self.mark_in is not None and self.mark_out is not None and self.mark_in <= self.pos < self.mark_out

    def on_wheel(self, e):
        self.wheel(1 if e.delta > 0 else -1, e)

    def wheel(self, d, e):
        if self.list_open:
            self.list_off -= d * int(40 * self.k)
            self.redraw()
            return
        st = getattr(e, "state", 0)
        if st & ALT_MASK:                              # Alt + wheel: zoom around the cursor
            self.zoom(2.0 if d > 0 else 0.5, anchor=self.xt(e.x))
        elif st & CTRL_MASK:                           # Ctrl + wheel: move along the tracks
            self.pan(-0.15 * d)

    def on_key(self, e):
        ch, ks = (e.char or "").lower(), e.keysym
        self.flash = None
        if getattr(e, "state", 0) & CTRL_MASK and not self.list_open:
            if ks.lower() in ("z", "cyrillic_ya"):
                self.do_undo()
                return "break"
            if ks.lower() in ("y", "cyrillic_en"):
                self.do_redo()
                return "break"
        if self.list_open and ks != "Escape":
            return "break"
        if ks == "space":
            self.toggle_play()
        elif ch in ("i", "ш"):
            self.set_in()
        elif ch in ("o", "щ"):
            self.set_out()
        elif ch in ("+", "=") or ks in ("KP_Add", "plus"):
            self.zoom(2.0)
        elif ch == "-" or ks in ("KP_Subtract", "minus"):
            self.zoom(0.5)
        elif ch in ("1", "2"):
            self.toggle_track(int(ch) - 1)
        elif ks == "Escape":
            if self.list_open:
                self.toggle_list()
            elif self.mark_in is not None or self.mark_out is not None:
                self.push()
                self.mark_in = self.mark_out = None
                self.redraw()
            elif self.hover and self.hover[0] == "zone" and self.hover[2]["kind"] == "user":
                self.push()
                self.zones.remove(self.hover[2])
                self.hover = None
                self.save()
                self.redraw()
        return "break"

    # ------------------------------------------------------------ undo / redo
    def snap(self):
        return ([(z["id"], list(z["st"])) for z in self.zones],
                [dict(z, st=list(z["st"]), only=list(z.get("only") or [])) for z in self.zones if z["kind"] == "user"],
                (self.mark_in, self.mark_out, self.mark_track))

    def push(self):
        self.undo.append(self.snap())
        del self.undo[:-200]
        self.redo.clear()

    def restore(self, s):
        sts, users, marks = s
        base = [z for z in self.zones if z["kind"] != "user"]
        byid = dict(sts)
        for z in base:
            if z["id"] in byid:
                z["st"] = list(byid[z["id"]])
        self.zones = sorted(base + [dict(u, st=list(u["st"])) for u in users if u["id"] in byid],
                            key=lambda z: z["id"])
        self.mark_in, self.mark_out, self.mark_track = marks
        self.cur = self.sel = self.flash = None
        self.save()
        self.redraw()

    def do_undo(self):
        if self.undo:
            self.redo.append(self.snap())
            self.restore(self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append(self.snap())
            self.restore(self.redo.pop())

    # ------------------------------------------------------------ actions
    def toggle_track(self, i):
        if not self.src[i]:
            return
        self.active[i] = not self.active[i]
        if self.playing:
            self.play(self.pos)
        self.redraw()

    def mark_target(self):
        """The track the in-out field goes to: the one that is being listened to (even if it is switched off)."""
        on = [i for i in (0, 1) if self.active[i] and self.src[i]]
        return on[0] if on else self.last_track

    def set_in(self):
        t = self.mark_target()
        if t != self.mark_track:
            self.mark_out = None
        self.push()
        self.mark_track = self.last_track = t
        self.mark_in = self.pos
        if self.mark_out is not None and self.mark_out <= self.mark_in:
            self.mark_out = None
        self.redraw()

    def set_out(self):
        t = self.mark_target()
        if t != self.mark_track:
            self.mark_in = None
        if self.pos > (self.mark_in or 0.0):
            self.push()
            self.mark_track = self.last_track = t
            self.mark_out = self.pos
        self.redraw()

    def set_pos(self, t):
        lo, hi = self.v0, min(self.v1, self.total)
        self.pos = min(max(lo, t), hi)                # the playhead stays inside the visible part
        self.draw_head()

    def zoom(self, f, anchor=None):
        if self.loading:
            return
        span = min(self.total, max(0.5, (self.v1 - self.v0) / f))
        if anchor is None:                               # zoom where the white playhead stands
            anchor = self.pos
            if not (self.v0 <= anchor <= self.v1):
                half = (self.v1 - self.v0) / 2
                self.v0 = min(max(0.0, anchor - half), max(0.0, self.total - 2 * half))
                self.v1 = self.v0 + 2 * half
        rel = (anchor - self.v0) / max(1e-6, self.v1 - self.v0)
        self.v0 = min(max(0.0, anchor - rel * span), max(0.0, self.total - span))
        self.v1 = self.v0 + span
        self.redraw()

    def pan(self, frac):
        span = self.v1 - self.v0
        self.v0 = min(max(0.0, self.v0 + frac * span), max(0.0, self.total - span))
        self.v1 = self.v0 + span
        self.redraw()

    def verdict(self, what):
        if not self.cur:
            return
        self.push()
        z, i = self.cur
        z["st"][i] = what                          # only the track that was listened to
        self.cur = self.sel = None
        self.save()
        self.redraw()

    def save(self):
        path = self.rv.get("verdict")
        if not path:
            return
        out = []
        for z in self.zones:
            for i in range(2):
                if z["st"][i] in ("fix", "ignore", "user"):
                    out.append({"track": i + 1, "kind": z["kind"], "src_packet": z["src"],
                                "time": z["pc" if i == 0 else "mic"], "verdict": z["st"][i], "text": z["text"]})
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    # ------------------------------------------------------------ playback
    def mix(self, start, dur, tracks):
        parts = []
        for i in tracks:
            s = self.src[i]
            if s and self.dur[i] > start + 0.02:       # a shorter track is simply silent after its end
                parts.append(core.decode_pcm(self.ff, s[0], s[1], start, dur))
        if not parts:
            return None
        n = max(len(p) for p in parts)
        acc = np.zeros((n, 2), dtype=np.int32)
        for p in parts:
            acc[:len(p)] += p
        return np.clip(acc, -32768, 32767).astype(np.int16)

    def stop_sound(self):
        if winsound:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    def clean_tmp(self, keep=None):
        for p in list(self.tmp):
            if p != keep:
                try:
                    os.remove(p)
                    self.tmp.remove(p)
                except OSError:
                    pass

    def play(self, start, end=None, tracks=None, zone=None):
        """Play from `start` (to `end`, or to the end of the sound)."""
        self.stop_sound()
        tracks = tracks if tracks is not None else [i for i in (0, 1) if self.active[i] and self.src[i]]
        if not tracks:
            self.playing = False
            self.redraw()
            return
        self.pl_tracks = tracks
        self.end_noted = set()
        self.pl_end = end if end is not None else max(self.dur[i] for i in tracks)
        self.pl_loop = False
        self.zone_play = zone
        self.zone_track = tracks[0] if zone is not None else -1
        self.playing = True
        self.pos = start
        self.err = ""
        self.chunk(start)
        self.redraw()

    def chunk(self, start):
        end = min(self.pl_end, start + CHUNK)
        if end - start < 0.02:
            self.finish()
            return
        pcm = self.mix(start, end - start, self.pl_tracks)
        if pcm is None or len(pcm) == 0:
            if start >= max(self.dur[i] for i in self.pl_tracks) - 0.05:
                self.finish()                           # simply the end of the sound
            else:
                self.err = self.t["rv_nosound"]
                self.finish(natural=False)
            return
        if winsound:
            # winsound cannot play from memory asynchronously, so the piece goes through a small wav file
            try:
                fd, path = tempfile.mkstemp(suffix=".wav", prefix="spts_")
                with os.fdopen(fd, "wb") as f:
                    with wave.open(f, "wb") as wv:
                        wv.setnchannels(2)
                        wv.setsampwidth(2)
                        wv.setframerate(48000)
                        wv.writeframes(pcm.tobytes())
                self.tmp.append(path)
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                self.clean_tmp(keep=path)
            except Exception as ex:
                self.err = "%s: %s" % (self.t["rv_noplay"], ex)
        self.c_start, self.c_end, self.c_t0 = start, start + len(pcm) / 48000.0, time.time()

    def finish(self, natural=True):
        was_zone = self.zone_play
        self.playing = False
        self.zone_play = None
        self.stop_sound()
        self.redraw()

    def tick(self):
        try:
            if self.playing and not self.drag:
                self.pos = self.c_start + (time.time() - self.c_t0)
                for i in self.pl_tracks:                 # a shorter track ends while the other one goes on
                    if i not in self.end_noted and self.pos >= self.dur[i] - 0.01:
                        self.end_noted.add(i)
                        self.err = self.t["rv_ended"].format(n=i + 1, t=fmt(self.dur[i]))
                        self.redraw()
                if self.pos >= self.c_end - 0.005:
                    if self.c_end < self.pl_end - 0.02:
                        self.chunk(self.c_end)
                    elif self.pl_loop and self.mark_in is not None and self.mark_out is not None:
                        self.play(self.mark_in, self.mark_out, tracks=self.pl_tracks)
                        self.pl_loop = True
                    else:
                        self.pos = min(self.pos, self.pl_end)
                        self.finish()
                if self.playing and not self.zone_play and self.v1 < self.total and \
                        self.pos > self.v1 - 0.05 * (self.v1 - self.v0):
                    span = self.v1 - self.v0
                    self.v0 = min(self.pos - 0.1 * span, max(0.0, self.total - span))
                    self.v1 = self.v0 + span
                    self.redraw()
                elif self.playing:
                    self.draw_head()
            self.win.after(40, self.tick)
        except tk.TclError:
            pass

    def toggle_play(self):
        if self.loading:
            return
        if self.playing:
            self.finish(natural=False)
            return
        both = self.mark_in is not None and self.mark_out is not None
        start = self.pos
        if both and not (self.mark_in <= self.pos < self.mark_out):
            start = self.mark_in
        self.play(start, self.mark_out if (both or (self.mark_out and self.pos < self.mark_out)) else None)
        self.pl_loop = both

    def close(self):
        self.playing = False
        self.stop_sound()
        self.clean_tmp()
        self.save()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
