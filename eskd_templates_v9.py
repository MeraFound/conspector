"""Standalone CAD-9 parametric A3 sheets and A4 specification.

UNVERIFIED AGAINST USER'S SOURCE DWG. Those binary DWG assets are inventoried
but cannot be decoded without an external DWG reader. Use only as provisional
normalized templates and replace with a validated user DXF once available.

All geometry in millimetres. PDFs are physical A3/A4, DXF entities are editable.
This is not a certificate of ГОСТ compliance.
"""
from dataclasses import dataclass
from pathlib import Path
import ezdxf
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from gost_layout import DrawingSheet, SheetInfo, FONT, CAD_DXF_FONT

SIZES={'A3L':(420,297),'A3':(297,420),'A4':(210,297)}
FONTSTYLE='CONSPECTOR_CAD_V9'

class A3Drawing(DrawingSheet):
    """Improves editability: explicit CAD text style for newly inserted labels."""
    def __init__(self,prefix,meta):
        if meta.fmt not in ('A3','A3L'):
            raise ValueError('Выберите А3 вертикальный или горизонтальный')
        super().__init__(prefix,meta)
        if FONTSTYLE not in self.doc.styles:
            self.doc.styles.new(FONTSTYLE,dxfattribs={'font':CAD_DXF_FONT})
        for e in self.msp.query('TEXT MTEXT'):
            if e.dxf.layer == 'TEXT':e.dxf.style=FONTSTYLE
    def text(self,*args,**kwargs):
        before=len(self.msp)
        super().text(*args,**kwargs)
        # called also by inherited __init__ while doc styles may not exist yet
        if FONTSTYLE in self.doc.styles:
            newest=list(self.msp)[-1]
            if newest.dxftype()=='TEXT':newest.dxf.style=FONTSTYLE


def new_a3(prefix,orientation='landscape',group='05-062-26-21',author='Турбаев Тимур',
           checker='',variant='17',title='Электрическая схема',subtitle='Схема электрическая принципиальная',
           scale=''):
    fmt={'landscape':'A3L','portrait':'A3'}[orientation]
    info=SheetInfo(fmt=fmt,group=group,variant=variant,author=author,checker=checker,
                   title=title,subtitle=subtitle,scale=scale,project='Практическая работа №8',
                   designation='{group}.Вар. №{variant}.Пр. №8')
    return A3Drawing(prefix,info)


@dataclass
class SpecificationItem:
    section:str
    position:str=''
    designation:str=''
    name:str=''
    quantity:str=''
    note:str=''
    fmt:str=''
    zone:str=''

