"""Picture of how the program cut the recording: one self-contained HTML page (no internet needed).

Every row is ~30 seconds of the recording.  Top band: what the program decided (blue = PC, orange = mic).
Below it: the two signals the decision is based on (s - stereo difference, m - loudness).
Vertical lines are the borders between chunks: green = sure, yellow = medium, red = doubtful.
A purple frame marks a place where one source "delivered" two chunks in a row (90+ packets): the most
common place for a mix-up of the tracks.  Hover the mouse to see the time in the source and in both
finished tracks."""
import json
import numpy as np

PKT = 1024 / 48000.0


def _track_times(lab, n):
    """For every source packet: its time in the PC track and in the mic track (same cut as build_tracks)."""
    pc_t = np.full(n, -1.0)
    mic_t = np.full(n, -1.0)
    ch = np.flatnonzero(np.diff(lab)) + 1
    st, en = np.r_[0, ch], np.r_[ch, n]
    kp = km = 0
    for b, e in zip(st, en):
        if lab[b] == 1:
            pe = n if e >= n else e - 1
            for i in range(b, pe):
                pc_t[i] = kp * PKT
                kp += 1
        else:
            for i in range(max(b - 1, 0), e):
                if mic_t[i] < 0:
                    mic_t[i] = km * PKT
                km += 1
    return pc_t, mic_t


def make_html(path, s, m, lab, epos, econf, title="", row=1400, marks=()):
    n = len(lab)
    lab = np.asarray(lab).astype(int)
    pc_t, mic_t = _track_times(lab, n)
    ch = np.flatnonzero(np.diff(lab)) + 1
    st, en = np.r_[0, ch], np.r_[ch, n]
    longruns = [[int(b), int(e)] for b, e in zip(st[1:-1], en[1:-1]) if e - b >= 90]
    data = {
        "n": n, "row": row, "title": title, "pkt": PKT,
        "s": [round(float(x), 2) for x in np.minimum(s, 3.0)],
        "m": [round(float(x), 1) for x in m],
        "lab": lab.tolist(),
        "pc": [round(float(x), 2) for x in pc_t],
        "mic": [round(float(x), 2) for x in mic_t],
        "ep": [int(x) for x in epos], "ec": [round(float(x), 2) for x in econf],
        "long": longruns, "marks": [list(x) for x in marks],
    }
    with open(path, "w", encoding="utf-8") as f:
        f.write(_PAGE.replace("__DATA__", json.dumps(data, separators=(",", ":"))))
    return path


