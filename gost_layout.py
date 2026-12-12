"""Conspector CAD V6 educational ESKD-style drawing sheet.

Two synchronous vector outputs: PDF (ReportLab) and DXF (ezdxf), 1 unit == 1 mm.
Physical formats and border/title-block measurements follow GOST 2.301-68
and form-1 GOST 2.104-2006.  Not a compliance certification; fonts,
all mandatory fields, applicable subject standards require external review.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import math
import ezdxf
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

SIZES={'A4':(210,297),'A3':(297,420),'A3L':(420,297),'A2':(420,594)}
from cad_typography import select_cad_font
from frame_weights import nearest_dxf_lineweight
FONT, CAD_DXF_FONT, CAD_FONT_MODE, CAD_CYRILLIC = select_cad_font()

@dataclass
class SheetInfo:
    fmt: str='A4'
    group: str='05-062-26-21'
    variant: str='1'
    author: str='Учебный образец'
    checker: str=''
    title: str='Разветвлённая RLC цепь'
    subtitle: str='Схема электрическая принципиальная'
    designation: str=''
    scale: str='1:1'
    project: str='Практическая работа №7'
    sheets: int=1
    page: int=1

class DrawingSheet:
    def __init__(self,prefix:str,meta:SheetInfo):
        if meta.fmt not in SIZES:raise ValueError('Неподдерживаемый формат')
        self.meta=meta;self.W,self.H=SIZES[meta.fmt]
        self.prefix=str(prefix)
        Path(prefix).parent.mkdir(parents=True,exist_ok=True)
        self.pdf=Canvas(self.prefix+'.pdf',pagesize=(self.W*mm,self.H*mm),pageCompression=1)
        self.doc=ezdxf.new('R2010');self.doc.header['$INSUNITS']=4;self.doc.header['$MEASUREMENT']=1
        self.msp=self.doc.modelspace()
        for layer,color,ltype in [('FRAME',7,'CONTINUOUS'),('TITLE',7,'CONTINUOUS'),('OBJECT',7,'CONTINUOUS'),('WIRE',7,'CONTINUOUS'),('SYMBOL',7,'CONTINUOUS'),('TEXT',7,'CONTINUOUS'),('CENTER',8,'CENTER'),('DIMENSION',7,'CONTINUOUS')]:
            self.doc.layers.new(layer,dxfattribs={'color':color,'linetype':ltype if ltype=='CONTINUOUS' else 'CONTINUOUS'})
        self.content_bbox=(20,62,self.W-5,self.H-5)
        self.draw_border_and_title()
    def line(self,p1,p2,layer='OBJECT',width=.35):
        x1,y1=p1;x2,y2=p2
        self.msp.add_line((x1,y1),(x2,y2),dxfattribs={'layer':layer,'lineweight':nearest_dxf_lineweight(width)})
        self.pdf.setStrokeColorRGB(0,0,0);self.pdf.setLineWidth(width*mm)
        self.pdf.line(x1*mm,y1*mm,x2*mm,y2*mm)
    def poly(self,points,closed=False,layer='OBJECT',width=.35):
        if len(points)<2:return
        self.msp.add_lwpolyline(points,close=closed,dxfattribs={'layer':layer,'lineweight':nearest_dxf_lineweight(width)})
        self.pdf.setStrokeColorRGB(0,0,0);self.pdf.setLineWidth(width*mm)
        for i in range(len(points)-1):
            a,b=points[i],points[i+1]
            self.pdf.line(a[0]*mm,a[1]*mm,b[0]*mm,b[1]*mm)
        if closed:
            a,b=points[-1],points[0]
            self.pdf.line(a[0]*mm,a[1]*mm,b[0]*mm,b[1]*mm)
    def rect(self,x,y,w,h,layer='OBJECT',width=.35):
        self.poly([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],True,layer,width)
    def circle(self,x,y,r,layer='OBJECT',width=.35):
        self.msp.add_circle((x,y),r,dxfattribs={'layer':layer,'lineweight':nearest_dxf_lineweight(width)})
        self.pdf.setLineWidth(width*mm);self.pdf.circle(x*mm,y*mm,r*mm,stroke=1,fill=0)
    def arc(self,x,y,r,start,end,layer='OBJECT',width=.35):
        if end<=start:end+=360
        self.msp.add_arc((x,y),r,start,end,dxfattribs={'layer':layer,'lineweight':nearest_dxf_lineweight(width)})
        n=max(6,math.ceil((end-start)/8))
        pts=[(x+r*math.cos(math.radians(start+(end-start)*i/n)),y+r*math.sin(math.radians(start+(end-start)*i/n))) for i in range(n+1)]
        self.pdf.setLineWidth(width*mm)
        for a,b in zip(pts,pts[1:]):self.pdf.line(a[0]*mm,a[1]*mm,b[0]*mm,b[1]*mm)
    def text(self,s,x,y,height=3,layer='TEXT',align='left',max_width=None,angle=0):
        s=str(s)
        pdfsize=height*mm
        if max_width:
            while pdfmetrics.stringWidth(s,FONT,pdfsize)>max_width*mm and height>1.8:
                height-=.1;pdfsize=height*mm
            if pdfmetrics.stringWidth(s,FONT,pdfsize)>max_width*mm:
                raise ValueError(f'Надпись не помещается: {s!r} в {max_width} мм')
        txtwidth=pdfmetrics.stringWidth(s,FONT,pdfsize)/mm
        xpos=x-(txtwidth/2 if align=='center' else txtwidth if align=='right' else 0)
        self.pdf.saveState();self.pdf.translate(xpos*mm,y*mm);self.pdf.rotate(angle)
        self.pdf.setFont(FONT,pdfsize);self.pdf.drawString(0,0,s);self.pdf.restoreState()
        # Untransformed (left baseline) TEXT. AutoCAD viewer must have a Cyrillic-capable font.
        self.msp.add_text(s,dxfattribs={'insert':(xpos,y),'height':height,'rotation':angle,'layer':layer})
    def draw_border_and_title(self):
        W,H=self.W,self.H
        self.rect(20,5,W-25,H-10,'FRAME',.7)
        x=W-5-185;y=5
        # Form-1 outside rectangle exactly 185 x 55 mm
        self.rect(x,y,185,55,'TITLE',.7)
        # Column boundaries: 65 changes / 70 title / 50 metadata
        xm=x+65;xr=x+135;xc=x+185
        self.line((xm,y),(xm,y+55),'TITLE',.45)
        self.line((xr,y),(xr,y+55),'TITLE',.45)
        # Changes table, columns (7+10+23+15+10)=65, 11 * 5=55.
        for split in (7,17,40,55): self.line((x+split,y),(x+split,y+55),'TITLE',.20)
        for row in range(1,11):self.line((x,y+5*row),(xm,y+5*row),'TITLE',.2)
        # Middle title: top designation, name, type, author and checker rows.
        for yy in (14,25,45):self.line((xm,y+yy),(xr,y+yy),'TITLE',.25)
        self.line((xr,y+12),(xc,y+12),'TITLE',.25)
        self.line((xr,y+32),(xc,y+32),'TITLE',.25)
        for xx in (17,35):self.line((xr+xx,y+32),(xr+xx,y+55),'TITLE',.25)
        self.line((xr,y+44),(xc,y+44),'TITLE',.2)
        # Header labels
        self.text('Изм.',x+0.6,y+51,1.8,max_width=6)
        self.text('Лист',x+7.4,y+51,1.8,max_width=9)
        self.text('№ докум.',x+17.4,y+51,1.65,max_width=22)
        self.text('Подп.',x+40.4,y+51,1.8,max_width=14)
        self.text('Дата',x+55.4,y+51,1.8,max_width=9)
        for label,dy in [('Разраб.',46),('Пров.',41),('Т.контр.',36),('Н.контр.',26),('Утв.',21)]:
            self.text(label,x+.7,y+dy,1.7,max_width=16)
        # Student/checker are at top of change table, without forged signature
        self.text(self.meta.author,x+17.5,y+46,1.8,max_width=22)
        if self.meta.checker:self.text(self.meta.checker,x+17.5,y+41,1.8,max_width=22)
        designation=self.meta.designation or '{group} · вар. {variant}'
        # Only the two known placeholders are substituted. A student's variant
        # must not silently retain a previous student's number in the stamp.
        designation=designation.replace('{group}',self.meta.group).replace('{variant}',self.meta.variant)
        self.text(designation,xm+2,y+48,2.5,max_width=66)
        self.text(self.meta.title,xm+2,y+35,3.05,max_width=66)
        self.text(self.meta.subtitle,xm+2,y+18,2.5,max_width=66)
        self.text(self.meta.group,xm+2,y+5,3.4,max_width=66)
        self.text('Лит.',xr+2,y+51,2)
        self.text('Масса',xr+19,y+51,2,max_width=16)
        self.text('Масштаб',xr+36,y+51,2,max_width=13)
        self.text(self.meta.scale,xr+42.5,y+36,4,align='center')
        self.text('Лист',xr+2,y+26,2)
        self.text('Листов',xr+22,y+26,2)
        self.text(str(self.meta.page),xr+9,y+16,3.1)
        self.text(str(self.meta.sheets),xr+29,y+16,3.1)
        self.text('Формат '+('A3' if self.meta.fmt=='A3L' else self.meta.fmt),xr+2,y+4,2.5,max_width=46)
        # Additional inventory fields to the LEFT of title block in A4/A3.
        # Respect no interference with printable content area.
        if self.W-5-185-20>12:
            self.text('Перв. примен.',22,69,2.1,max_width=35)
    def finish(self):
        self.pdf.showPage();self.pdf.save()
        self.doc.saveas(self.prefix+'.dxf')
        return {'pdf':self.prefix+'.pdf','dxf':self.prefix+'.dxf','format':self.meta.fmt,'width_mm':self.W,'height_mm':self.H}
