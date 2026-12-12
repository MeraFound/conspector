"""V15 reference-frame educational involute gear drawing, vector PDF & DXF.

It is deliberately a checked PREVIEW not a gear intended for manufacture.
"""
from __future__ import annotations
from pathlib import Path
import math, os
import fitz
import ezdxf
from cad_quality_v15 import inspect_gear
from reference_frame_v10 import SourceA3Frame, StamperData, PT_MM

A3_W,A3_H=420.,297.
FONTS=('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
       '/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf')

def _gear_outline(m,z,angle):
    # Existing application algorithm is an educational approximation;
    # precise trochoidal root and backlash are deliberately not inferred.
    from cad_parametric import gear_outline
    return gear_outline(m,z,angle)

def generate_gear_drawing_v15(prefix:str, spec:dict, author:str='Conspector') -> dict:
    m=float(spec['module']);z=int(spec['teeth']); da=float(spec['outside_diameter']);hole=float(spec.get('hole',0.0));alpha=float(spec.get('pressure_angle',20.))
    qa=inspect_gear(m,z,da,hole,alpha)
    if da>130:
        raise ValueError('Эскиз A3 1:1 поддерживает наружный диаметр не более 130 мм')
    source=Path(os.getenv('CONSPECTOR_A3_FRAME') or Path(__file__).resolve().parent/'assets'/'a3_landscape_reference.pdf')
    fonts=os.getenv('CONSPECTOR_GOST_ZIP')
    if fonts and not Path(fonts).exists():fonts=None
    frame=SourceA3Frame(source,font_archive=fonts,font_face=os.getenv('CONSPECTOR_GOST_FONT_FILE','ГОСТ тип А наклонный.ttf'))
    frm=StamperData(group='ДЕМО',variant=str(z),practical='CAD',student=author[:23],checker='',title='Колесо зубчатое',subtitle='Эскиз, не для изготовления',scale='1:1')
    frame.fill(frm)
    prefix=Path(prefix);prefix.parent.mkdir(parents=True,exist_ok=True)
    temp=str(prefix)+'_frame_tmp'
    base=frame.save(temp,preview=False)
    doc=ezdxf.readfile(base['dxf']);ms=doc.modelspace()
    for name,lw in (('GEAR_OUTLINE',50),('GEAR_AXIS',18),('GEAR_DIM',25),('GEAR_NOTES',25)):
        if name not in doc.layers:doc.layers.new(name,dxfattribs={'color':7,'lineweight':lw})
    if 'CAD_ARIAL' not in doc.styles:doc.styles.new('CAD_ARIAL',dxfattribs={'font':'arial.ttf'})
    pdf=fitz.open(base['pdf']);pg=pdf[0]
    local_font=next((x for x in FONTS if Path(x).exists()),None)
    if local_font:
        pg.insert_font(fontname='gearcyr',fontfile=local_font)
        pdf_font='gearcyr'
    else:pdf_font='helv'
    def xy(x,y):return fitz.Point(float(x)/PT_MM,(A3_H-float(y))/PT_MM)
    def line(x1,y1,x2,y2,layer='GEAR_OUTLINE',width=.5):
        ms.add_line((x1,y1),(x2,y2),dxfattribs={'layer':layer,'lineweight':int(round(width*100))})
        pg.draw_line(xy(x1,y1),xy(x2,y2),width=width/PT_MM,color=(0,0,0),overlay=True)
    def text(s,x,y,h=3.,layer='GEAR_NOTES'):
        # DXF and PDF coordinate systems are handled separately.
        ms.add_text(s,dxfattribs={'insert':(x,y),'height':h,'style':'CAD_ARIAL','layer':layer})
        pg.insert_text(xy(x,y),s,fontname=pdf_font,fontsize=h/PT_MM,overlay=True)
    def circle(cx,cy,r,layer='GEAR_OUTLINE',width=.5):
        ms.add_circle((cx,cy),r,dxfattribs={'layer':layer,'lineweight':int(width*100)})
        pg.draw_circle(xy(cx,cy),r/PT_MM,width=width/PT_MM,color=(0,0,0),overlay=True)
    def poly(points,layer='GEAR_OUTLINE',width=.5):
        ms.add_lwpolyline(points,close=True,dxfattribs={'layer':layer,'lineweight':int(width*100)})
        shp=pg.new_shape()
        shp.draw_polyline([xy(*p) for p in points]+[xy(*points[0])])
        shp.finish(color=(0,0,0),width=width/PT_MM)
        shp.commit(overlay=True)
    def arrow(x,y,dirx,diry,layer='GEAR_DIM'):
        # Solid filled triangular arrow, L=2.6mm W=0.8mm.
        L=2.6;W=.55;nx,ny=-diry,dirx
        vertices=[(x,y),(x-dirx*L+nx*W,y-diry*L+ny*W),(x-dirx*L-nx*W,y-diry*L-ny*W)]
        ms.add_solid(vertices,dxfattribs={'layer':layer,'lineweight':25})
        pp=[xy(*v) for v in vertices]
        shape=pg.new_shape();shape.draw_polyline(pp+[pp[0]]);shape.finish(color=(0,0,0),fill=(0,0,0));shape.commit(overlay=True)
    def dash_axis(ax,ay,bx,by):
        dist=math.hypot(bx-ax,by-ay);ux=(bx-ax)/dist;uy=(by-ay)/dist
        pos=0.; pattern=(8.,1.5,1.,1.5)
        k=0
        while pos<dist-1e-5:
            length=min(pattern[k%4],dist-pos)
            if k%4 in (0,2):line(ax+pos*ux,ay+pos*uy,ax+(pos+length)*ux,ay+(pos+length)*uy,'GEAR_AXIS',.18)
            pos+=length;k+=1
    cx,cy=(135.,166.)
    points=[(cx+x,cy+y) for x,y in _gear_outline(m,z,alpha)]
    # Guard against contour escaping the drawing field.
    if any(not(25 < x < 220 and 76<y<262) for x,y in points):
        raise ValueError('Контур выходит за заранее проверенную рабочую область')
    poly(points)
    if hole>0:circle(cx,cy,hole/2)
    # Actual dash-dot centrelines. Previously old CAD output solid lines.
    ext=da/2+12
    dash_axis(cx-ext,cy,cx+ext,cy)
    dash_axis(cx,cy-ext,cx,cy+ext)
    # Outside diameter dimension above the tooth tips.
    r=da/2.;yy=cy+r+17
    line(cx-r,cy+r+1,cx-r,yy+4,'GEAR_DIM',.25)
    line(cx+r,cy+r+1,cx+r,yy+4,'GEAR_DIM',.25)
    line(cx-r,yy,cx+r,yy,'GEAR_DIM',.25)
    arrow(cx-r,yy,1,0);arrow(cx+r,yy,-1,0)
    text(f'⌀{da:g}',cx-8.3,yy+4.5,3.7,'GEAR_DIM')
    if hole>0:
        # Leader pointing to the bore rim; cannot be mistaken for gear body.
        t=math.radians(46)
        x0,y0=cx+(hole/2)*math.cos(t),cy+(hole/2)*math.sin(t)
        x1,y1=cx+37,cy+48
        arrow(x0,y0, math.cos(t), math.sin(t))
        line(x0,y0,x1,y1,'GEAR_DIM',.25)
        line(x1,y1,x1+24,y1,'GEAR_DIM',.25)
        text(f'⌀{hole:g}',x1+5,y1+3.5,3.2,'GEAR_DIM')
    # Data block explicitly says it is NOT a finished part definition.
    notes=[
        'ПАРАМЕТРИЧЕСКИЙ ЭСКИЗ',
        f'z = {z}',f'da = {da:.2f} мм',f'm = {m:.4f} мм',
        f'd = {m*z:.3f} мм',f'df = {m*(z-2.5):.3f} мм',
        f'α = {alpha:g}°',f'Отверстие: ⌀{hole:g} мм' if hole else 'Отверстие: не задано',
        'НЕ ДЛЯ ИЗГОТОВЛЕНИЯ',
    ]
    for j,s in enumerate(notes):text(s,240.,221.-8*j,3.15 if j!=8 else 3.4)
    # Short warnings visible on drawing; full notes returned with artifact.
    if any('подрезан' in w for w in qa.warnings):
        text('РИСК ПОДРЕЗАНИЯ ЗУБЬЕВ',240,139,2.9)
    text('Размеры, допуски, материал: проверить',240,130,2.65)
    dx=str(prefix)+'.dxf';pdfout=str(prefix)+'.pdf';png=str(prefix)+'.png'
    doc.saveas(dx)
    pdf.save(pdfout,garbage=4,deflate=True);pdf.close()
    with fitz.open(pdfout) as p:
        pix=p[0].get_pixmap(matrix=fitz.Matrix(1.3,1.3),alpha=False)
        pix.save(png)
    Path(base['pdf']).unlink(missing_ok=True);Path(base['dxf']).unlink(missing_ok=True)
    return {'dxf':dx,'pdf':pdfout,'png':png,'notes':list(qa.warnings), 'quality':qa.classification,
            'parameters':qa.summary}
