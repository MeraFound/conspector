"""Inspection and nonsemantic vector-reference import for supplied CAD PDF.

Never infers an electrical netlist from page glyphs, and never invents missing dimensions.
Converts page geometry only when explicitly requested; resulting DXF is REFERENCE,
not a fully reconstructed engineering CAD document.
"""
from __future__ import annotations
import re
from pathlib import Path
import fitz
import ezdxf

class PDFCADInputError(ValueError):pass

ALLOWED_MAX_BYTES=18_000_000
ALLOWED_MAX_PAGES=8
ALLOWED_PATHS=15_000


def inspect_pdf(path_or_bytes)->dict:
    if isinstance(path_or_bytes,(bytes,bytearray)):
        if len(path_or_bytes)>ALLOWED_MAX_BYTES:raise PDFCADInputError('PDF слишком большой')
        d=fitz.open(stream=bytes(path_or_bytes),filetype='pdf')
    else:
        src=Path(path_or_bytes)
        if src.stat().st_size>ALLOWED_MAX_BYTES:raise PDFCADInputError('PDF слишком большой')
        d=fitz.open(src)
    with d as pdf:
        if not 1<=len(pdf)<=ALLOWED_MAX_PAGES:
            raise PDFCADInputError(f'Допустимо 1–{ALLOWED_MAX_PAGES} страниц')
        pages=[]
        for i,p in enumerate(pdf):
            w,h=p.rect.width*25.4/72,p.rect.height*25.4/72
            known = {'A4':(210,297),'A3':(297,420),'A2':(420,594),'A1':(594,841)}
            fmt=next((name for name,(a,b) in known.items() if min(abs(w-a)+abs(h-b),abs(w-b)+abs(h-a))<2.5),None)
            vec=p.get_drawings();texts=p.get_text('words')
            text=p.get_text('text')
            words=len(texts)
            found=re.findall(r'(?:вариант|вар(?:иант)?\.?|var)\s*(?:№\s*)?([0-9]{1,3})',text,re.I)
            group=re.findall(r'\b\d{2}-\d{3}-\d{2}-\d{2}\b',text)
            labels=sorted(set(re.findall(r'(?<![A-Za-zА-Яа-я])(?:[RLCE])\s*\d{1,3}\b',text)))
            pages.append({
               'page':i+1,'format':fmt,'orientation':'portrait' if h>=w else 'landscape',
               'width_mm':round(w,2),'height_mm':round(h,2),'vector_paths':len(vec),
               'text_words':words,'extractable_text':bool(words),
               'variants_in_text':found[:10], 'groups_in_text':group[:10],
               'components_in_text':labels[:100],
               'note':('Текст отсутствует или переведён в контуры; смысл схемы автоматически не установлен.' if words<3 else 'Есть извлекаемый текст; геометрия и электрические соединения требуют проверки.')})
        return {'pages':pages,'semantic_circuit_extracted':False,'ready_for_automatic_redraw':False,
                'recommended_action':'Выделить технические требования, вариант и исходную геометрию; подтвердить компоненты, связи и размеры перед построением.'}


def trace_reference_pdf(pdf_file:str,output_dxf:str,page_index=0):
    """Convert PDF stroked shapes to a REFERENTIAL DXF in real page-millimetre scale.

    Text glyphs, dimensions, fills, grouping, CAD block names and connectivity are NOT recovered.
    Cubic Beziers are approximated as polylines. Input PDF coordinates y-down; output y-up.
    """
    doc=ezdxf.new('R2010')
    doc.header['$INSUNITS']=4
    doc.layers.new('REFERENCE',dxfattribs={'color':8})
    m=doc.modelspace()
    with fitz.open(pdf_file) as pdf:
        if page_index<0 or page_index>=len(pdf):raise PDFCADInputError('Страница отсутствует')
        page=pdf[page_index]
        H=page.rect.height*25.4/72
        scale=25.4/72
        paths=page.get_drawings()
        if len(paths)>ALLOWED_PATHS:raise PDFCADInputError('Слишком много графических контуров')
        def xy(p):return (round(p.x*scale,5),round(H-p.y*scale,5))
        count=0
        for path in paths:
            for item in path['items']:
                op=item[0]
                if op=='l':
                    m.add_line(xy(item[1]),xy(item[2]),dxfattribs={'layer':'REFERENCE'});count+=1
                elif op=='re':
                    r=item[1]
                    vertices=[xy(fitz.Point(r.x0,r.y0)),xy(fitz.Point(r.x1,r.y0)),xy(fitz.Point(r.x1,r.y1)),xy(fitz.Point(r.x0,r.y1))]
                    m.add_lwpolyline(vertices,close=True,dxfattribs={'layer':'REFERENCE'});count+=1
                elif op=='c':
                    a,b,c,d=item[1:5]
                    arr=[]
                    for k in range(17):
                        t=k/16;u=1-t
                        v=a*(u*u*u)+b*(3*u*u*t)+c*(3*u*t*t)+d*(t*t*t)
                        arr.append(xy(v))
                    m.add_lwpolyline(arr,dxfattribs={'layer':'REFERENCE'});count+=1
                elif op=='qu':
                    q=item[1]; verts=[xy(q.ul),xy(q.ur),xy(q.lr),xy(q.ll)]
                    m.add_lwpolyline(verts,close=True,dxfattribs={'layer':'REFERENCE'});count+=1
    Path(output_dxf).parent.mkdir(parents=True,exist_ok=True)
    doc.saveas(output_dxf)
    return {'dxf':output_dxf,'primitive_count':count,
            'warning':'Это векторная подложка, НЕ восстановление блоков/UGO/размеров/электрических соединений. Контуры текста могут стать линиями.'}
