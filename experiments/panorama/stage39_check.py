"""展望図の実証 段階3.9 3.5 の確かめ: 3 通りの画面(幅 390 × 高さ 844・幅 844 × 高さ 390・幅 1280)で画像と機械の数。

headless の Edge は窓の幅を 504px より狭くできず、高さもブラウザの枠のぶん短くなる(段階3.8 と準備で確かめた)ので、
どの大きさも「その大きさの iframe の中でページを開く」形で撮る。iframe の中の innerWidth・innerHeight を毎回書き出し、
頼んだ大きさと違えば、その結果は失敗とする。

機械の確かめ(指示書 3.5。iframe の外のページから、iframe の中の DOM を読む。--allow-file-access-from-files):
 1. ページが横にはみ出していない(scrollWidth <= innerWidth)
 2. せまい画面で、図の全体(名前の段から方位の目盛りまで)が図の枠の中
 3. 横向き(高さ 390)で、ボタンの列と図の山並み(いちばん下の層の下の端)が、上から 250px の中
 4. 名前の文字の大きさが、画面上で 10px 以上
 5. 見えている百名山と 76 座の名前が、全部出ている(出ていない数)
 6. 名前どうしの重なり・名前と引き出し線の重なりの数
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c2  # noqa: E402
import stage36_run as r6  # noqa: E402

SIZES = (("p390", 390, 844), ("l844", 844, 390), ("w1280", 1280, 800))
ACTIONS = (("open", []), ("zoom20", ["button[data-deg='20']"]), ("zoomb", None),
           ("next2", ["button[data-mv='1']", "button[data-mv='1']"]))
OTHER_ZOOM = {"p390": ["button[data-deg='90']"], "l844": ["button[data-deg='45']"]}
LAND_TOP_PX = 250

MEASURE_JS = r"""
function measure(w,d){
 var r={inner:[w.innerWidth,w.innerHeight],scrollW:d.documentElement.scrollWidth};
 r.c1_no_overflow=r.scrollW<=w.innerWidth;
 var D=w.__p39,vp=d.getElementById('vp'),vr=vp.getBoundingClientRect(),svg=vp.querySelector('svg');
 r.mode=D.cur.mode;r.deg=D.cur.deg;r.span_deg=D.cur.span_deg;r.layout_deg=D.cur.layout_deg;r.az=Math.round(D.cur.az*10)/10;
 var b=d.querySelector('.stbar button[aria-pressed=true]');r.state=b?b.getAttribute('data-st'):null;
 var g=svg.querySelector('g.wxn[data-st="'+r.state+'"]');
 var ctm=svg.getScreenCTM();r.scale=Math.round(ctm.a*1000)/1000;
 var inview=function(x){return x>=vr.left&&x<=vr.right};
 var miss=0,small=0,outside=0,minfs=99,names=[],need=0;
 [].slice.call(svg.querySelectorAll('g.pk')).forEach(function(p){
  var i=+p.getAttribute('data-i'),c=p.querySelector('circle').getBoundingClientRect(),cx=(c.left+c.right)/2;
  if(!inview(cx))return;var t=D.items[i].t;var tx=g?g.querySelector('text[data-i="'+i+'"]'):null;
  var shown=tx&&w.getComputedStyle(tx).display!=='none';
  if(t<2){need++;if(!shown)miss++}
 });
 var texts=g?[].slice.call(g.querySelectorAll('text[data-i]')):[];
 texts.forEach(function(t){if(w.getComputedStyle(t).display==='none')return;var q=t.getBoundingClientRect();
  if(q.right<vr.left||q.left>vr.right)return;
  var fs=parseFloat(w.getComputedStyle(t).fontSize)*ctm.a;minfs=Math.min(minfs,fs);if(fs<10-1e-6)small++;
  if(q.top<vr.top-0.5||q.bottom>vr.bottom+0.5)outside++;
  var l=svg.querySelector('g.pk[data-i="'+t.getAttribute('data-i')+'"] line');
  var sh=(q.bottom-q.top)*0.18;names.push({i:+t.getAttribute('data-i'),l:q.left,r:q.right,t:q.top+sh,b:q.bottom-sh});});
 var nn=0,nl=0;
 for(var a=0;a<names.length;a++){for(var c=a+1;c<names.length;c++){var A=names[a],B=names[c];
  if(A.l<B.r&&B.l<A.r&&A.t<B.b&&B.t<A.b)nn++}}
 var leads=[].slice.call(svg.querySelectorAll('g.pk')).map(function(p){var l=p.querySelector('line');
  if(!l||w.getComputedStyle(l).display==='none')return null;var q=l.getBoundingClientRect();
  return {i:+p.getAttribute('data-i'),x:(q.left+q.right)/2,t:q.top,b:q.bottom}}).filter(function(x){return x&&inview(x.x)});
 names.forEach(function(A){leads.forEach(function(L){if(L.i===A.i)return;if(L.x>A.l&&L.x<A.r&&L.t<A.b-1&&L.b>A.t+1)nl++})});
 var ticks=[].slice.call(svg.querySelectorAll('text.tickt')).filter(function(t){return w.getComputedStyle(t).display!=='none'})
  .map(function(t){return t.getBoundingClientRect()}).filter(function(q){return q.right>vr.left&&q.left<vr.right});
 var tb=0;ticks.forEach(function(q){if(q.bottom>vr.bottom+0.5||q.top<vr.top-0.5)tb++});
 r.c2_names_outside=outside;r.c2_ticks_outside=tb;r.c2_n_ticks=ticks.length;
 r.c4_min_font=Math.round(minfs*10)/10;r.c4_small=small;r.c5_missing=miss;r.c5_required_in_view=need;r.c6_name_name=nn;r.c6_name_lead=nl;
 r.n_names_in_view=names.length;
 var ctl=d.querySelector('.ctl').getBoundingClientRect();r.ctl_bottom=Math.round(ctl.bottom);
 r.ridge_bottom=Math.round(ctm.f+D.base*ctm.d);r.frame_bottom=Math.round(d.getElementById('frame').getBoundingClientRect().bottom);
 r.vp=[Math.round(vr.left),Math.round(vr.top),Math.round(vr.width),Math.round(vr.height)];
 var cr=d.querySelector('.credit39').getBoundingClientRect();r.credit_in_frame=cr.bottom<=d.getElementById('frame').getBoundingClientRect().bottom+0.5&&cr.top>=vr.bottom-0.5;
 r.credit_font=parseFloat(w.getComputedStyle(d.querySelector('.credit39')).fontSize);
 r.c3_land_ok=(r.ctl_bottom<=__LAND__)&&(r.ridge_bottom<=__LAND__);
 return r}
