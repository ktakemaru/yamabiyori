"""展望図の実証 段階3.9 第1部: スマートフォンでもパソコンでも見られるページ(指示書 3 章)。

- せまい画面(幅 900px 未満。仮): 図は画面の幅に収まる。縮尺のボタン(広く 90°・標準 45°・拡大 20°)・◀▶(画面の半分)・
  指でなぞる・方角のボタン。名前は画面上で読める大きさのまま、縮尺と幅の区切りごとに前もって計算した置き方(stage39_layout)で置き直す。
- 広い画面(幅 900px 以上): これまでの形(全周を横に送る)。名前の位置もこれまでのまま。
- 出典は、図の枠の中の下の端に、いつも見える小さい字で(3.3)。長い説明は「図の見方」へ。
- 外の読み込み(フォント・スクリプト・画像)はしない。
"""
from __future__ import annotations

import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_draw as dw  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage39_layout as lay  # noqa: E402

CREDIT_TILES = "地理院タイル(標高タイル)を加工して作成"
CREDIT_1003 = "「日本の主な山岳標高」(国土地理院)をもとに作成"
CREDIT_1003_PARTIAL = "山の名前は一部だけです(「日本の主な山岳標高」が手元に無いため)"
CREDIT_WEATHER = "気象データ: Open-Meteo(気象庁 MSM ほか)"
CREDIT_OSM = "© OpenStreetMap contributors"
CREDIT_NOTE = "予報にもとづく目安です(答え合わせは少数)。縦は横の 1.5 倍"

CREDIT_RE = re.compile(r'<text x="12" y="[\d.]+" class="credit">.*?</text>', re.S)
PEAK_RE = re.compile(r'<g><title>([^<]*)</title><line ([^>]*?)class="lead ([^"]*)"/><circle ([^>]*?)class="dot ([^"]*)"/></g>')
WXN_RE = re.compile(r'(<g class="wx wxn" data-st="[^"]+"[^>]*>)(.*?)(</g>)', re.S)
NAME_T_RE = re.compile(r'<text ([^>]*)>(.*?)</text>', re.S)
TAG_RE = re.compile(r"<[^>]+>")
ATTR_RE = r'{}="([\d.\-]+)"'


def credit_lines(osm_used: bool, gsi_partial: bool = False):
    a = [CREDIT_TILES, CREDIT_1003_PARTIAL if gsi_partial else CREDIT_1003, CREDIT_WEATHER]
    if osm_used:
        a.append(CREDIT_OSM)
    return [" / ".join(a), CREDIT_NOTE]


def _attr(s, name):
    m = re.search(ATTR_RE.format(name), s)
    return float(m.group(1)) if m else None


def annotate_svg(svg: str):
    """図の SVG に、名前と点の対応(data-i)を付け、SVG の中の出典の行を外す。
    返り値: (svg, items)。items は stage39_layout.layout_names に渡す形と、点の位置。"""
    svg = CREDIT_RE.sub("", svg)
    dots = []

    def pk(mo):
        title, line_attrs, lcls, circ_attrs, ccls = mo.groups()
        i = len(dots)
        dots.append({"x": _attr(circ_attrs, "cx"), "y": _attr(circ_attrs, "cy"), "cls": ccls})
        return (f'<g class="pk" data-i="{i}"><title>{title}</title><line {line_attrs}class="lead {lcls}"/>'
                f'<circle {circ_attrs}class="dot {ccls}"/></g>')
    svg = PEAK_RE.sub(pk, svg)
    texts = [[] for _ in dots]

    def grp(mo):
        head, body, tail = mo.groups()
        n = [0]

        def tx(m2):
            i = n[0]
            n[0] += 1
            if i < len(texts):
                texts[i].append(html.unescape(TAG_RE.sub("", m2.group(2))))
            return f'<text data-i="{i}" {m2.group(1)}>{m2.group(2)}</text>'
        return head + NAME_T_RE.sub(tx, body) + tail
    svg = WXN_RE.sub(grp, svg)
    items = []
    for i, d in enumerate(dots):
        tier = 0 if "大" in d["cls"] else 1 if "中" in d["cls"] else 2
        items.append({"x": d["x"], "y": d["y"], "tier": tier, "texts": texts[i] or [""]})
    return svg, items


