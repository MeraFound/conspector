"""Extract an exact row of Table 3.2 from user-provided practice 8 PDF.

This extracts *assignments*, not symbol geometry or circuit topology.
"""
import re
import fitz

# Exact left/right column limits measured from the table in the supplied PDF;
# the cropped phrase fragments are reconstructed by word positions.
COLUMN_BOUNDS=(160,218,281,341,375,430,491,551,611,672,737)


def extract_variant(pdf_path, variant=17):
    with fitz.open(pdf_path) as doc:
        page = next((p for p in doc if 'Таблица 3.2' in p.get_text()),None)
        if page is None: raise ValueError('Таблица 3.2 не найдена')
        words=page.get_text('words')
        candidates=[w for w in words if w[4]==str(variant) and w[0]<160]
        if len(candidates)!=1: raise ValueError('Строка варианта не распознана однозначно')
        y0,y1=candidates[0][1],candidates[0][3]
        # Handle wrapped element types, never mix next/previous row.
        # 17 is at 461.8..478.5; wrapped KK II is also in the same table cell.
        center=(y0+y1)/2
        row_top=center-10
        row_bottom=center+12
        values=[]
        for left,right in zip(COLUMN_BOUNDS,COLUMN_BOUNDS[1:]):
            selected=[w for w in words if (w[0]+w[2])/2>=left and (w[0]+w[2])/2<right
                      and (w[1]+w[3])/2>=row_top and (w[1]+w[3])/2<=row_bottom]
            selected.sort(key=lambda w:(round(w[1]/7),w[0]))
            value=' '.join(w[4] for w in selected)
            value=' '.join(value.split())
            values.append(value)
        # Table has split words in one cell (KK type II) and we preserve it.
        values=[re.sub(r'(?i)\b(KK|QF|KM)\s+тип\s+([IVX]+)\)',lambda m:f'{m.group(1)} тип {m.group(2)})',s) for s in values]
        expected=['QF тип II)','KM тип I)','KK тип I)','FU','KK тип II)',
                  'QF тип I)','KM тип I)','FU','SF','-']
        if variant==17 and values!=expected:
            raise ValueError(f'Вариант 17 не прошёл верификацию: {values}')
        return {'variant':variant,'items':dict(zip(range(1,11),values)),
                'source_page':page.number+1,'warnings':['Позиции не определяют схему соединений: нужен рисунок 3.2 и УГО из таблицы 3.3','Масштаб электрической схемы не указывается по методичке']}
