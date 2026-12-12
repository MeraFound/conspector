"""General 2D CAD scene interpreter: deterministic millimetre geometry.

This is a backend for validated shape descriptions, NOT an AI engineering designer.
Accepts line, polyline, circle, arc, rectangle, ellipse, text, dimension.
Does not infer tolerances, section views, hidden edges or GOST compliance.
"""
from __future__ import annotations
from plot_lock import locked_plot

import json
import math
from pathlib import Path
import re

import ezdxf
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.addons.drawing.config import Configuration, ColorPolicy, BackgroundPolicy

class CADSceneError(ValueError):
    pass

SHEET_SIZES = {'A4':(297.0,210.0),'A3':(420.0,297.0)}
TYPES = {'line','polyline','circle','arc','rect','ellipse','text','dimension'}


def _number(v) -> float:
    try:x=float(v)
    except (TypeError,ValueError):raise CADSceneError('Координата/размер должен быть числом')
    if not math.isfinite(x) or abs(x)>100_000:
        raise CADSceneError('Слишком большое/некорректное значение')
    return x


def _point(val):
    if not isinstance(val,(list,tuple)) or len(val)!=2:
        raise CADSceneError('Точка должна быть [x, y] в мм')
    return _number(val[0]),_number(val[1])


def parse_simple_shape(text: str):
    """Admit only requests that provide unambiguous primitive dimensions."""
    t=text.lower()
    if not isinstance(text,str) or len(text)>10000:return None
    number=r'(\d+(?:[.,]\d+)?)'
    if any(s in t for s in ('окружност','круг диаметром','circle diameter')):
        m=re.search(r'(?:диаметр|диаметром|diameter)\s*[:=]?\s*'+number,t)
        if m:
            d=float(m.group(1).replace(',','.'))
            return {'title':'Окружность','entities':[{'type':'circle','center':[0,0],'radius':d/2},{'type':'dimension','p1':[-d/2,0],'p2':[d/2,0], 'offset':-(d/2+12),'text':f'⌀{d:g}'}]}
    if any(s in t for s in ('прямоугольник','rectangle')):
        m=re.search(number+r'\s*(?:x|х|×|на|by)\s*'+number,t)
        if m:
            w,h=map(lambda x:float(x.replace(',','.')),m.groups())
            return {'title':'Прямоугольник','entities':[{'type':'rect','x':0,'y':0,'width':w,'height':h},
                     {'type':'dimension','p1':[0,0],'p2':[w,0],'offset':-12},
                     {'type':'dimension','p1':[w,0],'p2':[w,h],'offset':-12}]}
    return None