def layouts_for(items):
    """{段の上限: {縮尺: {幅の区切り: [[段, 置き方の番号], ...]}}}。段の上限は縦向き(MAX_ROWS)と横向き(LAND_MAX_ROWS)。"""
    out = {}
    for mx in (lay.MAX_ROWS, lay.LAND_MAX_ROWS):
        out[str(mx)] = {}
        for deg in lay.ZOOMS:
            out[str(mx)][str(deg)] = {}
            for wb in lay.WIDTH_BUCKETS:
                L = lay.layout_names(items, deg, wb, max_rows=mx)
                out[str(mx)][str(deg)][str(wb)] = [[r, lay.ANCHORS.index(a)] for r, a in zip(L["rows"], L["anc"])]
    return out


def open_dirs(peaks, viewer_is_fuji, wide_px=1280):
    res = {}
    for key, win in (("90", 90.0), ("45", 45.0), ("20", 20.0),
                     ("wide", (wide_px - 32) / 24.0)):
        az, n, has_f, rule = lay.open_direction39(peaks, win, viewer_is_fuji)
        res[key] = {"az": round(az, 1), "n": n, "fuji": has_f, "rule": rule}
    return res


CSS39 = """
main.p39{max-width:none;padding:6px 8px 16px}
.ctl{display:block}
.ctl .stbar,.ctl .navbar{display:flex;flex-wrap:nowrap;gap:4px;margin:0 0 4px}
.ctl button{flex:1 1 0;min-width:0;min-height:38px;padding:2px 4px;border:1px solid var(--line);border-radius:8px;
 background:var(--card);color:var(--fg);font-size:14px;line-height:1.1;cursor:pointer;white-space:nowrap;overflow:hidden}
.ctl button small{display:block;font-size:10px;color:var(--mut)}
.ctl button[aria-pressed=true]{background:var(--sub);border-color:var(--sub);color:#fff}
.ctl button[aria-pressed=true] small{color:#fff}
.ctl button:disabled{opacity:.45;cursor:not-allowed}
.ctl .sep{flex:0 0 4px}
#frame{position:relative;background:var(--card);border:1px solid var(--line);border-radius:8px;margin:0 0 6px;overflow:hidden}
#vp{overflow:hidden;touch-action:pan-y;user-select:none;-webkit-user-select:none}
#vp svg{display:block}
body.narrow #vp svg{width:100%;height:auto}
body.narrow #vp text.tier{display:none}
body.wide #vp{overflow-x:auto;touch-action:auto}
body.wide #vp svg{max-width:none}
body.wide .zoomb{display:none}
body.wide .ctl{display:flex;flex-wrap:wrap;gap:10px}body.wide .ctl button{flex:0 0 auto;min-width:60px;padding:2px 12px;min-height:40px}
.credit39{font-size:10.5px;line-height:1.35;color:var(--mut);padding:1px 6px 3px;border-top:1px solid var(--line);background:var(--card)}
.credit39 div{overflow-wrap:anywhere}
.vstate{margin:2px 0;font-size:13px;color:var(--fg);overflow-wrap:anywhere}
.opendir{font-size:12px;color:var(--mut);margin:0 0 4px}
h1.t39{font-size:17px;margin:6px 0 2px}
details.howto{margin:8px 0}details.howto summary{cursor:pointer;font-size:14px;color:var(--sub);min-height:40px;display:flex;align-items:center}
@media (orientation:landscape) and (max-height:500px){
 body.narrow .ctl{display:flex;gap:6px;align-items:stretch}
 body.narrow .ctl .stbar,body.narrow .ctl .navbar{margin:0 0 3px}
 body.narrow .ctl .stbar{flex:5 1 0}body.narrow .ctl .navbar{flex:8 1 0}
 body.narrow .ctl button{min-height:34px;font-size:13px}
 body.narrow .ctl button small{display:none}
 main.p39{padding:4px 8px 12px}
}
"""