class SpecificationSheet:
    """Provisional A4 form2/2a specification, 185 mm table width.

    Column widths chosen in accordance with the familiar Form 1 layout:
    6/6/8/70/63/10/22 mm. Actual DWG still requires comparison.
    """
    widths=(6,6,8,70,63,10,22)
    headings=('Формат','Зона','Поз.','Обозначение','Наименование','Кол.','Примечание')
    page_w,page_h=210,297
    def __init__(self,prefix,author='Турбаев Тимур',checker='',group='05-062-26-21',designation='',title='Спецификация',first=True,page_no=1,page_total=1):
        self.prefix=str(prefix);Path(prefix).parent.mkdir(parents=True,exist_ok=True)
        self.author=author;self.checker=checker;self.group=group
        self.designation=designation or group+' СП'
        self.title=title;self.first=first;self.page_no=page_no;self.page_total=page_total
        self.c=Canvas(self.prefix+'.pdf',pagesize=(210*mm,297*mm))
        self.doc=ezdxf.new('R2010');self.doc.header['$INSUNITS']=4
        self.msp=self.doc.modelspace()
        for name in ('FRAME_MAIN','FRAME_THIN','SPEC_TEXT'):
            self.doc.layers.new(name,dxfattribs={'color':7})
        self.doc.styles.new(FONTSTYLE,dxfattribs={'font':CAD_DXF_FONT})
        self.placed=[]
        self._setup()
    def line(self,x1,y1,x2,y2,weight=.25):
        w=50 if weight>=.4 else 25
        self.msp.add_line((x1,y1),(x2,y2),dxfattribs={'layer':'FRAME_MAIN' if w==50 else 'FRAME_THIN','lineweight':w})
        self.c.setLineWidth(weight*mm);self.c.line(x1*mm,y1*mm,x2*mm,y2*mm)
    def box(self,x,y,w,h,weight=.5):
        for a,b in [((x,y),(x+w,y)),((x+w,y),(x+w,y+h)),((x+w,y+h),(x,y+h)),((x,y+h),(x,y))]:
            self.line(*a,*b,weight)
    def label(self,s,x,y,h=2.5,width=None,angle=0):
        s=str(s)
        if width is not None:
            if pdfmetrics.stringWidth(s,FONT,h*mm) > width*mm:
                # no silent clipping/truncation of arbitrary text
                raise ValueError(f'Текст не помещается ({width} мм): {s}')
        self.c.saveState();self.c.translate(x*mm,y*mm);self.c.rotate(angle);self.c.setFont(FONT,h*mm);self.c.drawString(0,0,s);self.c.restoreState()
        self.msp.add_text(s,dxfattribs={'layer':'SPEC_TEXT','style':FONTSTYLE,'height':h,
                                        'insert':(x,y),'rotation':angle})
    def _setup(self):
        w,h=210,297;title_top=45 if self.first else 20
        self.box(20,5,185,287,.5)
        # Form-2/2a block: rectangular data region at right bottom
        self.box(20,5,185,title_top-5,.5)
        if self.first:
            self.line(20,25,205,25,.5)
            self.line(85,5,85,45,.5)
            self.line(155,5,155,45,.25)
            self.line(175,5,175,45,.25)
            self.label('Разраб.',22,36,2.2)
            self.label(self.author,42,36,2.3,width=42)
            self.label('Пров.',22,29,2.2)
            if self.checker:self.label(self.checker,42,29,2.3,width=42)
            self.label(self.designation,88,34,3.2,width=65)
            self.label(self.title,88,20,3.0,width=65)
            self.label('Лист',157,36,2.0)
            self.label('Листов',176,36,2.0)
            self.label(str(self.page_no),157,29,3.0)
            self.label(str(self.page_total),176,29,3.0)
            self.label(self.group,88,10,2.5,width=65)
        else:
            self.line(155,5,155,20,.25)
            self.label(self.designation,22,11,3,width=125)
            self.label('Лист',157,15,2)
            self.label(str(self.page_no),174,10,3)
        # specification table from title top to 292, 8-mm header
        boundaries=[20]
        for width in self.widths:boundaries.append(boundaries[-1]+width)
        assert abs(boundaries[-1]-205)<1e-9
        for x in boundaries[1:-1]:self.line(x,title_top,x,292,.25)
        header_bottom=277 # 15mm high header per form 1 of GOST 2.106-96
        self.line(20,header_bottom,205,header_bottom,.5)
        for i,(a,b) in enumerate(zip(boundaries,boundaries[1:])):
            label=self.headings[i]
            if label=='Формат':
                # vertical label fits narrow column, prevents illegible tiny text
                self.label('Формат',a+4,header_bottom+.5,1.65,angle=90)
            elif label=='Зона':self.label('Зона',a+4,header_bottom+.7,1.65,angle=90)
            else:self.label(label,a+1,header_bottom+2.5,1.85,width=b-a-1.5)
        self.cursor=header_bottom
        self.title_top=title_top
        self.bounds=boundaries
        self.row_count=0
        # faint line rules, real form 1: 8 mm row cadence
        y=header_bottom-8
        while y>title_top:
            self.line(20,y,205,y,.20)
            y-=8
    def _cell(self,j,v,y,font_size=2.4):
        if not v:return
        a,b=self.bounds[j:j+2]
        self.label(v,a+0.6,y,font_size,width=b-a-1.1)
    def add_section(self,section):
        if self.cursor-8 <= self.title_top:raise ValueError('Не хватает места на листе для секции')
        self.cursor-=8;self.row_count+=1
        self._cell(4,section,self.cursor+2.5,3)
    def add_item(self,item:SpecificationItem):
        if self.cursor-8 <= self.title_top:raise ValueError('Нужен следующий лист спецификации')
        self.cursor-=8;self.row_count+=1
        for j,v in enumerate([item.fmt,item.zone,item.position,item.designation,item.name,item.quantity,item.note]):
            self._cell(j,v,self.cursor+2.4,2.2)
        self.placed.append(item)
    def finish(self):
        self.c.showPage();self.c.save();self.doc.saveas(self.prefix+'.dxf')
        return {'pdf':self.prefix+'.pdf','dxf':self.prefix+'.dxf','page_mm':[210,297],
                'rows':self.row_count,'items':len(self.placed),'first':self.first}


def build_specification(prefix,sections,**kwargs):
    doc=SpecificationSheet(prefix,**kwargs)
    last=None
    for s,entries in sections:
        doc.add_section(s)
        for item in entries:
            if item.section!=s:raise ValueError(f'Некорректная секция: {item.section}')
            doc.add_item(item)
    return doc.finish()


def build_multipage_specification(prefix,sections,**kwargs):
    """Automatic A4 page breaks: Form 2 first sheet, compact Form 2a afterwards.

    Returns PDF (all sheets) and DXF files (one per sheet), never clips rows.
    """
    from collections import deque
    import fitz
    queues=deque()
    for section,entries in sections:
        queues.append(('section',section,None))
        for entry in entries:
            if entry.section != section:raise ValueError('Название раздела не совпадает с записью')
            queues.append(('item',section,entry))
    pages=[]
    page_no=1
    while queues:
        first=page_no==1
        capacity=28 if first else 32 # conservative, keep one row clear near stamp
        rows=[]
        last_section=None
        while queues and len(rows)<capacity:
            typ,sec,val=queues[0]
            if typ=='section' and len(rows)>=capacity-1 and len(queues)>1:
                break  # prevent orphan heading
            queues.popleft()
            rows.append((typ,sec,val))
            if typ=='section':last_section=sec
        if not rows:raise ValueError('Ошибка пагинации спецификации')
        pages.append(rows)
        page_no+=1
        if page_no>80:raise ValueError('Спецификация слишком длинная')
    outputs=[]
    for index,rows in enumerate(pages,1):
        obj=SpecificationSheet(f'{prefix}_page_{index}',first=(index==1),page_no=index,page_total=len(pages),**kwargs)
        # Do not duplicate a section title on later pages unless it is in source.
        for typ,sec,val in rows:
            if typ=='section':obj.add_section(sec)
            else:obj.add_item(val)
        outputs.append(obj.finish())
    final=f'{prefix}.pdf'
    with fitz.open() as merged:
        for o in outputs:
            with fitz.open(o['pdf']) as page_doc: merged.insert_pdf(page_doc)
        merged.save(final)
    return {'pdf':final,'dxf_pages':[o['dxf'] for o in outputs],
            'sheets':len(outputs),'items':sum(o['items'] for o in outputs)}