@locked_plot
def generate_cad_scene(prefix:str, scene:dict|str) -> dict:
    if isinstance(scene,str):
        if len(scene)>100_000:raise CADSceneError('CAD JSON слишком большой')
        try:scene=json.loads(scene)
        except json.JSONDecodeError as e:raise CADSceneError(f'Ошибка JSON: {e}')
    if not isinstance(scene,dict):raise CADSceneError('Передайте объект CAD JSON')
    entities=scene.get('entities')
    if not isinstance(entities,list) or not (1<=len(entities)<=350):
        raise CADSceneError('Укажите 1–350 элементов в entities')
    fmt=str(scene.get('format','A4')).upper()
    if fmt not in SHEET_SIZES:raise CADSceneError('Поддерживаются A4 и A3')
    W,H=SHEET_SIZES[fmt]
    doc=ezdxf.new(dxfversion='R2010')
    doc.header['$INSUNITS']=4
    for name,cl in [('FRAME',7),('OBJECT',7),('DIM',8),('CENTER',8),('TEXT',7)]:
        doc.layers.new(name,dxfattribs={'color':cl})
    model=doc.modelspace()
    pts=[]
    # Coordinates are literal millimetres, e.g. circle(radius=30) is a 60 mm circle.
    for e in entities:
        if not isinstance(e,dict) or e.get('type') not in TYPES:
            raise CADSceneError('Неизвестный элемент CAD; используйте line/polyline/circle/arc/rect/ellipse/text/dimension')
        typ=e['type']
        if typ in ('line','dimension'):
            a,b=_point(e['p1']),_point(e['p2'])
            pts.extend((a,b))
            if typ=='dimension':
                vx,vy=b[0]-a[0],b[1]-a[1]
                dist=math.hypot(vx,vy)
                if dist<1e-6:raise CADSceneError('Нулевой размер')
                off=_number(e.get('offset',10))
                if abs(off)<4:raise CADSceneError('Размерная линия слишком близко к детали: задайте offset >= 4 мм')
                nx,ny=-vy/dist,vx/dist
                shifted=[(x+nx*off,y+ny*off) for x,y in (a,b)]
                pts.extend(shifted)
                # Reserve not only arrow endpoints, but also the label and leaders.
                value=str(e.get('text',f'{dist:.2f}')).replace('⌀','%%c')
                textw=min(55.,max(4.,len(value)*1.9))
                mx=(shifted[0][0]+shifted[1][0])/2
                my=(shifted[0][1]+shifted[1][1])/2
                if abs(vx)>=abs(vy):
                    pts.extend(((mx-textw/2,my+5),(mx+textw/2,my+5)))
                else:
                    pts.extend(((mx+textw+5,my+2),(mx,my-3)))
        elif typ=='polyline':
            vertices=e.get('points',[])
            if not isinstance(vertices,list) or not (2<=len(vertices)<=2000):raise CADSceneError('Polyline: 2–2000 вершин')
            pts.extend(_point(p) for p in vertices)
        elif typ in ('circle','arc'):
            c=_point(e['center']);r=_number(e['radius'])
            if r<=0:raise CADSceneError('Радиус должен быть положительным')
            pts.extend(((c[0]-r,c[1]-r),(c[0]+r,c[1]+r)))
        elif typ=='rect':
            x,y,w,h=(_number(e[k]) for k in ('x','y','width','height'))
            if w<=0 or h<=0:raise CADSceneError('Размеры прямоугольника должны быть > 0')
            pts.extend(((x,y),(x+w,y+h)))
        elif typ=='ellipse':
            x,y=_point(e['center']);rx,ry=(_number(e[k]) for k in ('rx','ry'))
            if min(rx,ry)<=0:raise CADSceneError('Радиусы эллипса должны быть > 0')
            pts.extend(((x-rx,y-ry),(x+rx,y+ry)))
        elif typ=='text':
            x,y=_point(e.get('point',[0,0]));fs=max(1.8,min(8,_number(e.get('height',3))))
            txtval=str(e.get('value',''))[:100]
            pts.extend(((x,y-0.25*fs),(x+max(1,len(txtval))*fs*0.66,y+1.15*fs)))
        if len(pts) > 12_000:
            raise CADSceneError('Слишком много вершин CAD (>12000); разделите чертёж на листы')
    # Bound TOTAL geometry, not only the per-polyline 2000 vertex count.
    # 350 polylines * 2000 vertices would otherwise produce 700k points
    # and overload a single-core Always Free instance during PDF export.
    if len(pts) > 12_000:
        raise CADSceneError('Слишком много вершин CAD (>12000); разделите чертёж на листы')
    lo_x=min(p[0] for p in pts);hi_x=max(p[0] for p in pts)
    lo_y=min(p[1] for p in pts);hi_y=max(p[1] for p in pts)
    box_w,box_h=hi_x-lo_x,hi_y-lo_y
    dw,dh=W-32,H-82           # inside printable border + title-block exclusion
    if box_w > dw-20 or box_h > dh-20:
        raise CADSceneError(f'Габариты {box_w:g}×{box_h:g} мм не помещаются 1:1 на {fmt}. Разбейте проект на листы или задайте масштаб.')
    # offset entire technical scene to printable part of paper while retaining size, no scaling.
    shift_x=20+(dw-box_w)/2-lo_x
    shift_y=65+(dh-box_h)/2-lo_y
    def tr(p):
        a,b=_point(p);return a+shift_x,b+shift_y
    def line(a,b,layer='OBJECT'):
        model.add_line(a,b,dxfattribs={'layer':layer})
    def rect(a,b,layer='FRAME'):
        x1,y1=a;x2,y2=b
        model.add_lwpolyline([(x1,y1),(x2,y1),(x2,y2),(x1,y2)],close=True,dxfattribs={'layer':layer})
    def txt(t,x,y,height=2.7,layer='TEXT'):
        model.add_text(t[:100],dxfattribs={'height':height,'insert':(x,y),'layer':layer})
    rect((20,5),(W-5,H-5))
    # Simplified title block, not a certified ESKD title block.
    sx=W-190;rect((sx,5),(W-5,60));
    for yy in (20,35,46):line((sx,yy),(W-5,yy),'FRAME')
    txt(str(scene.get('title','CONSPECTOR CAD'))[:50],sx+4,49,3.6)
    txt(f'SHEET 1/1    {fmt}    SCALE 1:1',sx+4,39,2.7)
    txt('DIMENSIONS IN MILLIMETERS',sx+4,24,2.7)
    txt('PRELIMINARY DRAFT / VERIFY GOST',sx+4,12,2.6)
    label_boxes=[]
    for ent in entities:
        kind=ent['type']; layer='CENTER' if ent.get('layer')=='CENTER' else 'OBJECT'
        if kind=='line':line(tr(ent['p1']),tr(ent['p2']),layer)
        elif kind=='polyline':
            model.add_lwpolyline([tr(p) for p in ent['points']],close=bool(ent.get('closed',False)),dxfattribs={'layer':layer})
        elif kind=='circle':model.add_circle(tr(ent['center']),_number(ent['radius']),dxfattribs={'layer':layer})
        elif kind=='arc':
            model.add_arc(tr(ent['center']),_number(ent['radius']),_number(ent['start_angle']),_number(ent['end_angle']),dxfattribs={'layer':layer})
        elif kind=='rect':
            x,y=tr([ent['x'],ent['y']]);w,h=_number(ent['width']),_number(ent['height'])
            rect((x,y),(x+w,y+h),layer)
        elif kind=='ellipse':
            c=tr(ent['center']);rx,ry=_number(ent['rx']),_number(ent['ry'])
            model.add_ellipse(c,major_axis=(rx,0),ratio=ry/rx,dxfattribs={'layer':layer}) if rx>=ry else model.add_ellipse(c,major_axis=(0,ry),ratio=rx/ry,dxfattribs={'layer':layer})
        elif kind=='text':
            x,y=tr(ent.get('point',[0,0]))
            height=max(1.8,min(8,_number(ent.get('height',3))))
            val=str(ent.get('value',''))[:100]
            text_box=(x-0.5,y-height*.25,x+max(1,len(val))*height*.67+0.5,y+height*1.15)
            for prev in label_boxes:
                if not (text_box[2]<prev[0] or prev[2]<text_box[0] or
                        text_box[3]<prev[1] or prev[3]<text_box[1]):
                    raise CADSceneError('Текстовые подписи пересекаются: измените координаты или высоту текста')
            label_boxes.append(text_box)
            txt(val,x,y,height)
        elif kind=='dimension':
            a,b=tr(ent['p1']),tr(ent['p2']);ofs=_number(ent.get('offset',10))
            dx,dy=b[0]-a[0],b[1]-a[1];l=math.hypot(dx,dy)
            if l<1e-6:raise CADSceneError('Нулевой размер')
            nx,ny=-dy/l,dx/l
            a1=(a[0]+nx*ofs,a[1]+ny*ofs);b1=(b[0]+nx*ofs,b[1]+ny*ofs)
            line(a,a1,'DIM');line(b,b1,'DIM');line(a1,b1,'DIM')
            # Arrowheads are actual line entities, no dependency on installed CAD fonts.
            for x,y,sign in [(a1[0],a1[1],1),(b1[0],b1[1],-1)]:
                d=2.5
                line((x,y),(x+sign*dx/l*d+nx*d*0.35,y+sign*dy/l*d+ny*d*0.35),'DIM')
                line((x,y),(x+sign*dx/l*d-nx*d*0.35,y+sign*dy/l*d-ny*d*0.35),'DIM')
            value=str(ent.get('text',f'{l:.2f}')).replace('⌀','%%c')
            midx=(a1[0]+b1[0])/2;midy=(a1[1]+b1[1])/2
            label_width=len(value)*2.7*0.67
            if abs(dx)>=abs(dy):
                # Label ABOVE the dimension line, centered; never through glyphs.
                tx=midx-label_width/2
                ty=midy+2.8
            else:
                # A horizontal label NEXT TO a vertical dimension line.
                # Mirror when right side would overrun the printable area.
                side=1 if midx+label_width+5<W-6 else -1
                tx=midx+4 if side>0 else midx-4-label_width
                ty=midy+1.0
            label_box=(tx-0.7,ty-1.0,tx+label_width+0.7,ty+3.0)
            # Do not quietly export a drawing with dimension labels on top of
            # other dimension labels. Users can set different offsets.
            for prev in label_boxes:
                if not (label_box[2]<prev[0] or prev[2]<label_box[0] or
                        label_box[3]<prev[1] or prev[3]<label_box[1]):
                    raise CADSceneError('Подписи размеров пересекаются: измените offset размерной линии')
            label_boxes.append(label_box)
            txt(value,tx,ty,2.7,'DIM')
    paths={'dxf':prefix+'.dxf','pdf':prefix+'.pdf'}
    Path(prefix).parent.mkdir(parents=True,exist_ok=True)
    doc.saveas(paths['dxf'])
    fig=plt.figure(figsize=(W/25.4,H/25.4),dpi=100)
    ax=fig.add_axes((0,0,1,1))
    Frontend(RenderContext(doc),MatplotlibBackend(ax),config=Configuration(color_policy=ColorPolicy.BLACK,background_policy=BackgroundPolicy.WHITE)).draw_layout(model,finalize=True)
    fig.set_size_inches(W/25.4,H/25.4,forward=True)
    ax.set_xlim(0,W);ax.set_ylim(0,H);ax.set_aspect('equal',adjustable='box');ax.axis('off')
    fig.savefig(paths['pdf'],format='pdf',facecolor='white')
    plt.close(fig)
    return {**paths,'quality':'educational_preview_only','notes':['DXF: 1 единица = 1 мм, геометрия размещена 1:1.', 'Только предварительный эскиз: фактические размеры, вид и ГОСТ/ЕСКД не сертифицированы.']}
