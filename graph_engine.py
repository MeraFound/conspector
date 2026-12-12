"""Mathematically accurate samples, handwritten-looking raster plots on clear background.

Graph only: intentional bounded stroke variation does not change calculations.
No real-user photography is changed; `drawer` composites this transparent layer.
"""
from __future__ import annotations
import re
import math
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from plot_lock import locked_plot
from safe_expr import ExprError, compile_expr, evaluate

_RANGE_RE = re.compile(r"[;,]?\s*x\s*(?:in|∈|=)?\s*[\[(]\s*([^;\]\)]+?)\s*[;,]\s*([^;\]\)]+?)\s*[\])]\s*$", re.I)
GRAPH_COLORS={'graphite':(73,76,81),'blue':(53,78,128),'red':(142,80,77),'green':(66,112,91)}


def _split_funcs(s: str) -> list[str]:
    parts, depth, cur=[],0,''
    for ch in s:
        if ch in '([': depth+=1
        elif ch in ')]': depth-=1
        if ch in ',;' and depth==0:
            parts.append(cur);cur=''
        else:cur+=ch
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def parse_request(text: str) -> tuple:
    xmin,xmax=-10.,10.
    match=_RANGE_RE.search(text.strip())
    if match:
        try:
            xmin=float(evaluate(match.group(1),np.array([0.]))[0]);xmax=float(evaluate(match.group(2),np.array([0.]))[0])
            text=text[:match.start()]
        except (ExprError,ValueError,TypeError):pass
    if not np.isfinite([xmin,xmax]).all() or not 1e-6<xmax-xmin<=1e4:
        xmin,xmax=-10.,10.
    return _split_funcs(text)[:4],xmin,xmax