JS39 = r"""
(function(){
var D=JSON.parse(document.getElementById('p39data').textContent);
var svg=document.querySelector('#vp svg'),vp=document.getElementById('vp'),body=document.body;
var PX=D.px,X0=D.x0,FULL=D.full,SKY=D.sky,BASE=D.base,H=D.H;
var st=D.def,deg=null,az=null,mode=null;
var pk=[].slice.call(svg.querySelectorAll('g.pk')).map(function(g){var c=g.querySelector('circle'),l=g.querySelector('line');
 return {g:g,c:c,l:l,i:+g.getAttribute('data-i'),o:{r:c.getAttribute('r'),x1:l.getAttribute('x1'),x2:l.getAttribute('x2'),y1:l.getAttribute('y1'),y2:l.getAttribute('y2'),sw:l.style.strokeWidth}}});
var txt=[].slice.call(svg.querySelectorAll('g.wxn text[data-i]')).map(function(t){return {t:t,i:+t.getAttribute('data-i'),
 o:{x:t.getAttribute('x'),y:t.getAttribute('y'),a:t.getAttribute('text-anchor'),fs:t.style.fontSize,d:t.style.display}}});
var ticks=[].slice.call(svg.querySelectorAll('text.tickt')).map(function(t){return {t:t,o:{y:t.getAttribute('y'),fs:t.style.fontSize}}});
var near=[].slice.call(svg.querySelectorAll('text.nearlab')).map(function(t){return {t:t,o:{fs:t.style.fontSize,sw:t.style.strokeWidth}}});
var ov={w:svg.getAttribute('width'),h:svg.getAttribute('height'),vb:svg.getAttribute('viewBox')};
var FS=[13,11.5,10.5],ROWH=16,ANC=['middle','start','end'];
function bucket(W){var b=D.buckets[0];D.buckets.forEach(function(x){if(x<=W)b=x});return b}
function vw(){return vp.clientWidth||document.documentElement.clientWidth||360}
function restore(){svg.setAttribute('width',ov.w);svg.setAttribute('height',ov.h);svg.setAttribute('viewBox',ov.vb);
 pk.forEach(function(p){p.c.setAttribute('r',p.o.r);['x1','x2','y1','y2'].forEach(function(a){p.l.setAttribute(a,p.o[a])});p.l.style.strokeWidth=p.o.sw;p.l.style.display=''});
 txt.forEach(function(x){x.t.setAttribute('x',x.o.x);x.t.setAttribute('y',x.o.y);x.t.setAttribute('text-anchor',x.o.a);x.t.style.fontSize=x.o.fs;x.t.style.display=x.o.d});
 ticks.forEach(function(x){x.t.setAttribute('y',x.o.y);x.t.style.fontSize=x.o.fs;x.t.style.display=''});
 near.forEach(function(x){x.t.style.fontSize=x.o.fs;x.t.style.strokeWidth=x.o.sw})}
function layout(){
 var W=window.innerWidth||document.documentElement.clientWidth,m=W>=D.wideMin?'wide':'narrow';
 if(m!==mode){mode=m;body.classList.toggle('wide',m==='wide');body.classList.toggle('narrow',m==='narrow');
  if(m==='wide'){restore();if(az===null)az=D.open.wide.az;go();return}
  svg.removeAttribute('width');svg.removeAttribute('height');svg.setAttribute('preserveAspectRatio','xMinYMin meet');
  if(deg===null)deg=W>=D.openWideZoom?90:45;}
 if(mode==='wide'){go();return}
 if(az===null)az=D.open[String(deg)].az;
 var w=vw(),span=deg*PX,k=w/span,ldeg=deg,L,nr;
 var land=window.innerWidth>window.innerHeight,MX=String(land?D.landRows:D.maxRows);
 function pick(){L=D.layouts[MX][String(ldeg)][String(bucket(W))];nr=0;L.forEach(function(q){if(q[0]+1>nr)nr=q[0]+1})}
 pick();
 var ctlB=document.querySelector('.ctl').getBoundingClientRect().bottom,crH=document.querySelector('.credit39').getBoundingClientRect().height;
 var tgt=window.innerHeight-crH-28;if(land)tgt=Math.min(tgt,D.landH);
 for(var it=0;it<2;it++){var lab=7+(Math.max(nr,1)-1)*ROWH+14,kh=(tgt-ctlB-2-lab)/(BASE-SKY);
  if(kh>0&&k>kh){k=kh;span=w/k;var de=span/PX;ldeg=90;[20,45,90].forEach(function(z){if(z>=de&&z<ldeg)ldeg=z});if(de<=20)ldeg=20;pick()}}
 D.kcap=(span!==deg*PX);
 var rowH=ROWH/k;
 pk.forEach(function(p){var q=L[p.i],r=q[0],x=+D.items[p.i].x,y=+D.items[p.i].y,ty=SKY-7/k-r*rowH,a=ANC[q[1]];
  p.c.setAttribute('r',r<0?Math.max(1.6,1.6/k):Math.max(2.8,2.6/k));
  if(r<0){p.l.style.display='none'}else{p.l.style.display='';p.l.setAttribute('x1',x);p.l.setAttribute('x2',x);p.l.setAttribute('y1',ty+3/k);p.l.setAttribute('y2',y-3/k);p.l.style.strokeWidth=((D.items[p.i].t==0)?1:0.8)/k}
  p.ty=ty;p.a=a;p.r=r;p.x=x});
 txt.forEach(function(x){var p=pk[x.i];if(!p)return;var it=D.items[x.i];
  if(p.r<0){x.t.style.display='none';return}x.t.style.display='';
  x.t.setAttribute('x',p.a==='start'?p.x-5/k:p.a==='end'?p.x+5/k:p.x);x.t.setAttribute('y',p.ty);x.t.setAttribute('text-anchor',p.a);
  x.t.style.fontSize=(FS[it.t]/k)+'px'});
 var step=span/PX>=80?30:10;
 ticks.forEach(function(x){var a=Math.round((+x.t.getAttribute('x')-X0)/PX);x.t.style.display=(a%step===0)?'':'none';x.t.style.fontSize=(10/k)+'px';x.t.setAttribute('y',BASE+13/k)});
 near.forEach(function(x){x.t.style.fontSize=(10/k)+'px';x.t.style.strokeWidth=(3/k)+'px'});
 svg._top=SKY-7/k-(Math.max(nr,1)-1)*rowH-14/k;svg._h=BASE+18/k-svg._top;svg._span=span;svg._ldeg=ldeg;
 clampAz();pan();}
function clampAz(){if(mode!=='narrow')return;var h=(svg._span?svg._span/PX:deg)/2,lo=h-X0/PX,hi=(FULL-X0)/PX-h;az=Math.max(lo,Math.min(hi,az))}
function pan(){var x=X0+az*PX-svg._span/2;svg.setAttribute('viewBox',x.toFixed(1)+' '+svg._top.toFixed(1)+' '+svg._span.toFixed(1)+' '+svg._h.toFixed(1));D.cur={az:az,deg:deg,mode:mode,span_deg:Math.round(svg._span/PX*10)/10,layout_deg:svg._ldeg}}
function go(){if(mode==='wide'){vp.scrollLeft=Math.max(0,X0+az*PX-vp.clientWidth/2);D.cur={az:az,deg:null,mode:mode}}else{clampAz();pan()}}
function show(s){var b=document.querySelector('.stbar button[data-st="'+s+'"]');if(!b||b.disabled)return;st=s;
 document.querySelectorAll('.stbar button[data-st]').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});
 document.querySelectorAll('.wx[data-st],.wxt[data-st]').forEach(function(e){e.style.display=(e.getAttribute('data-st')===s)?(e instanceof SVGElement?'inline':''):'none'})}
function zoom(d){deg=d;document.querySelectorAll('button[data-deg]').forEach(function(b){b.setAttribute('aria-pressed',+b.getAttribute('data-deg')===d?'true':'false')});layout()}
function curAz(){if(mode==='wide')return (vp.scrollLeft+vp.clientWidth/2-X0)/PX;return az}
document.addEventListener('click',function(ev){var b=ev.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-st'))show(b.getAttribute('data-st'));
 else if(b.hasAttribute('data-az')){az=+b.getAttribute('data-az');go()}
 else if(b.hasAttribute('data-mv')){var half=mode==='wide'?vp.clientWidth/2/PX:svg._span/PX/2;az=curAz()+(+b.getAttribute('data-mv'))*half;go()}
 else if(b.hasAttribute('data-deg')){az=curAz();zoom(+b.getAttribute('data-deg'))}});
var drag=null;
vp.addEventListener('pointerdown',function(e){if(mode!=='narrow')return;drag={x:e.clientX,az:az};try{vp.setPointerCapture(e.pointerId)}catch(_){}});
vp.addEventListener('pointermove',function(e){if(!drag)return;az=drag.az-(e.clientX-drag.x)*(svg._span/PX)/vw();clampAz();pan()});
['pointerup','pointercancel'].forEach(function(n){vp.addEventListener(n,function(){drag=null})});
window.addEventListener('resize',function(){var a=curAz();layout();az=a;go()});
var h=location.hash,m=h.match(/st=([a-z0-9]+)/);if(m&&document.querySelector('.stbar button[data-st="'+m[1]+'"]'))st=m[1];
m=h.match(/deg=([0-9]+)/);if(m)deg=+m[1];
layout();m=h.match(/az=([0-9.]+)/);if(m){az=+m[1];go()}
show(st);
document.querySelectorAll('button[data-deg]').forEach(function(b){b.setAttribute('aria-pressed',+b.getAttribute('data-deg')===deg?'true':'false')});
window.__p39=D;
})();
"""


