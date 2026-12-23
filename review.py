# -*- coding: utf-8 -*-
"""The listening window: two waveforms (PC / mic), the doubtful places in red, play / in / out / zoom.

Opened after a repair (developer mode).  Hover a red place to hear it once, then press Fix or Ignore.
Keys: space = play/stop, I = in, O = out, + / - = zoom, 1 / 2 = switch a track on/off."""
import json
import os
import threading
import time
import tkinter as tk
import wave
import io

import numpy as np

import core

try:                      # playback is Windows only (no extra libraries needed)
    import winsound
except Exception:         # pragma: no cover
    winsound = None

OV_RATE = 8000            # sample rate of the overview used to draw the waveforms
CHUNK = 20.0              # seconds decoded at once while playing
HOVER_MS = 250            # how long the cursor has to rest on a red place before it plays


class ReviewWindow:
    def __init__(self, app, review, events=None):
        self.app, self.rv = app, review
        self.t, self.k = app.t, app.k
        self.ff = app.ffmpeg
        self.col = dict(bg="#131313", panel="#363636", green="#55D900", white="#FFFFFF", gray="#9A9A9A",
                        red="#FF3B3B", blue="#4D8DFF")
        self.events = events or []
        self.src = review.get("sources") or []
        self.zones = [dict(z, state="new", id=i) for i, z in enumerate(review.get("zones") or [])]
        self.ov = [None, None]                     # overview samples per track
        self.dur = [0.0, 0.0]
        self.active = [True, False]
        self.pos = 0.0
        self.mark_in = self.mark_out = None
        self.v0, self.v1 = 0.0, 1.0
        self.total = 1.0
        self.playing = False
        self.cur = None                            # zone just listened to (waits for Fix / Ignore)
        self.hover = None                          # (track, zone)
        self.hover_after = None
        self.zone_play = None
        self.loading = True
        self.hits = []
        self.drag = False
        self.verdicts = {}

        k = self.k
        self.win = tk.Toplevel(app.root)
        self.win.title(self.t["rv_title"])
        self.win.configure(bg=self.col["bg"])
        self.win.geometry("%dx%d+%d+%d" % (int(1000 * k), int(600 * k), app.root.winfo_x() + int(30 * k),
                                           app.root.winfo_y() + int(30 * k)))
        self.win.minsize(int(700 * k), int(480 * k))
        self.cv = tk.Canvas(self.win, bg=self.col["bg"], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.focus_set()
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<Button-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_up)
        self.cv.bind("<Motion>", self.on_motion)
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Button-4>", lambda e: self.pan(-0.1))
        self.cv.bind("<Button-5>", lambda e: self.pan(0.1))
        self.win.bind("<Key>", self.on_key)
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
        f_big, f_med, f_small = self.app.f_big, self.app.f_med, self.app.f_small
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
            self.round(int(28 * k), cy - sq // 2, int(28 * k) + sq, cy + sq // 2, int(6 * k), col["green"] if on else col["panel"])
            self.hits.append((int(28 * k) - 6, cy - sq // 2 - 6, int(28 * k) + sq + 6, cy + sq // 2 + 6,
                              lambda i=i: self.toggle_track(i)))
            self.draw_zones(x0, x1, [top, top], ph, only=i, fill=True)      # translucent red under the waveform
            if self.src[i]:
                self.draw_wave(i, x0, x1, top, ph, on)
        self.draw_zones(x0, x1, rows, ph)
        self.draw_marks(x0, x1, rows, ph)
        self.draw_head(x0, x1, rows, ph)
        self.draw_buttons(w, h)

    def round(self, x1, y1, x2, y2, r, fill):
        c = self.cv
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
               x1, y1 + r, x1, y1]
        c.create_polygon(pts, smooth=True, fill=fill, outline="")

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
        seg = a[s0:s1].astype(np.float32)
        if len(seg) == 0:
            return
        rel = edges - s0
        peak = np.zeros(n, dtype=np.float32)
        idx = np.minimum(rel[:-1], len(seg) - 1)
        ends = np.maximum(rel[1:], idx + 1)
        # peak of |x| in every bucket
        ab = np.abs(seg)
        # peak of every bucket (a few hundred buckets: a plain loop is fast enough)
        for j in range(n):
            blk = ab[idx[j]:ends[j]]
            peak[j] = float(blk.max()) if len(blk) else 0.0
        scale = (ph * 0.46) / 12000.0
        for j in range(n):
            hh = min(ph * 0.46, max(1.0, peak[j] * scale))
            self.cv.create_line(cols[j], mid - hh, cols[j], mid + hh, fill=colr, width=max(2, int(2 * k)))

    def draw_zones(self, x0, x1, rows, ph, only=None, fill=False):
        for z in self.zones:
            if z["state"] in ("fix", "ignore"):
                continue
            for i in range(2):
                if not self.src[i] or (only is not None and i != only):
                    continue
                a, b = z["pc" if i == 0 else "mic"]
                if b < self.v0 or a > self.v1:
                    continue
                xa, xb = max(x0, self.tx(a)), min(x1, self.tx(b))
                top = rows[i] if only is None else rows[0]
                hot = self.hover and self.hover[0] == i and self.hover[1]["id"] == z["id"]
                if fill:
                    if hot or (self.cur and self.cur["id"] == z["id"]):
                        self.cv.create_rectangle(xa, top, xb, top + ph, fill="#7A3333", outline="")
                    continue
                for xx in (xa, xb):
                    self.cv.create_line(xx, top, xx, top + ph, fill=self.col["red"], width=max(1, int(self.k)))

    def draw_marks(self, x0, x1, rows, ph):
        a, b = self.mark_in, self.mark_out
        y0, y1 = rows[0], rows[1] + ph
        if a is not None and b is not None and b > a:
            xa, xb = max(x0, self.tx(a)), min(x1, self.tx(b))
            if xb > xa:
                self.cv.create_rectangle(xa, y0, xb, y1, fill=self.col["blue"], outline="", stipple="gray12")
        for v, name in ((a, "in"), (b, "out")):
            if v is not None and self.v0 <= v <= self.v1:
                x = self.tx(v)
                self.cv.create_line(x, y0 - 6, x, y1 + 6, fill=self.col["blue"], width=2)
                self.cv.create_text(x + 4, y0 - 12, text=name, fill=self.col["blue"], font=self.app.f_tiny, anchor="w")

    def draw_head(self, x0, x1, rows, ph):
        self.cv.delete("head")
        if not (self.v0 <= self.pos <= self.v1):
            return
        x = self.tx(self.pos)
        y0, y1, k = rows[0] - int(14 * self.k), rows[1] + ph + int(14 * self.k), self.k
        self.cv.create_line(x, y0, x, y1, fill=self.col["white"], width=max(2, int(3 * k)), tags="head")
        for yy, d in ((y0, 1), (y1, -1)):
            self.cv.create_polygon(x - 7 * k, yy, x + 7 * k, yy, x, yy + d * 8 * k, fill=self.col["white"], tags="head")

    def pill(self, x1, y1, x2, y2, label, fn, fill=None, color=None, font=None):
        self.round(x1, y1, x2, y2, int((y2 - y1) / 2), fill or self.col["panel"])
        self.cv.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label, fill=color or self.col["white"],
                            font=font or self.app.f_small)
        self.hits.append((x1, y1, x2, y2, fn))

    def draw_buttons(self, w, h):
        k = self.k
        cy = h - int(48 * k)
        bw, bh, gap = int(64 * k), int(44 * k), int(12 * k)
        play_w = int(150 * k)
        total = 2 * bw + play_w + 2 * bw + 4 * gap
        x = (w - total) // 2
        self.pill(x, cy - bh // 2, x + bw, cy + bh // 2, "in", self.set_in)
        x += bw + gap
        self.pill(x, cy - bh // 2, x + bw, cy + bh // 2, "out", self.set_out)
        x += bw + gap
        self.pill(x, cy - bh // 2, x + play_w, cy + bh // 2, "■" if self.playing else "▶", self.toggle_play,
                  fill=self.col["green"], color=self.col["bg"], font=self.app.f_big)
        x += play_w + gap
        self.pill(x, cy - bh // 2, x + bw, cy + bh // 2, "+", lambda: self.zoom(2.0), font=self.app.f_big)
        x += bw + gap
        self.pill(x, cy - bh // 2, x + bw, cy + bh // 2, "–", lambda: self.zoom(0.5), font=self.app.f_big)
        # left: the verdict buttons for the place that was just listened to
        if self.cur:
            lx = int(28 * k)
            self.cv.create_text(lx, cy - int(34 * k), anchor="w", fill=self.col["gray"], font=self.app.f_tiny,
                                text=self.cur["text"][:90])
            self.pill(lx, cy - bh // 2, lx + int(80 * k), cy + bh // 2, "fix", lambda: self.verdict("fix"),
                      fill=self.col["green"], color=self.col["bg"])
            self.pill(lx + int(92 * k), cy - bh // 2, lx + int(190 * k), cy + bh // 2, "ignore",
                      lambda: self.verdict("ignore"))
        elif any(z["state"] == "new" for z in self.zones):
            self.cv.create_text(int(28 * k), cy, anchor="w", fill=self.col["gray"], font=self.app.f_tiny,
                                text=self.t["rv_hint"].format(n=sum(1 for z in self.zones if z["state"] == "new")))
        # right: the text list
        if self.events:
            self.pill(w - int(130 * k), cy - bh // 2, w - int(28 * k), cy + bh // 2, self.t["rv_list"],
                      lambda: self.app.show_listen(self.events))

    # ------------------------------------------------------------ mouse / keys
    def hit(self, x, y):
        for x1, y1, x2, y2, fn in self.hits:
            if x1 <= x <= x2 and y1 <= y <= y2:
                return fn
        return None

    def zone_at(self, x, y):
        if self.loading:
            return None
        _, _, x0, x1, ph, rows = self.layout()
        for i in range(2):
            if not self.src[i] or not (rows[i] <= y <= rows[i] + ph) or not (x0 <= x <= x1):
                continue
            tt = self.xt(x)
            for z in self.zones:
                if z["state"] in ("fix", "ignore"):
                    continue
                a, b = z["pc" if i == 0 else "mic"]
                if a <= tt <= b:
                    return (i, z)
        return None

    def on_down(self, e):
        self.cv.focus_set()
        fn = self.hit(e.x, e.y)
        if fn:
            fn()
            return
        _, _, x0, x1, ph, rows = self.layout()
        if x0 <= e.x <= x1 and rows[0] - 20 <= e.y <= rows[1] + ph + 20 and not self.loading:
            self.drag = True
            self.cancel_zone()
            self.set_pos(self.xt(e.x))

    def on_drag(self, e):
        if self.drag:
            self.set_pos(self.xt(e.x), restart=False)

    def on_up(self, e):
        if self.drag:
            self.drag = False
            if self.playing:
                self.play(self.pos)

    def on_motion(self, e):
        zh = self.zone_at(e.x, e.y)
        old = self.hover
        if (zh and old and zh[0] == old[0] and zh[1]["id"] == old[1]["id"]) or (not zh and not old):
            return
        self.hover = zh
        if self.hover_after:
            self.win.after_cancel(self.hover_after)
            self.hover_after = None
        if zh:
            self.hover_after = self.win.after(HOVER_MS, lambda: self.play_zone(zh))
        self.redraw()

    def on_wheel(self, e):
        self.pan(-0.1 if e.delta > 0 else 0.1)

    def on_key(self, e):
        ch, ks = (e.char or "").lower(), e.keysym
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
            self.mark_in = self.mark_out = None
            self.redraw()
        return "break"

    # ------------------------------------------------------------ actions
    def toggle_track(self, i):
        if not self.src[i]:
            return
        self.active[i] = not self.active[i]
        if self.playing:
            self.play(self.pos)
        self.redraw()

    def set_in(self):
        self.mark_in = self.pos
        if self.mark_out is not None and self.mark_out <= self.mark_in:
            self.mark_out = None
        self.redraw()

    def set_out(self):
        if self.pos > (self.mark_in or 0.0):
            self.mark_out = self.pos
        self.redraw()

    def set_pos(self, t, restart=False):
        self.pos = min(max(0.0, t), self.total)
        self.draw_head(*self.layout()[2:4], self.layout()[5], self.layout()[4])

    def zoom(self, f):
        if self.loading:
            return
        span = (self.v1 - self.v0) / f
        span = min(self.total, max(0.5, span))
        anchor = self.pos if self.v0 <= self.pos <= self.v1 else (self.v0 + self.v1) / 2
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
        z = self.cur
        if not z:
            return
        z["state"] = what
        self.verdicts[z["id"]] = what
        self.cur = None
        self.save()
        self.redraw()

    def save(self):
        path = self.rv.get("verdict")
        if not path:
            return
        out = [{"src_packet": z["src"], "kind": z["kind"], "pc": z["pc"], "mic": z["mic"],
                "verdict": z["state"]} for z in self.zones if z["state"] != "new"]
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
            if s:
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

    def play(self, start, end=None, tracks=None, zone=None):
        """Play from `start` (to `end`, or to the end of the sound / the out mark)."""
        self.stop_sound()
        tracks = tracks if tracks is not None else [i for i in (0, 1) if self.active[i] and self.src[i]]
        if not tracks:
            self.playing = False
            self.redraw()
            return
        self.pl_tracks = tracks
        self.pl_end = end if end is not None else self.total
        self.pl_loop = False
        self.zone_play = zone
        self.playing = True
        self.pos = start
        self.chunk(start)

    def chunk(self, start):
        end = min(self.pl_end, start + CHUNK)
        if end - start < 0.02:
            self.finish()
            return
        pcm = self.mix(start, end - start, self.pl_tracks)
        if pcm is None or len(pcm) == 0:
            self.finish()
            return
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wv:
            wv.setnchannels(2)
            wv.setsampwidth(2)
            wv.setframerate(48000)
            wv.writeframes(pcm.tobytes())
        if winsound:
            try:
                winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY | winsound.SND_ASYNC)
            except Exception:
                pass
        self.c_start, self.c_end, self.c_t0 = start, start + len(pcm) / 48000.0, time.time()

    def finish(self, natural=True):
        was_zone = self.zone_play
        self.playing = False
        self.zone_play = None
        self.stop_sound()
        if was_zone and natural:
            was_zone["state"] = "heard"
            self.cur = was_zone
        self.redraw()

    def tick(self):
        try:
            if self.playing:
                self.pos = self.c_start + (time.time() - self.c_t0)
                if self.pos >= self.c_end - 0.005:
                    if self.c_end < self.pl_end - 0.02:
                        self.chunk(self.c_end)
                    elif self.pl_loop and self.mark_in is not None:
                        self.play(self.mark_in, self.mark_out)
                        self.pl_loop = True
                    else:
                        self.pos = min(self.pos, self.pl_end)
                        self.finish()
                if self.playing and not self.zone_play and self.pos > self.v1 - 0.05 * (self.v1 - self.v0) and self.v1 < self.total:
                    span = self.v1 - self.v0
                    self.v0 = min(self.pos - 0.1 * span, max(0.0, self.total - span))
                    self.v1 = self.v0 + span
                    self.redraw()
                else:
                    self.draw_head(*self.layout()[2:4], self.layout()[5], self.layout()[4])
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
        start = self.mark_in if self.mark_in is not None else self.pos
        if both and not (self.mark_in <= self.pos < self.mark_out):
            start = self.mark_in
        elif both:
            start = self.pos
        self.play(start, self.mark_out)
        self.pl_loop = both

    def play_zone(self, zh):
        self.hover_after = None
        if self.hover is None or self.hover[0] != zh[0] or self.hover[1]["id"] != zh[1]["id"]:
            return
        i, z = zh
        a, b = z["pc" if i == 0 else "mic"]
        self.play(a, min(b, self.total), tracks=[i], zone=z)
        self.redraw()

    def cancel_zone(self):
        if self.zone_play:
            self.finish(natural=False)

    def close(self):
        self.playing = False
        self.stop_sound()
        self.save()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