def _font(size:int):
    candidates=[Path(__file__).resolve().parent/'data'/'fonts'/'mera.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    for p in candidates:
        try:
            if p.exists(): return ImageFont.truetype(str(p),size)
        except (OSError,ValueError):continue
    return ImageFont.load_default()


def _ticks(lo:float,hi:float,num:int=6):
    rng=hi-lo
    if not np.isfinite(rng) or rng<=0: return []
    raw=rng/num
    mag=10.**math.floor(math.log10(raw))
    unit=min((1,2,2.5,5,10),key=lambda x:abs(x*mag-raw))*mag
    start=math.ceil(lo/unit)*unit
    vals=[]
    for j in range(24):
        v=start+j*unit
        if v>hi+1e-9:break
        vals.append(float(v))
    return vals


def _label(v:float)->str:
    if abs(v)<1e-9:return '0'
    return f'{v:.3g}'


def _sketch_stroke(draw:ImageDraw.ImageDraw, points:list, rgb:tuple, *,seed:int,
                   weight:int=2, alpha:int=116, wobble:float=0.65):
    """Bounded human-pencil imperfection: subpixel to ~1px; never randomize data."""
    if len(points)<2:return
    rng=np.random.default_rng(seed)
    raw=np.asarray(points,dtype=np.float64)
    # Random smooth perturbation vanishes at ends to preserve intersections.
    noise=rng.normal(0,wobble,size=len(points))
    if len(noise)>=9:noise=np.convolve(noise,np.ones(9)/9,mode='same')*2.0
    noise=np.clip(noise,-1.2,1.2)
    raw[:,1]+=noise
    for j in range(1,len(raw)):
        opacity=max(56,min(224,int(alpha+rng.normal(0,14))))
        p=(*raw[j-1],*raw[j])
        draw.line(p,fill=(*rgb,opacity),width=max(1,weight+int(rng.random()<0.07)))


@locked_plot
def generate_function_graph(request:str,color_mode:str='graphite')->Image.Image|None:
    try:
        exprs,xmin,xmax=parse_request(request)
        funs=[compile_expr(e) for e in exprs]
        if not funs:return None
    except (ExprError,ValueError,TypeError):return None
    x=np.linspace(xmin,xmax,1050,dtype=np.float64)
    yy=[]
    for f in funs:
        try:
            with np.errstate(divide='ignore',invalid='ignore',over='ignore'):
                v=np.asarray(f(x),dtype=np.float64)
                if v.shape!=x.shape:v=np.broadcast_to(v,x.shape).copy()
                else:v=v.copy()
            v[~np.isfinite(v)|(np.abs(v)>1e8)]=np.nan
            yy.append(v)
        except (ValueError,TypeError,FloatingPointError):return None
    finite=[y[np.isfinite(y)] for y in yy]
    good=[v for v in finite if len(v)]
    if not good:return None
    concat=np.concatenate(good)
    low,high=(np.percentile(concat,[3,97]) if len(concat)>20 else (concat.min(),concat.max()))
    low=min(low,0.);high=max(high,0.)
    if high-low<1e-6:low,high=low-1.,high+1.
    pad=.12*(high-low)
    ymin,ymax=low-pad,high+pad
    W,H=1020,620
    bx0,by0,bx1,by1=110,60,W-45,H-80
    def tx(q):return bx0+(q-xmin)/(xmax-xmin)*(bx1-bx0)
    def ty(q):return by1-(q-ymin)/(ymax-ymin)*(by1-by0)
    img=Image.new('RGBA',(W,H),(0,0,0,0));dr=ImageDraw.Draw(img,'RGBA')
    graphite=GRAPH_COLORS['graphite']
    rngseed=int(hashlib.sha256(request.encode('utf-8')).hexdigest()[:8],16)
    xaxis=0 if ymin<=0<=ymax else ymin
    yaxis=0 if xmin<=0<=xmax else xmin
    x0=tx(yaxis);y0=ty(xaxis)
    # axes resemble lightly sketched straightedge, not perfect printed lines
    _sketch_stroke(dr,[(bx0+(bx1-bx0)*k/70,y0) for k in range(71)],graphite,seed=rngseed+1,weight=3,alpha=205,wobble=.44)
    _sketch_stroke(dr,[(x0,by0+(by1-by0)*k/65) for k in range(66)],graphite,seed=rngseed+2,weight=3,alpha=205,wobble=.38)
    # small arrow marks on positive axes
    for coords in [[(bx1-12,y0-5),(bx1,y0),(bx1-12,y0+5)],[(x0-5,by0+11),(x0,by0),(x0+5,by0+11)]]:
        dr.line(coords,fill=(*graphite,140),width=2,joint='curve')
    number_font=_font(30)
    tag_font=_font(32)
    for i,v in enumerate(_ticks(xmin,xmax)):
        xpix=tx(v)
        if xpix<bx0+5 or xpix>bx1-5:continue
        dr.line([(xpix,y0-4),(xpix,y0+4)],fill=(*graphite,180),width=2)
        if abs(v)<1e-9 and abs(xaxis)<1e-8:continue
        dr.text((xpix,y0+10),_label(v),anchor='mt',font=number_font,fill=(*graphite,213))
    for v in _ticks(ymin,ymax):
        p=ty(v)
        if p<by0+3 or p>by1-3:continue
        dr.line([(x0-4,p),(x0+4,p)],fill=(*graphite,180),width=2)
        if abs(v)<1e-9:continue
        dr.text((x0-9,p),_label(v),anchor='rm',font=number_font,fill=(*graphite,213))
    dr.text((bx1-12,y0-15),'x',font=tag_font,fill=(*graphite,213))
    dr.text((x0+10,by0+2),'y',font=tag_font,fill=(*graphite,213))
    colors=[GRAPH_COLORS['blue'],GRAPH_COLORS['red'],GRAPH_COLORS['green'],GRAPH_COLORS['graphite']] if color_mode=='color' else [GRAPH_COLORS.get(color_mode,graphite)]*4
    for i,y in enumerate(yy):
        # avoid artificial connection across poles and out-of-range values
        points=[];n=0
        def flush():
            nonlocal n,points
            if len(points)>=2:
                _sketch_stroke(dr,points,colors[i],seed=rngseed+100+i*100+n,weight=5,alpha=213,wobble=.85)
                n+=1
            points=[]
        last_y=None
        for xv,yv in zip(x,y):
            if not np.isfinite(yv) or yv<ymin or yv>ymax or (last_y is not None and abs(yv-last_y)>.20*(ymax-ymin)):
                flush()
            if np.isfinite(yv) and ymin<=yv<=ymax:
                points.append((tx(xv),ty(yv)))
            last_y=yv if np.isfinite(yv) else None
        flush()
    if len(exprs)>1:
        font=_font(27)
        # handwritten-style legend within top whitespace, not over data
        for i,e in enumerate(exprs):
            col=colors[i];yy0=16+i*29
            dr.line([(bx0+i*200,yy0+12),(bx0+33+i*200,yy0+12)],fill=(*col,137),width=3)
            dr.text((bx0+41+i*200,yy0),f'y={e[:12]}',font=font,fill=(*col,200))
    return img
