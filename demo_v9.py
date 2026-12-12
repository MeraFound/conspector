"""Run reproducible, standalone demonstration. Not an import of binary DWG."""
import os,json
from pathlib import Path
from template_registry_v9 import inspect_zip
from practice8_v9 import extract_variant
from eskd_templates_v9 import new_a3, build_specification, SpecificationItem

ROOT=Path(__file__).resolve().parent.parent
D=ROOT/'demo';D.mkdir(exist_ok=True)
for ori in ('landscape','portrait'):
    draw=new_a3(str(D/f'a3_{ori}'),orientation=ori,author='Турбаев Тимур',variant='17',checker='Ногай А.А.',
                title='Электрическая схема',subtitle='Предварительный шаблон А3',scale='')
    left,bot,right,top=draw.content_bbox
    draw.text('ПОЛЕ ЧЕРТЕЖА — ТЕСТ ШАБЛОНА', (left+right)/2, (bot+top)/2, 4.5,align='center')
    draw.circle((left+right)/2,(bot+top)/2-21,10,width=.4)
    draw.finish()
items=[SpecificationItem(section='Документация',fmt='A3',designation='ДЕМО.000.СБ',name='Сборочный чертёж',quantity='1'),
       SpecificationItem(section='Детали',fmt='A4',position='1',designation='ДЕМО.001',name='Деталь 1',quantity='1'),
       SpecificationItem(section='Детали',fmt='A4',position='2',designation='ДЕМО.002',name='Деталь 2',quantity='2'),
       SpecificationItem(section='Стандартные изделия',position='3',name='Болт М8 (пример)',quantity='4')]
res=build_specification(str(D/'a4_specification_example'),[
    ('Документация',items[:1]),('Детали',items[1:3]),('Стандартные изделия',items[3:])],
    author='Турбаев Тимур',checker='Ногай А.А.',group='05-062-26-21',designation='ДЕМО.000 СП')
archives=[Path(os.environ[key]) for key in ('CONSPECTOR_A3_ZIP','CONSPECTOR_SPEC_ZIP') if os.environ.get(key)]
assignment=os.environ.get('CONSPECTOR_PRACTICE8_PDF')
analysis={'templates':[{'archive':p.name,'entries':inspect_zip(p)} for p in archives],
          'practice8':extract_variant(assignment,17) if assignment else {'status':'SKIP - set CONSPECTOR_PRACTICE8_PDF'},
          'specification_demo':res,
          'note':'A3 and specification frames are parametric re-creations, not DWG conversion. Example positions and parts are illustrative.'}
(D/'analysis.json').write_text(json.dumps(analysis,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'outputs':[p.name for p in D.iterdir()],'extract':analysis['practice8'],'spec':res},ensure_ascii=False,indent=2))
