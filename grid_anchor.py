"""Stable photo-grid anchoring for Conspector.

Tracks actual photographed horizontal ruling lines instead of assuming that
all rows are separated by a fixed number of camera pixels.  Each line is
tracked across page width. Only the final ink layer is remapped; paper pixels
stay unchanged. Conservative by design: if the rulings are unreliable, reject.

No machine learning, network connections or new third-party packages.
"""
from __future__ import annotations
from dataclasses import dataclass
import cv2
import numpy as np
from PIL import Image
from photo_ink import Surface

@dataclass
class TracedGrid:
    lines_center: np.ndarray
    xs: np.ndarray
    offsets: np.ndarray
    surface: Surface
    pitch_median: float
    confidence: float
    residual: float

    def baselines(self, *, skip_lines:int=1, grid:bool=True, min_y:float=0, max_y:float=float('inf')) -> list[int]:
        stride=(2 if grid else 1)*(1+int(bool(skip_lines)))
        eligible=np.where((self.lines_center>=min_y)&(self.lines_center<max_y))[0]
        if len(eligible)<stride+1:
            return []
        start=int(eligible[0])
        # Every baseline is an actual detected grid line, not start + N*pitch.
        return [int(round(v)) for v in self.lines_center[start::stride]
                if min_y<=v<max_y]


def _parabolic_peak(sig, idx):
    if 0<idx<len(sig)-1:
        a,b,c=map(float,sig[idx-1:idx+2])
        den=a-2*b+c
        if den<-1e-8:
            return float(idx+np.clip(0.5*(a-c)/den,-0.49,0.49))
    return float(idx)


def _responses(image:Image.Image, pitch:float, xs:np.ndarray) -> np.ndarray:
    # Average horizontally to suppress vertical grid rulings, then remove
    # slow shadows/paper coloration along y. The ORIGINAL image is not edited.
    gray=cv2.cvtColor(np.asarray(image.convert('RGB')),cv2.COLOR_RGB2GRAY)
    w,h=image.size
    radius=max(8,int(round(pitch*0.75)))
    results=[]
    for x in xs:
        xx=int(round(x))
        lo=max(0,xx-radius);hi=min(w,xx+radius+1)
        z=gray[:,lo:hi].mean(axis=1).astype(np.float32)
        z=cv2.GaussianBlur(z[:,None],(1,0),0.7).reshape(-1)
        bg=cv2.GaussianBlur(z[:,None],(1,0),max(4.,pitch*.25)).reshape(-1)
        results.append(bg-z)
    return np.asarray(results,dtype=np.float32)


def _reference_lines(z:np.ndarray, pitch:float, h:int)->np.ndarray:
    lo=int(max(8,.065*h)); hi=int(min(h-8,.95*h))
    core=z[lo:hi]
    strength=max(1.2,float(np.percentile(core,88))*.37)
    inds=np.where((z[1:-1]>z[:-2])&(z[1:-1]>=z[2:])&(z[1:-1]>strength))[0]+1
    inds=inds[(inds>lo)&(inds<hi)]
    # Non-max suppression, fewer than two peaks per cell.
    keep=[]
    for k in sorted(inds.tolist(),key=lambda k: -float(z[k])):
        if all(abs(k-m)>=pitch*.69 for m in keep):
            keep.append(k)
    keep.sort()
    return np.asarray([_parabolic_peak(z,k) for k in keep],dtype=np.float32)


def _trace_from_center(responses:np.ndarray, xs:np.ndarray, lines:np.ndarray,pitch:float):
    n,h=responses.shape
    cen=n//2
    out=np.empty((len(lines),n),dtype=np.float32)
    out[:,cen]=lines
    min_radius=max(7,int(np.ceil(pitch*.36)))
    quality=[]
    for j,y0 in enumerate(lines):
        strength=max(1.5,float(responses[cen,min(h-1,max(0,round(y0)))]))
        for direction in (-1,1):
            prev=float(y0);prev2=float(y0)
            for i in range(cen+direction,n if direction==1 else -1,direction):
                pred=prev + 0.65*(prev-prev2)
                # 0.42 cell search with local continuation constraint; it
                # cannot suddenly jump to the next grid line.
                radius=max(min_radius, int(min(15,pitch*.42)))
                a=max(2,int(np.floor(pred-radius)))
                b=min(h-2,int(np.ceil(pred+radius))+1)
                if b<=a:
                    fit=pred
                else:
                    cand=np.arange(a,b)
                    v=responses[i,cand]
                    penalty=.10*(cand-pred)**2
                    best=int(np.argmax(v-penalty))
                    k=int(cand[best])
                    if v[best]<max(.9,.13*strength):
                        fit=pred
                    else:
                        fit=_parabolic_peak(responses[i],k)
                        quality.append(float(v[best]/max(strength,1e-3)))
                    fit=np.clip(fit, prev-min_radius,prev+min_radius)
                out[j,i]=fit
                prev2,prev=prev,float(fit)
    # Suppress high-frequency tracking errors but preserve slow paper bend.
    for _ in range(2):
        t=out.copy()
        t[:,1:-1]=0.15*out[:,:-2]+0.7*out[:,1:-1]+0.15*out[:,2:]
        out=t
    # Force the central reference to the corresponding physical center line.
    out += (lines-out[:,cen])[:,None]
    diff=out-lines[:,None]
    residual=float(np.median(np.abs(np.diff(diff,axis=1)))) if diff.shape[1]>1 else 0.0
    q=float(np.median(quality)) if quality else 0.0
    return diff,q,residual


def trace_grid(image:Image.Image,pitch:float,*,ncols:int=29)->TracedGrid|None:
    if not np.isfinite(pitch) or not (11<pitch<90):return None
    w,h=image.size
    xs=np.linspace(w*.18,w*.90,ncols,dtype=np.float32)
    responses=_responses(image,pitch,xs)
    cen=ncols//2
    lines=_reference_lines(responses[cen],pitch,h)
    if len(lines)<10:return None
    diffs=np.diff(lines)
    reasonable=diffs[(diffs>pitch*.65)&(diffs<pitch*1.38)]
    if len(reasonable)<max(8,len(diffs)*.73): return None
    measured_pitch=float(np.median(reasonable))
    offsets,quality,residual=_trace_from_center(responses,xs,lines,measured_pitch)
    # Reject wildly inconsistent tracks. Output must never fake missing grid.
    if quality<.25 or residual>measured_pitch*.16:return None
    # A 3-row moving average across adjacent grid lines regularizes local
    # tracking without erasing gradual perspective changes along the page.
    stable=offsets.copy()
    if len(lines)>3:
        stable[1:-1]=.22*offsets[:-2]+.56*offsets[1:-1]+.22*offsets[2:]
    stable-=stable[:,cen:cen+1]
    surface=Surface(dx=stable.astype(np.float32),ys=lines.copy(),xs=xs.copy(),confidence=min(1.,quality))
    return TracedGrid(lines,xs,stable,surface,measured_pitch,min(1.,quality),residual)