def nav_bar():
    dirs = "".join(f'<button type="button" data-az="{az:g}">{n}</button>'
                   for n, az in (("北", 360.0), ("東", 90.0), ("南", 180.0), ("西", 270.0)))
    zooms = "".join(f'<button type="button" class="zoomb" data-deg="{d}" aria-pressed="false">{lay.ZOOM_LABELS[d]}</button>'
                    for d in lay.ZOOMS)
    return (f'<div class="navbar" role="group" aria-label="方角と縮尺">'
            f'<button type="button" data-mv="-1" aria-label="左へ">◀</button>{dirs}'
            f'<button type="button" data-mv="1" aria-label="右へ">▶</button><span class="sep zoomb"></span>{zooms}</div>')


def time_bar(states, default, notes):
    out = []
    for st, label, _ in states:
        note = notes.get(st, "")
        dis = " disabled" if note == "予報なし" else ""
        sm = f"<small>{html.escape(note)}</small>" if note else ""
        lab = label.replace(" 時", "時")
        out.append(f'<button type="button" data-st="{st}" aria-pressed="{"true" if st == default else "false"}"{dis}'
                   f' title="{html.escape(label + (" " + note if note else ""))}">{html.escape(lab)}{sm}</button>')
    return f'<div class="stbar" role="group" aria-label="表示の切り替え">{"".join(out)}</div>'


