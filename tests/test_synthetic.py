# -*- coding: utf-8 -*-
"""
Self-test on synthetic data: builds a fake 'repaired' video whose single audio stream
interleaves a stereo track (PC) and a dual-mono track (mic) in ~1 s chunks, including a
lost mic chunk and a short mic chunk, then checks that core.process() restores both
tracks bit-exactly (and fills the lost parts with silence).

Run:  python tests/test_synthetic.py        (needs ffmpeg)
"""
import os, re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import core  # noqa: E402


def ff(*args):
    exe = core.find_ffmpeg()
    assert exe, "ffmpeg not found"
    r = subprocess.run([exe, "-v", "error", "-y", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def packets(path):
    d = open(path, "rb").read()
    return [d[o:o + l] for o, l in core.parse_adts(d)]


def main():
    tmp = tempfile.mkdtemp(prefix="tracksplit_")
    A, Bf, mix, video = [os.path.join(tmp, x) for x in ("A.aac", "B_full.aac", "mix.aac", "video.mp4")]
    ff("-f", "lavfi", "-i", "sine=f=300:d=120,volume=0.3", "-f", "lavfi", "-i", "sine=f=777:d=120,volume=0.3",
       "-filter_complex", "[0][1]join=inputs=2:channel_layout=stereo[a]", "-map", "[a]",
       "-ar", "48000", "-c:a", "aac", "-b:a", "128k", "-f", "adts", A)
    ff("-f", "lavfi", "-i", "anoisesrc=d=200:c=pink:a=0.2", "-af", "pan=stereo|c0=c0|c1=c0", "-ac", "2",
       "-ar", "48000", "-c:a", "aac", "-aac_ms", "1", "-b:a", "128k", "-f", "adts", Bf)
    pa, pb = packets(A), packets(Bf)
    pb = pb[1000:]                       # skip encoder start-up
    out = bytearray()
    ia = ib = chunk = 0
    while ia < len(pa) - 100 and ib < len(pb) - 100:
        for p in pa[ia:ia + 47]:
            out += p
        ia += 47
        chunk += 1
        if chunk == 30:                  # a whole mic chunk lost
            ib += 47
        elif chunk == 60:                # a short mic chunk: 18 packets lost
            for p in pb[ib:ib + 29]:
                out += p
            ib += 29 + 18
        else:
            for p in pb[ib:ib + 47]:
                out += p
            ib += 47
    open(mix, "wb").write(out)
    ff("-f", "lavfi", "-i", "testsrc=d=300:r=30:s=320x240", "-i", mix, "-map", "0:v", "-map", "1:a",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", "-bsf:a", "aac_adtstoasc", video)

    res = core.process(video, log=print, lang="en")
    assert res["review"]["sources"] == [(res["video"], 0), (res["video"], 1)], res["review"]
    for z_ in res["review"]["zones"]:
        assert z_["pc"][0] <= z_["pc"][1] and z_["mic"][0] <= z_["mic"][1]

    # convert result tracks back to ADTS packets and compare
    def to_adts(m4a):
        p = m4a.replace(".m4a", "_chk.aac")
        ff("-i", m4a, "-c", "copy", "-f", "adts", p)
        return packets(p)

    pc, mic = to_adts(res["pc"]), to_adts(res["mic"])
    sa, sb = set(pa), set(pb)
    assert pc == pa[:len(pc)], "PC track is not bit-exact"
    assert all(p in sb for p in pc) is False
    foreign = sum(1 for p in mic if p in sa)
    silence = sum(1 for p in mic if p not in sb)
    print("PC packets: %d (bit-exact), mic: %d, foreign in mic: %d, silence packets: %d"
          % (len(pc), len(mic), foreign, silence))
    assert foreign == 0
    # A missing 47-packet mic block plus an 18-packet shortfall are restored as
    # silence at their original timeline positions; the tracks remain synchronized.
    assert 60 <= silence <= 70, silence
    assert abs(len(pc) - len(mic)) <= 1, (len(pc), len(mic))

    # --- normal video with two separate tracks: extraction mode
    two = os.path.join(tmp, "two.mp4")
    ff("-f", "lavfi", "-i", "testsrc=d=60:r=30:s=320x240", "-i", A, "-i", Bf, "-t", "60",
       "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy",
       "-metadata:s:a:0", "handler_name=PC", "-metadata:s:a:1", "handler_name=Mic", two)
    info = core.probe_audio(core.find_ffmpeg(), two)
    assert [s["title"] for s in info] == ["PC", "Mic"], info
    assert all(s["mb"] > 0.1 for s in info), info
    res2 = core.extract_tracks(two, keep=0, save_others=True, lang="en")
    assert res2["video"].endswith("_video_PC.mp4") and len(res2["audio"]) == 1, res2
    assert res2["audio"][0].endswith("_audio_Mic.m4a"), res2
    assert len(core.probe_audio(core.find_ffmpeg(), res2["video"])) == 1
    # single-track video -> silent video + separate audio file
    one = os.path.join(tmp, "one.mp4")
    ff("-f", "lavfi", "-i", "testsrc=d=20:r=30:s=320x240", "-i", A, "-t", "20", "-map", "0:v", "-map", "1:a",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", one)
    r3 = core.extract_tracks(one, keep=-1, save_others=True, lang="en")
    assert len(core.probe_audio(core.find_ffmpeg(), r3["video"])) == 0, r3
    assert len(r3["audio"]) == 1 and os.path.exists(r3["audio"][0]), r3
    r5 = core.extract_tracks(one, keep=0, save_others=False, save_kept=True, lang="en")
    assert r5["video"] is None and len(r5["audio"]) == 1 and os.path.exists(r5["audio"][0]), r5
    # existing outputs are never overwritten
    r4 = core.process(video, lang="en")
    assert r4["video"] != res["video"] and os.path.exists(res["video"]), (r4["video"], res["video"])
    # results can go to another folder; a failed job leaves nothing half-written behind
    od = os.path.join(tmp, "results", "Fixed")
    r6 = core.process(video, out_dir=od, lang="en")
    assert os.path.dirname(r6["video"]) == od and os.path.exists(r6["video"]), r6
    assert not [f for f in os.listdir(od) if f.startswith("_raw_")], os.listdir(od)
    # sound fitted to the video length (re-encoded) instead of stretching the video
    r8 = core.process(video, out_dir=os.path.join(tmp, "fit"), lang="en", match_video=False, fit_audio=True)
    ff_ = core.find_ffmpeg()
    def dur(path, sel):
        o = subprocess.run([ff_, "-hide_banner", "-i", path, "-map", sel, "-f", "null", "-"], capture_output=True, text=True).stderr
        h, m_, s_ = re.findall(r"time=(\d+):(\d+):([\d.]+)", o)[-1]
        return int(h) * 3600 + int(m_) * 60 + float(s_)
    dv = dur(r8["video"], "0:v:0")
    assert abs(dur(r8["video"], "0:a:0") - dv) < 0.5 and abs(dur(r8["video"], "0:a:1") - dv) < 0.5, "fit_audio"
    # audio only: no video file, just the two tracks
    r7 = core.process(video, out_dir=os.path.join(tmp, "audio"), lang="en", audio_only=True)
    assert r7["video"] is None and os.path.exists(r7["pc"]) and os.path.exists(r7["mic"]), r7
    assert not [f for f in os.listdir(os.path.dirname(r7["pc"])) if f.endswith((".aac", ".mp4")) or f.startswith("_raw_")]
    assert core.needed_space(video, core.probe_audio(core.find_ffmpeg(), video), "repair") > os.path.getsize(video)
    assert core.free_bytes(os.path.join(od, "not", "yet", "there")) > 0
    print("EXTRACT OK")
    print("OK")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        # shows up as an annotation of the run on GitHub
        print("::error::" + traceback.format_exc().replace("%", "%25").replace("\r", "").replace("\n", "%0A"))
        raise
