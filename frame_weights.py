"""Measured ESKD-form layout with a 0.50/0.25 mm major/minor weight hierarchy.

Source frame PDF uses one nominal 0.254mm stroke for *all* paths.
Do not falsely claim those source strokes already alternate. We overlay selected
major geometry on the source PDF and give DXF matching per-entity weights.
"""
from __future__ import annotations
import math

HEAVY_MM=0.50
THIN_MM=0.25
# coordinates from vector A4 PDF source, physical mm; origin bottom left.
MAJOR_SEGMENTS=[
    # The full working area (four edges, also outer boundary of stamp)
    ((20,5),(205,5)),((205,5),(205,292)),((205,292),(20,292)),((20,292),(20,5)),
    # Stamp boundary, distinct from data-cell lines
    ((20,60),(205,60)), ((85,5),(85,60)),
    ((155,5),(155,45)),((85,45),(205,45)),
    ((85,20),(205,20)),
]

def _point_segment_dist(x,y,a,b):
    dx=b[0]-a[0];dy=b[1]-a[1]
    if dx*dx+dy*dy<1e-12:return math.dist((x,y),a)
    t=((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)
    t=max(0,min(1,t))
    return math.hypot(x-(a[0]+t*dx),y-(a[1]+t*dy))

def is_major(a,b,tol=.20):
    """True when segment belongs to one of the required heavy outlines.

    Supports a longer heavy border assembled from multiple short input edges.
    Rejects crossing thin rules: BOTH endpoints have to lie on heavy edge.
    """
    for u,v in MAJOR_SEGMENTS:
        if _point_segment_dist(*a,u,v)<=tol and _point_segment_dist(*b,u,v)<=tol:
            return True
    return False


def segment_profile(a,b):
    return HEAVY_MM if is_major(a,b) else THIN_MM


def overlay_heavy_pdf(canvas):
    """Draw exact full major strokes on top of provided PDF (not rasterizing)."""
    from reportlab.lib.units import mm
    canvas.saveState()
    canvas.setLineWidth(HEAVY_MM*mm)
    canvas.setLineCap(0)
    canvas.setStrokeColorRGB(0,0,0)
    for a,b in MAJOR_SEGMENTS:
        canvas.line(a[0]*mm,a[1]*mm,b[0]*mm,b[1]*mm)
    canvas.restoreState()


def nearest_dxf_lineweight(width_mm):
    values=[5,9,13,15,18,20,25,30,35,40,50,53,60,70,80,90,100,106,120,140,158,200,211]
    return min(values,key=lambda w:abs(w-width_mm*100))