def write_page39(path, *, svg, ch, peaks, states, default, notes, banners, title_base, title_suffix, intro, legend_html,
                 osm_used, viewer_is_fuji=False, gsi_partial=False, terrain_key=None, extra_how=""):
    """返り値: ページの情報(大きさ・開いたときの方角・名前の置き方の数)。"""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    svg2, items = annotate_svg(svg)
    W = ch["width"]
    H = ch["height"]
    top_sky = 24 * ch["rows"] + 14 + 8
    bottom = H - 44
    layouts = layouts_for(items)
    opens = open_dirs(peaks, viewer_is_fuji)
    data = {"px": 24.0, "x0": 20.0, "full": W, "sky": top_sky, "base": bottom, "H": H, "def": default,
            "items": [{"x": round(it["x"], 1), "y": round(it["y"], 1), "t": it["tier"]} for it in items],
            "layouts": layouts, "buckets": list(lay.WIDTH_BUCKETS), "open": opens, "wideMin": lay.WIDE_MIN_PX,
            "openWideZoom": lay.OPEN_WIDE_ZOOM_MIN_PX, "landH": lay.LAND_RIDGE_MAX_PX, "maxRows": lay.MAX_ROWS,
            "landRows": lay.LAND_MAX_ROWS}
    lines = credit_lines(osm_used, gsi_partial)
    credit = "".join(f"<div>{html.escape(x)}</div>" for x in lines)
    vs = "".join(
        f'<p class="vstate wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
        f'<b>視点の状態:</b> {html.escape(banners.get(st) or "とくになし")}</p>'
        for st, _, h in states if h and st in banners)
    if any(h is None for _, _, h in states):
        tst = [st for st, _, h in states if h is None][0]
        vs += (f'<p class="vstate wxt" data-st="{tst}"{"" if default == tst else " style=" + chr(34) + "display:none" + chr(34)}>'
               f'地形だけ(天気を重ねない図)</p>')
    spans = "".join(f'<span class="wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
                    f'{html.escape(title_suffix.get(st, ""))}</span>' for st, _, _ in states)
    o45, o90 = opens["45"], opens["90"]
    od = (f"開いたときの方角: 標準 {lay.dir_name(o45['az'])}(方位 {o45['az']:.0f}°)・広く {lay.dir_name(o90['az'])}"
          f"(方位 {o90['az']:.0f}°)。{o45['rule']}。")
    how = (f'<details class="howto"><summary>図の見方(凡例・注記・出典)</summary>'
           f'<p>操作: 時刻のボタンで雲が替わります(山と名前は動きません)。「◀」「▶」は画面の半分ずつ、図を指で横になぞっても動きます。'
           f'「広く」は画面の幅に 90°、「標準」は 45°、「拡大」は 20°(幅 {lay.WIDE_MIN_PX}px 以上の画面では、全周を横に送る形)。'
           f'赤 = 日本百名山、青 = ヤマビヨリの 76 座。「広く」ではそのほかの山は点だけ。</p>'
           f'{legend_html}{extra_how}'
           f'<p style="font-size:12px">出典: 国土地理院の標高タイル(地理院タイル)を加工して作成(視点から見上げた角度に変換)。'
           f'山名と標高は「日本の主な山岳標高」(国土地理院)をもとに作成(百名山・76 座との対応づけと呼び名を加工)。'
           f'気象データは Open-Meteo(気象庁 MSM、無い時間は ECMWF IFS 0.25)。'
           f'{"展望地は © OpenStreetMap contributors(ODbL)。" if osm_used else ""}'
           f'試作。縦は横の 1.5 倍に強調。計算で手前の山に隠れる山は名前を出していない。木・建物は計算に入らない。</p></details>')
    head = (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title_base)}</title>'
            f'<style>{dw.style(len(dw.DEFAULT_BANDS))}{d25.EXTRA_CSS}{CSS39}</style></head>')
    body = (f'<body class="narrow"><main class="p39">'
            f'<div class="ctl">{time_bar(states, default, notes)}{nav_bar()}</div>'
            f'<div id="frame"><div id="vp">{svg2}</div><div class="credit39">{credit}</div></div>'
            f'{vs}<h1 class="t39">{html.escape(title_base)}{spans}</h1><p class="opendir">{html.escape(od)}</p>{intro}{how}'
            f'<script type="application/json" id="p39data">{json.dumps(data, ensure_ascii=False)}</script>'
            f'<script>{JS39}</script></main></body></html>')
    s = head + body
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(s)
    ref = {}
    mine = {}
    for deg in lay.ZOOMS:
        for wb in (390, 844):
            L = lay.layout_names(items, deg, wb)
            R = lay.layout_reference(items, deg, wb)
            mine[f"{deg}_{wb}"] = dict(lay.count_conflicts(items, L), missing=lay.missing_required(items, L),
                                       rows=L["n_rows"])
            ref[f"{deg}_{wb}"] = dict(lay.count_conflicts(items, R, ascii_ratio=0.58), missing=lay.missing_required(items, R),
                                      rows=R["n_rows"])
    return {"file": os.path.basename(path), "size": os.path.getsize(path), "open": opens, "layout": mine,
            "layout_reference": ref, "n_items": len(items)}
