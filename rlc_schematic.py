"""Conspector V6: declarative RLC schematic prototype in millimetres.

Schematic topology is encoded explicitly from visually checked educational examples.
No circuit topology is inferred from arbitrary PDFs.  Output is vector PDF+DXF.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import math
from collections import Counter
from gost_layout import DrawingSheet, SheetInfo, FONT
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.units import mm

class CircuitSpecError(ValueError): pass

@dataclass(frozen=True)
class Component:
    kind: str
    label: str
    at: tuple[float,float]
    direction: str = 'H'  # H or V
    reverse: bool = False  # direction of EMF source arrow

@dataclass
class CircuitSpec:
    info: SheetInfo
    wires: list
    components: list[Component]
    junctions: list[tuple[float,float]]


def _component_kind(label):
    v=label.upper().strip()
    if v.startswith('R'):return 'R'
    if v.startswith('L'):return 'L'
    if v.startswith('C'):return 'C'
    if v.startswith('E'):return 'E'
    raise CircuitSpecError(f'Неизвестный компонент: {label}')


def _axis(p,vertical):return (0,1) if vertical else (1,0)

def _rot(pt,ang):
    x,y=pt
    return (-y,x) if ang=='V' else (x,y)


def _draw_symbol(sheet:DrawingSheet,comp:Component):
    x,y=comp.at
    ang=comp.direction.upper()
    if ang not in ('H','V'):raise CircuitSpecError('Ориентация H/V')
    k=comp.kind
    dx,dy=_axis(None,ang=='V')
    def p(a,b=0):
        xx,yy=_rot((a,b),ang)
        return (x+xx,y+yy)
    def ln(a,b,aa,bb,w=.35):sheet.line(p(a,b),p(aa,bb),layer='SYMBOL',width=w)
    if k=='R':
        # Rectangle resistor: two leads, 10 x 4 mm.
        ln(-9,0,-5,0); sheet.poly([p(-5,-2),p(5,-2),p(5,2),p(-5,2)],True,'SYMBOL',.45);ln(5,0,9,0)
    elif k=='C':
        ln(-9,0,-1.25,0);ln(1.25,0,9,0)
        ln(-1.25,-4.3,-1.25,4.3,.55);ln(1.25,-4.3,1.25,4.3,.55)
    elif k=='L':
        ln(-9,0,-5.6,0);ln(5.6,0,9,0)
        # Four semicircular humps, derived from arcs; no sinusoidal approximation.
        for q in range(4):
            center=-4.2+2.8*q
            pts=[p(center+1.4*math.cos(math.pi-j*math.pi/16),1.4*math.sin(math.pi-j*math.pi/16)) for j in range(17)]
            sheet.poly(pts,False,'SYMBOL',.35)
    elif k=='E':
        ln(-9,0,-4.3,0);ln(4.3,0,9,0)
        sheet.circle(x,y,4.3,'SYMBOL',.35)
        # Arrow shows EMF reference direction, direction reversed by 'reverse' not yet supported.
        sgn=-1 if comp.reverse else 1
        sheet.line(p(-2.4*sgn,0),p(2.3*sgn,0),'SYMBOL',.32)
        sheet.line(p(2.3*sgn,0),p(.5*sgn,1),'SYMBOL',.32)
        sheet.line(p(2.3*sgn,0),p(.5*sgn,-1),'SYMBOL',.32)
    else:raise CircuitSpecError('Неизвестный тип')
    # Labels outside symbol body, 2.8-mm high; next to vertical, above horizontal.
    if ang=='H':
        sheet.text(comp.label,x+1,y+5.3,2.8,'TEXT',align='center')
    else:
        sheet.text(comp.label,x+5.3,y+1.1,2.8,'TEXT')


def _intersects(a,b):
    return not(a[2]<b[0] or b[2]<a[0] or a[3]<b[1] or b[3]<a[1])


def validate(spec:CircuitSpec):
    """Hard geometric and semantic checks prior to export."""
    if not spec.wires or not spec.components:
        raise CircuitSpecError('Пустая схема')
    labels=[c.label for c in spec.components]
    dup=[k for k,n in Counter(labels).items() if n>1]
    if dup:raise CircuitSpecError('Повторяющиеся обозначения: '+', '.join(dup))
    allowed=('R','L','C','E')
    for c in spec.components:
        if c.kind not in allowed or not c.label.upper().startswith(c.kind):
            raise CircuitSpecError(f'Некорректный тип или метка: {c.label}')
        x,y=c.at
        if not(30<x<195 and 78<y<280):raise CircuitSpecError(f'Объект {c.label} вне поля A4')
    for u,v,_labels in spec.wires:
        if u==v:raise CircuitSpecError('Нулевая линия провода')
        if abs(u[0]-v[0])>1e-7 and abs(u[1]-v[1])>1e-7:
            raise CircuitSpecError('Провода должны идти ортогонально')
    # Every element must be part of exactly one branch (no orphan components).
    allrefs=[label for _a,_b,refs in spec.wires for label in refs]
    if Counter(allrefs)!=Counter(labels):
        raise CircuitSpecError('Несогласованность списка компонентов и ветвей')
    # Label-to-label and label-to-symbol footprint collision check.
    labelboxes=[]
    for c in spec.components:
        x,y=c.at
        width=pdfmetrics.stringWidth(c.label,FONT,2.8*mm)/mm
        if c.direction=='H':
            box=(x+1-width/2,y+5.0,x+1+width/2,y+8.7)
        else:
            box=(x+5.1,y+.8,x+5.1+width,y+4.3)
        labelboxes.append(box)
    for i in range(len(labelboxes)):
        for j in range(i+1,len(labelboxes)):
            if _intersects(labelboxes[i],labelboxes[j]):
                raise CircuitSpecError(f'Подписи {labels[i]} и {labels[j]} пересекаются')
    # Distinct component bodies should never overlap.
    boxes=[]
    for c in spec.components:
        x,y=c.at
        boxes.append((x-8,y-4,x+8,y+4) if c.direction=='H' else (x-4,y-8,x+4,y+8))
    for i in range(len(boxes)):
        for j in range(i+1,len(boxes)):
            if _intersects(boxes[i],boxes[j]):raise CircuitSpecError(f'Перекрываются {labels[i]} и {labels[j]}')
    return True


def _wire_with_symbols(sheet, start, end, comps:list[Component]):
    """Orthogonal branch routing, gaps at each 18-mm component symbol."""
    x1,y1=start;x2,y2=end
    if not(math.isclose(x1,x2) or math.isclose(y1,y2)):
        raise CircuitSpecError(f'Неортогональная ветвь: {start} -> {end}')
    dist=math.hypot(x2-x1,y2-y1)
    dx=(x2-x1)/dist;dy=(y2-y1)/dist
    points=[(0,start)]
    centers=[]
    for c in comps:
        v=(c.at[0]-x1)*dx+(c.at[1]-y1)*dy
        deviation=abs((c.at[0]-x1)*dy-(c.at[1]-y1)*dx)
        if deviation>1e-5 or not(9 < v <dist-9):raise CircuitSpecError(f'{c.label}: компонент не лежит на ветви')
        expected='V' if abs(dy)>0.5 else 'H'
        if c.direction!=expected:raise CircuitSpecError('Ориентация компонента не совпадает с проводом')
        centers.append(v)
    if len(centers)!=len(set(round(v,3) for v in centers)):
        raise CircuitSpecError('Два элемента в одной точке')
    prev=0
    for v in sorted(centers):
        if v-prev<9:raise CircuitSpecError('Недостаточный интервал компонентов')
        a=(x1+dx*prev,y1+dy*prev)
        b=(x1+dx*(v-9),y1+dy*(v-9))
        if math.hypot(a[0]-b[0],a[1]-b[1])>0.01:sheet.line(a,b,'WIRE',.35)
        prev=v+9
    if dist-prev>0.01:sheet.line((x1+dx*prev,y1+dy*prev),end,'WIRE',.35)


def draw_circuit(prefix,spec:CircuitSpec,reference_pdf=None):
    validate(spec)
    if reference_pdf:
        from reference_frame import ReferenceDrawingSheet
        sheet=ReferenceDrawingSheet(prefix,spec.info,reference_pdf)
    else:
        sheet=DrawingSheet(prefix,spec.info)
    # For wiring each branch holds endpoints plus ordered component labels.
    lookup={c.label:c for c in spec.components}
    for begin,end,ids in spec.wires:
        _wire_with_symbols(sheet,begin,end,[lookup[label] for label in ids])
    for comp in spec.components:_draw_symbol(sheet,comp)
    for (x,y) in set(spec.junctions):
        sheet.circle(x,y,.65,'WIRE',.45)
    res=sheet.finish()
    res['components']=len(spec.components)
    res['branches']=len(spec.wires)
    res['notes']=['Прототип по визуально изученному учебному примеру, топология переписана вручную.','Соответствие применимым частям ЕСКД и электрическая корректность требуют независимой проверки.']
    return res


def example_spec(variant:int, author='Учебный образец',checker='Ногай А.А.',group='05-062-26-21'):
    """Visually transcribed from three uploaded PDF examples, not image-traced.

    Variant 1: ПР7_ВАР1...pdf. Variant 26: Пр7_Вар26_Кливцов.pdf.
    All coordinates are layout mm; branches retain distinct electrical topology.
    """
    if variant not in (1,26):raise CircuitSpecError('В прототипе доступны образцы вариантов 1 и 26')
    if variant==1:
        info=SheetInfo(fmt='A4',group=group,variant='1',author=author,checker=checker,
                       title='Разветвлённая RLC цепь', subtitle='Схема электрическая принципиальная',
                       designation=f'{group} Вар. №1 Пр. №7 Э3')
        x=(62.,111.,166.);yt,ym,yb=(226.,170.,106.)
        # Each branch contains its own labels; no phantom crossing connections.
        blocks=[
            ((x[0],yt),(x[1],yt),[('L','L2',82),('R','R3',101)]),
            ((x[1],yt),(x[2],yt),[('R','R5',132),('R','R6',152)]),
            ((x[0],ym),(x[1],ym),[('E','E1',81),('C','C2',101)]),
            ((x[1],ym),(x[2],ym),[('E','E2',132),('E','E3',153)]),
            ((x[0],yb),(x[1],yb),[('R','R2',79),('L','L3',100)]),
            ((x[1],yb),(x[2],yb),[('C','C5',128),('R','R7',151)]),
            ((x[0],yt),(x[0],ym),[('R','R1',201)]),
            ((x[0],ym),(x[0],yb),[('C','C1',150),('L','L1',125)]),
            ((x[1],yt),(x[1],ym),[('L','L4',207),('C','C3',187)]),
            ((x[1],ym),(x[1],yb),[('R','R4',145),('C','C4',122)]),
            ((x[2],yt),(x[2],ym),[('C','C6',199)]),
            ((x[2],ym),(x[2],yb),[('L','L5',148),('C','C7',125)]),
        ]
    else:
        info=SheetInfo(fmt='A4',group=group,variant='26',author=author,checker=checker,
                       title='Разветвлённая RLC цепь', subtitle='Схема электрическая принципиальная',
                       designation=f'{group} Вар. №26 Пр. №7')
        x=(58.,111.,167.);yt,ym,yb=(224.,170.,107.)
        blocks=[
            ((x[0],yt),(x[1],yt),[('R','R2',76),('L','L2',98)]),
            ((x[1],yt),(x[2],yt),[('R','R5',130),('E','E2',153)]),
            ((x[0],ym),(x[1],ym),[('E','E1',76),('R','R3',98)]),
            ((x[1],ym),(x[2],ym),[('C','C4',131),('C','C5',153)]),
            ((x[0],yb),(x[1],yb),[('C','C2',84)]),
            ((x[1],yb),(x[2],yb),[('R','R6',138)]),
            ((x[0],yt),(x[0],ym),[('C','C1',195)]),
            ((x[0],ym),(x[0],yb),[('R','R1',148),('L','L1',123)]),
            ((x[1],yt),(x[1],ym),[('C','C3',197)]),
            ((x[1],ym),(x[1],yb),[('R','R4',148),('L','L3',124)]),
            ((x[2],yt),(x[2],ym),[('L','L4',206),('C','C6',184)]),
            ((x[2],ym),(x[2],yb),[('R','R7',148),('R','R8',126)]),
        ]
    ws=[];allcomp=[]
    for a,b,items in blocks:
        cp=[]
        for kind,label,val in items:
            if a[1]==b[1]:pt=(float(val),a[1]);orientation='H'
            else:pt=(a[0],float(val));orientation='V'
            allcomp.append(Component(kind,label,pt,orientation, reverse=(label=='E3' and variant==1) or (label=='E2' and variant==26)));cp.append(label)
        ws.append((a,b,cp))
    nodes=[(x[0],ym),(x[1],yt),(x[1],ym),(x[1],yb),(x[2],ym)]
    return CircuitSpec(info,ws,allcomp,nodes)


def generate_example(prefix,variant,author='Учебный образец',checker='',group='05-062-26-21',reference_pdf=None):
    return draw_circuit(prefix,example_spec(variant,author,checker,group),reference_pdf=reference_pdf)