"""


def _host(page, w, h, frag, clicks, host_path):
    src = "file:///" + os.path.abspath(page).replace("\\", "/") + frag
    acts = json.dumps(clicks)
    js = MEASURE_JS.replace("__LAND__", str(LAND_TOP_PX))
    with open(host_path, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0;background:#888">'
                 f'<iframe id="f" src="{src}" width="{w}" height="{h}" style="border:0;display:block"></iframe>'
                 f'<pre id="res">pending</pre><script>{js}'
                 f'var f=document.getElementById("f"),acts={acts};'
                 f'f.addEventListener("load",function(){{setTimeout(function(){{var d=f.contentDocument;'
                 f'acts.forEach(function(s){{var b=d.querySelector(s);if(b)b.click()}});'
                 f'setTimeout(function(){{try{{document.getElementById("res").textContent=JSON.stringify(measure(f.contentWindow,d))}}'
                 f'catch(e){{document.getElementById("res").textContent="ERR "+e}}}},300)}},300)}});</script></body></html>')
    return host_path


def _edge(args, timeout=60):
    exe = r6.browser()
    try:
        return subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                               "--hide-scrollbars", "--allow-file-access-from-files", "--virtual-time-budget=4000"] + args,
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def check_one(page, shots_dir, size, action, frag=""):
    from PIL import Image
    nm, w, h = size
    an, clicks = action
    os.makedirs(shots_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(page))[0]
    host = _host(page, w, h, frag, clicks, os.path.join(shots_dir, f"_{base}_{nm}_{an}.html"))
    url = "file:///" + os.path.abspath(host).replace("\\", "/")
    p = _edge([f"--window-size={max(w + 20, 600)},{h + 400}", "--dump-dom", url])
    res = {"size": nm, "action": an}
    if p is None:
        res["error"] = "60 秒で打ち切った"
        return res
    m = re.search(r'<pre id="res">(.*?)</pre>', p.stdout.decode("utf-8", "replace"), re.S)
    txt = m.group(1) if m else "?"
    try:
        res.update(json.loads(txt.replace("&quot;", '"').replace("&amp;", "&")))
    except ValueError:
        res["error"] = txt[:300]
        return res
    res["size_ok"] = res.get("inner") == [w, h]
    png = os.path.join(shots_dir, f"{base}_{nm}_{an}.png")
    if os.path.exists(png):
        os.remove(png)
    p2 = _edge([f"--window-size={max(w + 20, 600)},{h + 200}", f"--screenshot={os.path.abspath(png)}", url])
    if p2 is not None and os.path.exists(png):
        Image.open(png).crop((0, 0, w, h)).save(png)
        res["png"] = os.path.basename(png)
    return res


def check_page(page, shots_dir, sizes=SIZES, actions=ACTIONS):
    os.makedirs(shots_dir, exist_ok=True)
    out = []
    for size in sizes:
        for action in actions:
            if size[0] == "w1280" and action[0] in ("zoom20", "zoomb"):
                continue
            if action[1] is None:
                action = (action[0], OTHER_ZOOM[size[0]])
            out.append(check_one(page, shots_dir, size, action))
    return out


def summarize(results):
    """3.5 の 6 つの確かめを、大きさごとにまとめる。"""
    agg = {}
    for x in results:
        a = agg.setdefault(x["size"], {"n": 0, "size_ok": 0, "c1_overflow": 0, "c2_outside": 0, "c3_land_fail": 0,
                                       "c4_min_font": 99.0, "c5_missing": 0, "c6_name_name": 0, "c6_name_lead": 0,
                                       "errors": 0})
        a["n"] += 1
        if "error" in x:
            a["errors"] += 1
            continue
        a["size_ok"] += bool(x.get("size_ok"))
        a["c1_overflow"] += not x["c1_no_overflow"]
        if x["mode"] == "narrow":
            a["c2_outside"] += x["c2_names_outside"] + x["c2_ticks_outside"]
        if x["size"] == "l844":
            a["c3_land_fail"] += not x["c3_land_ok"]
        a["c4_min_font"] = min(a["c4_min_font"], x["c4_min_font"])
        a["c5_missing"] += x["c5_missing"]
        a["c6_name_name"] += x["c6_name_name"]
        a["c6_name_lead"] += x["c6_name_lead"]
    return agg


def check_folder(folder, names=None, sizes=SIZES, actions=ACTIONS):
    sd = os.path.join(folder, "_check")
    res = {}
    old = os.path.join(sd, "check.json")
    if os.path.exists(old):
        with open(old, encoding="utf-8") as fh:
            res = json.load(fh)
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".html") or fn.startswith("_") or fn == "index.html":
            continue
        key = os.path.splitext(fn)[0]
        if names and key not in [n.lower() for n in names]:
            continue
        res[key] = check_page(os.path.join(folder, fn), sd, sizes, actions)
        print(key, json.dumps(summarize(res[key]), ensure_ascii=False), flush=True)
    c2.dump(res, os.path.join(sd, "check.json"))
    return {k: summarize(v) for k, v in res.items() if not names or k in [n.lower() for n in names]}
