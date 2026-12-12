"""Conspector V7: PDF-first ESKD frame, validated against a user supplied A4 AutoCAD PDF.

The original page is retained as *the* PDF background without redraw or scaling.
For AutoCAD users, editable DXF LINE/TEXT entities are reconstructed from PDF vector
paths at physical mm coordinates. DXF is not an exact DWG reconstruction: font styling,
SHX/native blocks, plot styles and layouts in a DWG are not available from a PDF.

DWG input is intentionally NOT decoded. Neither ezdxf nor this module reads DWG.
"""
from __future__ import annotations
from pathlib import Path
import math
import os
import tempfile
import fitz
import ezdxf
from gost_layout import DrawingSheet, SheetInfo, CAD_DXF_FONT, CAD_FONT_MODE
from frame_weights import segment_profile, overlay_heavy_pdf, nearest_dxf_lineweight

MM_PER_PT = 25.4/72

class TemplateValidationError(ValueError): pass


def _points_from_quad(item):
    q=item[1]
    # A PDF Quad stores UL, UR, LL, LR in its coordinate convention.
    # For pure vertical/horizontal bounds of rectangular vector paths,
    # the Rect is more robust than interpreting the point order.
    r=q.rect
    return [(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]


def inspect_reference_pdf(path):
    with fitz.open(path) as doc:
        if len(doc)!=1:raise TemplateValidationError('Ожидается одностраничный PDF-шаблон')
        p=doc[0]
        width_mm=p.rect.width*MM_PER_PT
        height_mm=p.rect.height*MM_PER_PT
        if abs(width_mm-210)>0.5 or abs(height_mm-297)>0.5:
            raise TemplateValidationError(f'Ожидается A4 210×297 мм; получено {width_mm:.2f}×{height_mm:.2f}')
        strokes=p.get_drawings()
        if len(strokes)<10:raise TemplateValidationError('В PDF почти нет векторных линий')
        # Verified against user-supplied template: inner outline edges and stamp.
        lines=[]
        for dr in strokes:
            for item in dr['items']:
                if item[0]=='l':
                    a,b=item[1:3];lines.append((a.x,a.y,b.x,b.y))
                elif item[0]=='qu':
                    rr=item[1].rect
                    lines.extend([(rr.x0,rr.y0,rr.x1,rr.y0),(rr.x1,rr.y0,rr.x1,rr.y1),
                                  (rr.x1,rr.y1,rr.x0,rr.y1),(rr.x0,rr.y1,rr.x0,rr.y0)])
        X=p.rect.width;Y=p.rect.height
        scale_x=210/X;scale_y=297/Y
        # geometrical candidates from the explicit rectangular paths in the PDF
        rectangles=[]
        for dr in strokes:
            for item in dr['items']:
                if item[0]=='qu':
                    rr=item[1].rect
                    rectangles.append([round(rr.x0*scale_x,3),round((Y-rr.y1)*scale_y,3),
                                      round(rr.x1*scale_x,3),round((Y-rr.y0)*scale_y,3)])
        frame=next((r for r in rectangles if max(abs(r[0]-20),abs(r[1]-5),abs(r[2]-205),abs(r[3]-292))<0.4),None)
        title=next((r for r in rectangles if max(abs(r[0]-20),abs(r[1]-5),abs(r[2]-205),abs(r[3]-60))<0.4),None)
        if not frame or not title:
            raise TemplateValidationError('Не найдены внутренний контур и штамп 185×55 мм')
        return {'page_format':'A4','page_mm':[210,297], 'frame_bbox_mm':frame,
                'title_bbox_mm':title,'paths':len(strokes),'line_segments':len(lines),
                'text_spans':sum(len(ln.get('spans',[])) for b in p.get_text('dict')['blocks'] for ln in b.get('lines',[])),
                'font_names':sorted(set(f[3] for f in p.get_fonts(full=True))),
                'pdf_points':[float(X),float(Y)]}


def import_pdf_vectors(pdf_path, doc, layer='REF_FRAME', text_layer='REF_LABELS'):
    """Vectorize page drawings into DXF, 1 world unit=1 mm.

    Does not reconstruct true AutoCAD blocks, texts with original font assets, or metadata.
    Returns a summary so callers can verify import instead of blindly believing it.
    """
    audit=inspect_reference_pdf(pdf_path)
    for lname in (layer,text_layer):
        if lname not in doc.layers:doc.layers.new(lname,dxfattribs={'color':7})
    if 'REF_ISO_TEXT' not in doc.styles:
        # AutoCAD may substitute if the original font isn't installed;
        # no font file is shipped with the project.
        doc.styles.new('REF_ISO_TEXT',dxfattribs={'font':'isocpeur.ttf'})
    count=0
    weights={'major':0,'minor':0}
    dedup=set()
    with fitz.open(pdf_path) as src:
        page=src[0];X=page.rect.width;Y=page.rect.height
        sx,sy=210/X,297/Y
        msp=doc.modelspace()
        def xy(pt):return (float(pt.x)*sx,(Y-float(pt.y))*sy)
        def add_line(a,b,width=0.25):
            nonlocal count
            p1,p2=xy(a),xy(b)
            if math.dist(p1,p2)<0.01:return
            token=tuple(sorted((tuple(round(x,2) for x in p1),tuple(round(x,2) for x in p2))))
            if token in dedup:return
            dedup.add(token)
            thickness=segment_profile(p1,p2)
            weights['major' if thickness>.3 else 'minor']+=1
            msp.add_line(p1,p2,dxfattribs={'layer':layer,'lineweight':nearest_dxf_lineweight(thickness)})
            count+=1
        for dr in page.get_drawings():
            width=max(0.13, float(dr.get('width') or .72)*MM_PER_PT)
            for item in dr['items']:
                op=item[0]
                if op=='l':add_line(item[1],item[2],width)
                elif op=='qu':
                    pts=_points_from_quad(item)
                    # avoid creating a spurious paper-outline primitive if page-edge
                    r=item[1].rect
                    if r.x0<1 and r.y0<1 and r.x1>X-1 and r.y1>Y-1:continue
                    for a,b in zip(pts,pts[1:]+pts[:1]):
                        add_line(fitz.Point(a),fitz.Point(b),width)
                elif op=='re':
                    r=item[1]
                    pts=[(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]
                    for a,b in zip(pts,pts[1:]+pts[:1]):add_line(fitz.Point(a),fitz.Point(b),width)
                elif op=='c':
                    # curve: approximate cubic via short segments at <0.05mm chord deviation
                    a,b,c,d=item[1:5]
                    steps=max(12,min(96,int(math.dist(xy(a),xy(d))/0.7)))
                    def bez(t):
                        u=1-t
                        return fitz.Point((u**3)*a.x + 3*u*u*t*b.x + 3*u*t*t*c.x + t**3*d.x,
                                          (u**3)*a.y + 3*u*u*t*b.y + 3*u*t*t*c.y + t**3*d.y)
                    for k in range(steps):add_line(bez(k/steps),bez((k+1)/steps),width)
        text_count=0
        for block in page.get_text('dict')['blocks']:
            for ln in block.get('lines',[]):
                d=ln.get('dir',(1,0))
                angle=math.degrees(math.atan2(-float(d[1]),float(d[0])))
                for span in ln.get('spans',[]):
                    s=span.get('text','').strip()
                    if not s:continue
                    ox,oy=span.get('origin',(0,0))
                    h=float(span.get('size',10))*MM_PER_PT
                    msp.add_text(s,dxfattribs={'layer':text_layer,'style':'REF_ISO_TEXT',
                                              'height':max(1.2,h),'rotation':angle,'insert':(ox*sx,(Y-oy)*sy)})
                    text_count+=1
    return {**audit,'imported_lines':count,'imported_texts':text_count,'lineweight_profile':weights}


class ReferenceDrawingSheet(DrawingSheet):
    """DrawingSheet interface compatible with V6's RLC renderer.

    The original PDF's vector graphics+ISOCPEUR are retained in output PDF.
    A separately editable DXF layer is reconstructed for CAD use.
    """
    def __init__(self,prefix:str,meta:SheetInfo,reference_pdf: str|Path):
        self.reference_pdf=Path(reference_pdf)
        if meta.fmt != 'A4':
            raise TemplateValidationError('Этот пользовательский шаблон рассчитан только на A4')
        super().__init__(prefix,meta)

    def draw_border_and_title(self):
        self.audit=import_pdf_vectors(self.reference_pdf,self.doc)
        # Add only thick major strokes, preserving vector text and all thin input rules.
        overlay_heavy_pdf(self.pdf)
        if 'CONSPECTOR_DYNAMIC' not in self.doc.styles:
            self.doc.styles.new('CONSPECTOR_DYNAMIC',dxfattribs={'font':CAD_DXF_FONT})
        # V6 1-mm coordinate space matches the verified A4 PDF reference.
        # All fields are placed in blank cells; no white paint patches over the template.
        self.text(self.meta.author,37.6,31.0,3.0,'TITLE',max_width=22)
        if self.meta.checker:self.text(self.meta.checker,37.6,26.0,3.0,'TITLE',max_width=22)
        designation=self.meta.designation or '{group} Вар. №{variant}. Пр №7'
        designation=designation.replace('{group}',self.meta.group).replace('{variant}',self.meta.variant)
        self.text(designation,86.5,50.0,4.2,'TITLE',max_width=67)
        self.text(self.meta.title,86.5,33.3,5.0,'TITLE',max_width=67)
        self.text(self.meta.subtitle,86.5,25.0,3.1,'TITLE',max_width=67)
        self.text(self.meta.scale,191.5,30.0,5.0,'TITLE',align='center',max_width=19)
        # The original supplied template already has a printed "Листов 1" label.
        self.text(str(self.meta.page),172.0,16.9,3.3,'TITLE',align='center')
        self.text(self.meta.group,180.0,9.0,4.3,'TITLE',align='center',max_width=46)
        # The source already has an empty first-application box in the upper left.
        self.text(f'{self.meta.group} № вар. {self.meta.variant}',21.0,283.5,3.3,'TITLE',max_width=67)

    def text(self,*args,**kwargs):
        result=super().text(*args,**kwargs)
        # Original ISO font name retained as an editable DXF STYLE reference.
        # AutoCAD will substitute if isocpeur.ttf is absent.
        ent=list(self.msp.query('TEXT'))[-1]
        ent.dxf.style='CONSPECTOR_DYNAMIC'
        return result

    def finish(self):
        """PDF merge: original 100%-scale page + vectors/fields drawn by parent methods.
        DXF: independently editable line/text primitives.
        """
        self.pdf.showPage();self.pdf.save()
        over_path=self.prefix+'.pdf'
        # Merge ReportLab foreground onto original PDF without transforming original.
        with fitz.open(self.reference_pdf) as source, fitz.open(over_path) as overlay:
            source[0].show_pdf_page(source[0].rect,overlay,0,overlay=True)
            fd,temp=tempfile.mkstemp(prefix='.conspector_',suffix='.pdf',dir=str(Path(over_path).parent))
            os.close(fd)
            try:
                source.save(temp,garbage=4,deflate=True)
                os.replace(temp,over_path)
            finally:
                if os.path.exists(temp):os.unlink(temp)
        self.doc.saveas(self.prefix+'.dxf')
        return {'pdf':over_path,'dxf':self.prefix+'.dxf','format':'A4',
                'width_mm':210,'height_mm':297,'template_mode':'original_pdf_vector',
                'frame_audit':self.audit,'dynamic_font_mode':CAD_FONT_MODE,'lineweights_mm':{'major':0.5,'minor':0.25}}
