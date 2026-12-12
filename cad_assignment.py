"""Conservative metadata extractor for student CAD assignments supplied as PDF.

Does NOT infer netlists or 3D assemblies. Only extracts grounded textual metadata,
reports all competing candidates, and demands explicit student confirmation before CAD.
"""
from __future__ import annotations
import re
import fitz
from pathlib import Path

_VARIANTS=(
    r'\bвар(?:иант)?\.?\s*(?:№\s*)?(\d{1,3})\b',
    r'\b№\s*вар(?:иант)?\.?\s*(\d{1,3})\b',
    r'\bvariant\s*#?\s*(\d{1,3})\b',
)
_GROUP_RE=r'\b\d{2}-\d{3}-\d{2}-\d{2}\b'
_LABELS_RE=r'(?<![A-Za-zА-Яа-я])(?:[RLCE])\s*\d{1,3}\b'


def parse_text(text:str):
    # Newlines in CAD export often separate 'Вар', '№', '26'.
    continuous=re.sub(r'\s+',' ',text or '').replace('\u00a0',' ')
    variants=set()
    for pat in _VARIANTS:
        for v in re.findall(pat,continuous,re.I):
            if 0<int(v)<=999:variants.add(int(v))
    groups=sorted(set(re.findall(_GROUP_RE,continuous)))
    electrical=bool(re.search(r'электрич|\bRLC\b|принципиальн|цеп[ьи]',continuous,re.I))
    assembly=bool(re.search(r'сборочн|разрез|сечени|узел',continuous,re.I))
    labels=sorted(set(re.findall(_LABELS_RE,continuous)))
    typ='electrical' if electrical and not assembly else 'mechanical_assembly' if assembly and not electrical else 'mixed' if assembly and electrical else 'unknown'
    return {'variants':sorted(variants),'groups':groups,'type':typ,'component_labels':labels,
            'has_form_labels':bool(re.search(r'Разраб\.?|Пров\.?',continuous,re.I)),
            'excerpt':continuous[:220]}


def inspect_student_assignment(source):
    if isinstance(source,(bytes,bytearray)):
        if len(source)>18_000_000:raise ValueError('PDF слишком большой')
        doc=fitz.open(stream=bytes(source),filetype='pdf')
    else:
        p=Path(source)
        if p.stat().st_size>18_000_000:raise ValueError('PDF слишком большой')
        doc=fitz.open(p)
    with doc:
        if not 1<=len(doc)<=8:raise ValueError('Поддерживаются PDF до 8 страниц')
        reports=[]
        for page in doc:
            text=page.get_text('text')
            found=parse_text(text)
            found.update({'page':page.number+1,'vector_paths':len(page.get_drawings()),'word_count':len(page.get_text('words'))})
            reports.append(found)
    allvariants=sorted(set(v for r in reports for v in r['variants']))
    allgroups=sorted(set(g for r in reports for g in r['groups']))
    types=set(r['type'] for r in reports)-{'unknown'}
    type_=next(iter(types)) if len(types)==1 else 'unknown'
    mode='user_confirmation_required'
    reasons=[]
    if len(allvariants)!=1:reasons.append('Не найден единственный подтверждённый номер варианта')
    if len(allgroups)!=1:reasons.append('Номер группы отсутствует или неоднозначен')
    if type_=='unknown':reasons.append('Тип инженерного задания не распознан однозначно')
    if sum(p['word_count'] for p in reports)<3:reasons.append('Слова переведены в контуры: текст не извлекается без отдельного распознавания')
    if not reasons:mode='metadata_extracted_pending_confirmation'
    return {'status':mode,'candidate_variant':allvariants[0] if len(allvariants)==1 else None,
            'candidate_group':allgroups[0] if len(allgroups)==1 else None,
            'candidate_type':type_,'pages':reports,'warnings':reasons,
            'requires_name':True,'requires_checker_confirmation':True,
            'can_redraw_automatically':False,
            'reason':'Данные из PDF — только подсказки. Геометрия, соединения, размеры и состав требуют отдельной модели и валидации.'}
