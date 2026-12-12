"""Conspector CAD V10: source-first A3 PDF frame, dual vector PDF/DXF.

A source vector PDF supplies geometrical truth. No guessed cell positions.
Original PDF is embedded vectorially on a normalized physical A3 sheet.
A PDF with only rasters must be rejected: it is not an editable CAD source.
No DWG conversion, no claim of full ESKD certification.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import io
import math
import zipfile
import fitz
import ezdxf

PT_MM=25.4/72
A3=(420.0,297.0)
VALID_DXF_WEIGHTS=(13,18,20,25,30,35,40,50,53,60,70,80)

@dataclass(frozen=True)
class StamperData:
    group:str='05-062-26-21'
    variant:str='17'
    practical:str='8'
    student:str='Турбаев Тимур'
    checker:str=''
    title:str='Электрическая схема'
    subtitle:str='Схема электрическая принципиальная'
    scale:str=''  # Do not print scale on schematics unless demanded

# Top-left based in mm, geometry derived from attached blank frame PDF.
# slot=(minx, miny, maxx,maxy): text must FIT. No cross-cell overflow.
STAMP_CELLS={
    'designation':(295.5,237.5,414.0,246.5),
    'title':(295.5,247.5,414.0,261.5),
    'subtitle':(295.5,262.5,364.0,276.5),
    'group':(295.5,277.5,364.0,291.5),
    'student_label':(230.6,262.2,249.2,266.7),
    'student':(250.4,262.2,269.4,266.7),
    'checker_label':(230.6,267.2,249.2,271.7),
    'checker':(250.4,267.2,269.4,271.7),
    'lit_label':(365.5,262.4,379.4,266.7),
    'mass_label':(380.5,262.4,394.4,266.7),
    'scale_label':(395.5,262.4,414.4,266.7),
    'scale':(396.0,267.5,414.0,276.2),
    'page_label':(366,277.5,378.8,282.1),
    'pages_label':(381,277.5,394.8,282.1),
    'page':(366,283.1,378.8,290.8),
    'pages':(381,283.1,394.8,290.8),
}

def _q(v): return round(v,2)

def _source_geometry(path):
    d=fitz.open(path)
    if len(d)!=1: raise ValueError('Пока поддерживается один лист рамки')
    page=d[0]
    w,h=page.rect.width*PT_MM,page.rect.height*PT_MM
    if abs(w-420)>0.4 or abs(h-297)>0.4: raise ValueError(f'Не A3 горизонтальный: {w:.3f}×{h:.3f} мм')
    drawings=page.get_drawings()
    if len(drawings)<20: raise ValueError('В PDF слишком мало векторной геометрии')
    return d,w,h,drawings

def _extract_edges(drawings, sx,sy):
    """Gather horizontal/vertical edges. Both PDF rect and PDF line commands.
    Overlapping segments are unioned by intervals with maximal source lineweight.
    """
    groups={}
    n_rect,n_line,n_skipped=0,0,0
    def add(a,b,width):
        x1,y1=(a.x*PT_MM*sx,a.y*PT_MM*sy)
        x2,y2=(b.x*PT_MM*sx,b.y*PT_MM*sy)
        if abs(x1-x2)<=0.025 and abs(y1-y2)>0.025:
            k=('v',_q((x1+x2)/2));lo,hi=sorted((y1,y2))
        elif abs(y1-y2)<=0.025 and abs(x1-x2)>0.025:
            k=('h',_q((y1+y2)/2));lo,hi=sorted((x1,x2))
        else: return False
        groups.setdefault(k,[]).append((lo,hi,width))
        return True
    for p in drawings:
        if p.get('color') is None: continue # non-stroked fill isn't a CAD line
        width=p.get('width',0)*PT_MM*(sx+sy)/2
        # Source contains near-overlapping filled white rects: retain boundary only.
        for it in p['items']:
            if it[0]=='l':
                n_line+=1
                if not add(it[1],it[2],width):n_skipped+=1
            elif it[0]=='re':
                n_rect+=1;r=it[1]
                pts=[fitz.Point(r.x0,r.y0),fitz.Point(r.x1,r.y0),fitz.Point(r.x1,r.y1),fitz.Point(r.x0,r.y1)]
                for a,b in zip(pts,pts[1:]+pts[:1]):
                    if not add(a,b,width):n_skipped+=1
            else:n_skipped+=1
    edges=[]
    for (axis,coord),spans in groups.items():
        ends=sorted({_q(v) for lo,hi,_ in spans for v in (lo,hi)})
        for a,b in zip(ends,ends[1:]):
            if b-a<=0.02:continue
            mid=(a+b)/2
            covers=[v for lo,hi,v in spans if lo-0.02<=mid<=hi+0.02]
            if not covers:continue
            raw=max(covers)
            weight=min(VALID_DXF_WEIGHTS,key=lambda z:abs(z/100-raw))
            if edges and edges[-1][0]==axis and edges[-1][1]==coord and abs(edges[-1][3]-a)<0.025 and edges[-1][4]==weight:
                prev=list(edges[-1]);prev[3]=b;edges[-1]=tuple(prev)
            else:edges.append((axis,coord,a,b,weight))
    return edges,{'source_rectangles':n_rect,'source_segments':n_line,'unsupported_vector_commands':n_skipped,
                  'unique_edges':len(edges)}


def _font_from_archive(archive, face='ГОСТ тип В наклонный.ttf'):
    if not archive:return None,'fallback'
    with zipfile.ZipFile(archive) as z:
        match=next((n for n in z.namelist() if n.split('/')[-1].casefold()==face.casefold()),None)
        if not match:raise ValueError('Требуемого шрифта нет в архиве: '+face)
        return z.read(match),face

class SourceA3Frame:
    def __init__(self,source_pdf,font_archive=None,font_face='ГОСТ тип А наклонный.ttf'):
        self.source=Path(source_pdf)
        if not self.source.is_file():raise FileNotFoundError(source_pdf)
        self.ref,self.width,self.height,drawings=_source_geometry(self.source)
        self.sx=A3[0]/self.width;self.sy=A3[1]/self.height
        self.edges,self.geometry_info=_extract_edges(drawings,self.sx,self.sy)
        if self.geometry_info['unsupported_vector_commands']:
            raise ValueError('В исходном листе есть неподдерживаемые кривые/команды')
        self.fontbytes,self.font_mode=_font_from_archive(font_archive,font_face)
        self.font_face=font_face
        self.font=fitz.Font(fontbuffer=self.fontbytes) if self.fontbytes else fitz.Font('helv')
        self.txt=[]
        self.drawing_lines=[]

    def _fit(self,s,slot,height):
        x0,y0,x1,y1=slot
        if not s:return None
        if '\n' in s:raise ValueError('Многострочные значения не поддерживаются для одной ячейки')
        height=min(height,(y1-y0)*.73)
        if height<=0:raise ValueError('Некорректная ячейка')
        while self.font.text_length(s,fontsize=height/PT_MM)*PT_MM > (x1-x0)-.7 and height>1.4:
            height=round(height-.1,2)
        if self.font.text_length(s,fontsize=height/PT_MM)*PT_MM >(x1-x0)-.7:
            raise ValueError(f'Текст не помещается в графу {slot}: {s!r}')
        return {'text':s,'x':x0+0.3,'y':y0+min((y1-y0)*.70, (y1-y0)-.6), 'font_mm':height,'slot':slot}

    def _fit_title(self,s,slot,height=4.3):
        """Prefer two readable lines in the tall title cell, never shrink unreadably."""
        if not s: return []
        x0,y0,x1,y1=slot
        maxwidth=(x1-x0)-.9
        def tw(value,size): return self.font.text_length(value,fontsize=size/PT_MM)*PT_MM
        if tw(s,height)<=maxwidth:
            t=self._fit(s,slot,height)
            return [t]
        words=s.split()
        if len(words)<2: raise ValueError('Длинное наименование нельзя перенести по словам')
        for fs in (4.3,4.1,3.9,3.7,3.5,3.3):
            for split in range(1,len(words)):
                a=' '.join(words[:split]);b=' '.join(words[split:])
                if max(tw(a,fs),tw(b,fs)) <= maxwidth:
                    # two baseline positions, comfortably inside 14mm-high cell
                    lines=[]
                    for n,line in enumerate((a,b)):
                        lines.append({'text':line,'x':x0+.3,'y':y0+(5.5 if n==0 else 11.2),
                                      'font_mm':fs,'slot':slot})
                    return lines
        raise ValueError('Наименование слишком длинное для двух строк')

    def fill(self,meta:StamperData):
        if self.txt:raise ValueError('Данные штампа уже заполнены')
        designation=f'{meta.group}.Вар. №{meta.variant}.Пр. №{meta.practical}'
        entries={
            'designation':(designation,3.2),'title':(meta.title,3.5),
            'subtitle':(meta.subtitle,2.7),'group':(meta.group,3.2),
            'student_label':('Разраб.',1.9),'student':(meta.student,2.0),
            'checker_label':('Пров.',1.9),'checker':(meta.checker,2.0),
            'lit_label':('Лит.',1.7),'mass_label':('Масса',1.7),
            'scale_label':('Масштаб',1.7),'scale':(meta.scale,3.1),
            'page_label':('Лист',1.75),'pages_label':('Листов',1.75),
            'page':('1',2.8),'pages':('1',2.8),
        }
        self.txt=[]
        for k,(value,size) in entries.items():
            if k=='title':self.txt.extend(self._fit_title(value,STAMP_CELLS[k]));continue
            if (t:=self._fit(value,STAMP_CELLS[k],size)):self.txt.append(t)
        return self

    def add_line(self,x1,y1,x2,y2,weight_mm=.4):
        """Add real CAD line in top-left millimetre coordinates inside drawing field."""
        for x,y in ((x1,y1),(x2,y2)):
            if not (20.4<=x<=414.6 and 5.4<=y<=236.6):
                raise ValueError('Линия чертежа выходит за рабочую область или попадает в штамп')
        if weight_mm<=0:raise ValueError('Некорректная толщина')
        self.drawing_lines.append((x1,y1,x2,y2,weight_mm))

    def save(self,prefix,preview=True):
        prefix=Path(prefix);prefix.parent.mkdir(parents=True,exist_ok=True)
        pdfpath=str(prefix)+'.pdf';dxfpath=str(prefix)+'.dxf'
        p=fitz.open();page=p.new_page(width=A3[0]/PT_MM,height=A3[1]/PT_MM)
        # True A3 page; original source is 419.894x296.862 mm, normalized by <0.05%.
        page.show_pdf_page(page.rect,self.ref,0,keep_proportion=False,overlay=True)
        pdf_font='cadgostv10'
        if self.fontbytes:page.insert_font(fontname=pdf_font,fontbuffer=self.fontbytes)
        else:pdf_font='helv'
        for t in self.txt:
            page.insert_text((t['x']/PT_MM,t['y']/PT_MM),t['text'],fontname=pdf_font,fontsize=t['font_mm']/PT_MM,overlay=True)
        for x1,y1,x2,y2,w in self.drawing_lines:
            page.draw_line((x1/PT_MM,y1/PT_MM),(x2/PT_MM,y2/PT_MM),width=w/PT_MM,overlay=True)
        p.save(pdfpath,garbage=4,deflate=True);p.close()
        doc=ezdxf.new('R2013');doc.header['$INSUNITS']=4;doc.header['$MEASUREMENT']=1
        for name in ['FRAME_070','FRAME_030','FRAME_025','FRAME_OTHER','STAMP_TEXT','CAD_GEOMETRY']:
            doc.layers.new(name,dxfattribs={'color':7})
        style='CONSPECTOR_GOST_B_ITALIC'
        doc.styles.new(style,dxfattribs={'font':self.font_face if self.fontbytes else 'txt.shx'})
        msp=doc.modelspace()
        for axis,coordinate,a,b,w in self.edges:
            x1,y1,x2,y2=(coordinate,a,coordinate,b) if axis=='v' else (a,coordinate,b,coordinate)
            # Note PDF y-down, CAD y-up.
            msp.add_line((x1,A3[1]-y1),(x2,A3[1]-y2),dxfattribs={
                'layer':'FRAME_070' if w==70 else 'FRAME_030' if w==30 else 'FRAME_025' if w==25 else 'FRAME_OTHER',
                'lineweight':w})
        for t in self.txt:
            msp.add_text(t['text'],dxfattribs={'insert':(t['x'],A3[1]-t['y']),
                          'height':t['font_mm'],'style':style,'layer':'STAMP_TEXT','lineweight':25})
        for x1,y1,x2,y2,w in self.drawing_lines:
            weight=min(VALID_DXF_WEIGHTS,key=lambda k:abs(w*100-k))
            msp.add_line((x1,A3[1]-y1),(x2,A3[1]-y2),dxfattribs={'layer':'CAD_GEOMETRY','lineweight':weight})
        doc.saveas(dxfpath)
        if preview:
            with fitz.open(pdfpath) as docp:
                pix=docp[0].get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False)
                pix.save(str(prefix)+'.png')
        return {'pdf':pdfpath,'dxf':dxfpath,'png':str(prefix)+'.png' if preview else None,
                'page_mm':list(A3),'geometry':self.geometry_info,
                'font_mode':self.font_mode,'stamp_fields':len(self.txt),'cad_lines':len(self.drawing_lines)}
