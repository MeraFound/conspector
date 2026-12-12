"""Photo-aligned handwriting compositing.

A real photograph is *not* a flat 2-D texture.  Estimate offsets of repeating
horizontal ruling independently across page width and height.  Warp ONLY ink,
not the photographed paper; use a multiplicative pigment model to preserve local
lighting. No invented 3-D geometry or claim that deep folds can be dewarped.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import cv2
from PIL import Image

@dataclass
class Surface:
    dx: np.ndarray        # (h_nodes, w_nodes) offsets in page pixels
    ys: np.ndarray
    xs: np.ndarray
    confidence: float
    dense: np.ndarray | None = None


def estimate_surface(image: Image.Image, pitch: float | None, bands: int=15, regions: int=7) -> Surface:
    w,h=image.size
    xs=np.linspace(0.11*w,0.89*w,bands,dtype=np.float32)
    ys=np.linspace(0.14*h,0.86*h,regions,dtype=np.float32)
    zeros=np.zeros((len(ys),len(xs)),dtype=np.float32)
    if pitch is None or not (20.0 < pitch < 115.0):
        return Surface(zeros,ys,xs,0.0)
    # Work on reduced size. Gaussian blur across x isolates horizontal rules;
    # vertical grid lines contribute approximately uniform column brightness.
    arr=np.asarray(image.convert('RGB'),np.float32)
    ink=255.0-np.min(arr,axis=2)
    p=float(pitch)
    profiles=[]
    for x in xs:
        q=ink[:,max(0,int(x)-24):min(w,int(x)+25)].mean(axis=1)
        q=cv2.GaussianBlur(q.reshape(-1,1),(1,0),1.25).flatten()
        q=cv2.GaussianBlur(q.reshape(-1,1),(1,0),0.7).flatten() if False else q
        low=cv2.GaussianBlur(q.reshape(-1,1),(1,0),max(5,p*0.27)).flatten()
        profiles.append(q-low)
    profiles=np.asarray(profiles,dtype=np.float32)
    # Match each vertical band to a central reference separately at various
    # y-heights. Periodicity makes shifts of +/- half a cell ambiguous; clamp
    # to 35% of a cell and reject low-confidence matches.
    cen=len(xs)//2
    offsets=np.zeros((len(ys),len(xs)),np.float32)
    correlations=[]
    lim=max(4,min(24,int(p*0.35)))
    for j,y in enumerate(ys):
        radius=int(min(4*p,0.11*h))
        lo=max(0,int(y)-radius);hi=min(h,int(y)+radius)
        if hi-lo < 3*p: continue
        ref=profiles[cen,lo:hi]
        sr=max(1,float(np.linalg.norm(ref)))
        for i in range(len(xs)):
            if i==cen: continue
            best=(-2.,0)
            cur=profiles[i]
            for shift in range(-lim,lim+1):
                loc=cur[lo+shift:hi+shift] if 0<=lo+shift and hi+shift<=h else None
                if loc is None:continue
                score=float(np.dot(ref,loc)/(sr*max(1,float(np.linalg.norm(loc)))))
                if score>best[0]:best=(score,shift)
            corr,shift=best
            if corr<0.19:
                shift=0
            else:
                correlations.append(corr)
            offsets[j,i]=shift
    # Robust smoothing avoids line jumps caused by high-frequency grid noise.
    offsets=cv2.GaussianBlur(offsets,(3,3),0.75)
    offsets=np.clip(offsets,-lim,lim)
    confidence=float(np.median(correlations)) if correlations else 0.0
    # At low confidence leave perfectly straight text, rather than inventing bends.
    if len(correlations)<bands*regions*0.28 or confidence<0.23:
        offsets*=0
        confidence=0.
    return Surface(offsets.astype(np.float32),ys,xs,confidence)


def _dense_displacement(surface:Surface,w:int,h:int)->np.ndarray:
    """Bilinear dense vertical warp, bounded to local grid offsets."""
    if surface.confidence<=0:
        return np.zeros((h,w),np.float32)
    if surface.dense is not None and surface.dense.shape==(h,w):
        return surface.dense
    dx=surface.dx
    expanded=np.zeros((len(surface.ys)+2,len(surface.xs)+2),np.float32)
    expanded[1:-1,1:-1]=dx
    expanded[0,1:-1]=dx[0]
    expanded[-1,1:-1]=dx[-1]
    expanded[1:-1,0]=dx[:,0]
    expanded[1:-1,-1]=dx[:,-1]
    expanded[0,0]=dx[0,0];expanded[0,-1]=dx[0,-1]
    expanded[-1,0]=dx[-1,0];expanded[-1,-1]=dx[-1,-1]
    # interpolation using independent axes, then smooth very slightly
    xp=np.concatenate([[0],surface.xs,[w-1]])
    yp=np.concatenate([[0],surface.ys,[h-1]])
    atx=np.stack([np.interp(np.arange(w),xp,row).astype(np.float32) for row in expanded])
    out=np.empty((h,w),np.float32)
    for x in range(w):out[:,x]=np.interp(np.arange(h),yp,atx[:,x])
    surface.dense=cv2.GaussianBlur(out,(0,0),2.0)
    return surface.dense


def composite_photo(base:Image.Image,ink:Image.Image,surface:Surface|None=None,
                    *,seed:int=11, opacity:float=0.86)->Image.Image:
    """Ink-pigment blend. Local shadows dim ink together with paper.

    Letter strokes and diagram pixels are carried in the same RGBA overlay.
    Deeply bent/photo-occluded paper cannot be faithfully reconstructed.
    """
    rgb=np.asarray(base.convert('RGB'),np.float32)
    over=np.asarray(ink.convert('RGBA'),np.uint8)
    h,w=rgb.shape[:2]
    if surface is not None and surface.confidence>0:
        dense=_dense_displacement(surface,w,h)
        xy=np.broadcast_to(np.arange(w,dtype=np.float32),(h,w)).copy()
        yy=np.broadcast_to(np.arange(h,dtype=np.float32)[:,None],(h,w)).copy()
        over=cv2.remap(over,xy,yy-dense,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0,0))
    alpha=over[...,3].astype(np.float32)/255.0
    if not np.any(alpha>0):return base.convert('RGB')
    # Fine uneven ink coverage: strokes mostly follow the paper texture but
    # remain reproducible; never add noise outside written areas.
    rng=np.random.default_rng(seed)
    micro=rng.random((h,w),dtype=np.float32)
    micro=cv2.GaussianBlur(micro,(3,3),0.65)
    lum=np.mean(rgb,axis=2)/255.0
    strength=(0.89+0.12*micro)*(0.68+0.30*np.clip(lum,0,1))
    alpha=np.clip(alpha*opacity*strength,0.0,1.0)
    pigment=over[...,:3].astype(np.float32)/255.0
    # Multiplying by photographed paper preserves lighting and approximate
    # chromatic cast; unlike flat alpha blending it does not create neon ink.
    out=rgb*((1.0-alpha[...,None])+alpha[...,None]*pigment)
    return Image.fromarray(np.clip(out,0,255).astype(np.uint8),'RGB')


def red_margin_trace(image:Image.Image)->tuple[np.ndarray,np.ndarray,float]|None:
    """Trace subdued red vertical notebook ruling, including a slanted/curved line.

    Returns y samples, corresponding x, median chroma strength. Does not decide
    if the feature is a physically straight line; that depends on the photo.
    """
    arr=np.asarray(image.convert('RGB'),np.float32)
    h,w=arr.shape[:2]
    ys=np.linspace(0.12*h,0.88*h,25,dtype=np.float32)
    left,right=int(0.12*w),int(0.42*w)
    X=[];Y=[];S=[]
    for y in ys:
        lo=max(0,int(y-45));hi=min(h,int(y+46))
        patch=arr[lo:hi,left:right]
        red=patch[...,0]-0.5*(patch[...,1]+patch[...,2])
        profile=np.mean(np.maximum(red,0),axis=0)
        profile=cv2.GaussianBlur(profile.reshape(1,-1),(1,0),3.2).ravel()
        i=int(np.argmax(profile))
        score=float(profile[i])
        if score>=2.1:
            X.append(float(left+i));Y.append(float(y));S.append(score)
    if len(X)<13 or np.median(S)<2.8:return None
    Y=np.asarray(Y);X=np.asarray(X)
    # Reject isolated red objects: physical ruled margin traces a smooth curve.
    inliers=np.ones(len(X),bool)
    for _ in range(3):
        fit=np.polyfit(Y[inliers],X[inliers],2)
        err=np.abs(np.polyval(fit,Y)-X)
        new=err<max(30,0.035*w)
        if new.sum()<12:return None
        inliers=new
    if inliers.mean()<0.63:return None
    # Extrapolate to all page rows, cap at a conservative left-side range.
    outs=np.linspace(0,h-1,50,dtype=np.float32)
    xx=np.clip(np.polyval(fit,outs),int(.08*w),int(.46*w)).astype(np.float32)
    return outs,xx,float(np.median(np.asarray(S)[inliers]))