_PAGE = r"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>График разделения</title>
<style>
:root{--bg:#fff;--fg:#1d2733;--mut:#6b7785;--pc:#cfe0ff;--mic:#ffe1c2;--s:#c2255c;--m:#0b7285;--g:#2f9e44;--y:#e8a400;--r:#e03131;--p:#7048e8}
@media(prefers-color-scheme:dark){:root{--bg:#14181d;--fg:#e6ebf1;--mut:#97a3b1;--pc:#25406e;--mic:#6b4519;--s:#ff6b9a;--m:#3bc9db;--g:#51cf66;--y:#fcc419;--r:#ff6b6b;--p:#b197fc}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px system-ui,sans-serif}
header{padding:12px 16px;border-bottom:1px solid #8884;position:sticky;top:0;background:var(--bg);z-index:3}
h1{font-size:16px;margin:0 0 6px}.lg span{display:inline-block;margin-right:14px;color:var(--mut)}
.lg i{display:inline-block;width:12px;height:12px;vertical-align:-1px;margin-right:4px;border-radius:2px}
#wrap{padding:8px 16px 40px;overflow-x:auto}canvas{display:block;margin:0 0 6px}
#tip{position:fixed;pointer-events:none;background:#000d;color:#fff;padding:6px 8px;border-radius:6px;font-size:12px;white-space:pre;display:none;z-index:5}
</style></head><body>
<header><h1 id="t"></h1><div class="lg">
<span><i style="background:var(--pc)"></i>ПК</span><span><i style="background:var(--mic)"></i>микрофон</span>
<span><i style="background:var(--s)"></i>s: различие каналов (ПК моно ≈ 0,3, микрофон ≈ 0,45, стерео ≫ 1)</span>
<span><i style="background:var(--m)"></i>m: громкость (логарифм)</span>
<span><i style="background:var(--g)"></i>граница надёжная</span><span><i style="background:var(--y)"></i>средняя</span>
<span><i style="background:var(--r)"></i>сомнительная</span><span><i style="border:2px solid var(--p)"></i>двойной блок (90+ пакетов)</span><span id="mk"></span>
</div></header><div id="wrap"></div><div id="tip"></div>
<script>
const D=__DATA__;const W=D.row,RH=118,TOP=16,LB=14,SH=44,MH=44;
document.getElementById('t').textContent=D.title||'График разделения';
const css=getComputedStyle(document.documentElement);const C=k=>css.getPropertyValue('--'+k).trim();
const rows=Math.ceil(D.n/W),wrap=document.getElementById('wrap'),tip=document.getElementById('tip');
const edge=new Map();D.ep.forEach((p,i)=>edge.set(p,D.ec[i]));
function fmt(t){if(t<0)return'—';const m=Math.floor(t/60),s=t-60*m;return m+':'+s.toFixed(2).padStart(5,'0')}
const cv=[];
for(let r=0;r<rows;r++){const c=document.createElement('canvas');c.width=W;c.height=RH;c.style.width=W+'px';wrap.appendChild(c);cv.push(c);draw(c,r)}
function draw(c,r){const x=c.getContext('2d'),a=r*W,b=Math.min(D.n,a+W);
x.fillStyle=C('fg');x.font='11px system-ui';x.fillText('исходник '+fmt(a*D.pkt),0,11);
for(let i=a;i<b;i++){x.fillStyle=D.lab[i]?C('pc'):C('mic');x.fillRect(i-a,TOP,1,LB)}
x.strokeStyle='#8886';x.strokeRect(0,TOP+LB+2,W,SH);x.strokeRect(0,TOP+LB+SH+6,W,MH);
// s lane: linear 0.2..0.6, stereo clipped to top
const sy=v=>{v=Math.min(Math.max(v,0.2),0.6);return TOP+LB+2+SH-(v-0.2)/0.4*SH};
x.strokeStyle=C('s');x.lineWidth=1;x.beginPath();for(let i=a;i<b;i++){const v=D.s[i];const y=v>0.6?TOP+LB+2:sy(v);i==a?x.moveTo(0,y):x.lineTo(i-a,y)}x.stroke();
// m lane: log 0.3..3000
const my=v=>{const t=(Math.log10(Math.max(v,0.3))+0.52)/4.0;return TOP+LB+SH+6+MH-Math.min(1,t)*MH};
x.strokeStyle=C('m');x.beginPath();for(let i=a;i<b;i++){const y=my(D.m[i]);i==a?x.moveTo(0,y):x.lineTo(i-a,y)}x.stroke();
for(const [p,cf] of edge){if(p<a||p>=b)continue;x.strokeStyle=cf>=0.5?C('g'):cf>=0.2?C('y'):C('r');x.lineWidth=1;x.beginPath();x.moveTo(p-a+.5,TOP);x.lineTo(p-a+.5,TOP+LB+SH+MH+8);x.stroke()}
for(const [ma,mb,mt] of D.marks){if(mb<=a||ma>=b)continue;x.fillStyle=mt==1?'#e03131aa':'#f08c00aa';x.fillRect(Math.max(ma,a)-a,RH-6,Math.min(mb,b)-Math.max(ma,a),5)}
x.lineWidth=2;x.strokeStyle=C('p');for(const [lb,le] of D.long){if(le<=a||lb>=b)continue;x.strokeRect(Math.max(lb,a)-a,TOP-3,Math.min(le,b)-Math.max(lb,a),LB+6)}
}
wrap.addEventListener('mousemove',e=>{const c=e.target;if(c.tagName!=='CANVAS'){tip.style.display='none';return}
const r=cv.indexOf(c),rc=c.getBoundingClientRect(),i=Math.min(D.n-1,r*W+Math.floor(e.clientX-rc.left));
tip.textContent='исходник '+fmt(i*D.pkt)+'  (пакет '+i+')\nдорожка ПК '+fmt(D.pc[i])+'\nдорожка микрофона '+fmt(D.mic[i])+'\nметка: '+(D.lab[i]?'ПК':'микрофон')+'   s='+D.s[i]+'  m='+D.m[i];
tip.style.display='block';tip.style.left=Math.min(innerWidth-300,e.clientX+14)+'px';tip.style.top=(e.clientY+14)+'px'});
wrap.addEventListener('mouseleave',()=>tip.style.display='none');
</script></body></html>"""
