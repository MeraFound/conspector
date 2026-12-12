"""DWG template inventory and safe import decision, no implicit DWG support.

No raster/image is ever treated as an AutoCAD drawing. DWG remains opaque until
an external, licensed conversion to DXF is explicitly provided.
"""
from pathlib import Path
from zipfile import ZipFile
from dataclasses import dataclass, asdict
import hashlib
import ezdxf

DWG_VERSIONS={'AC1021':'AutoCAD 2007','AC1024':'AutoCAD 2010','AC1027':'AutoCAD 2013','AC1032':'AutoCAD 2018'}


def inspect_zip(path):
    out=[]
    with ZipFile(path) as z:
        for f in z.infolist():
            if not f.filename.lower().endswith(('.dwg','.dxf','.pdf')): continue
            raw=z.read(f)
            magic=raw[:6].decode('ascii','replace')
            ext=Path(f.filename).suffix.lower()
            out.append({'filename':f.filename,'format':ext[1:],'bytes':len(raw),
                        'sha256':hashlib.sha256(raw).hexdigest(),
                        'dwg_version':DWG_VERSIONS.get(magic,magic) if ext=='.dwg' else None,
                        'can_read_natively':ext in ('.dxf','.pdf')})
    return out


def validate_dxf_template(path, expected_mm=None):
    if Path(path).suffix.lower()!='.dxf':
        raise ValueError('Для редактируемого импорта необходим DXF (а не исходный DWG)')
    doc=ezdxf.readfile(str(path))
    issues=doc.audit()
    if issues.has_errors:
        raise ValueError('DXF не прошёл аудит')
    units=doc.header.get('$INSUNITS',0)
    if units != 4: raise ValueError(f'Неподтверждённые единицы DXF: INSUNITS={units}; нужны миллиметры')
    msp=doc.modelspace()
    bounds=None
    if expected_mm is not None:
        # Validate a *single* sheet. Multi-template DWGs must be exported
        # as separate DXFs before import; never guess which frame to use.
        from ezdxf import bbox
        w,h=map(float,expected_mm)
        if w<=0 or h<=0:raise ValueError('Некорректный формат листа')
        ext=bbox.extents(msp)
        if not ext.has_data:raise ValueError('Пустой DXF')
        left,bottom=ext.extmin.x,ext.extmin.y
        right,top=ext.extmax.x,ext.extmax.y
        bounds=[left,bottom,right,top]
        if (left < -1 or bottom < -1 or right>w+1 or top>h+1 or
                (right-left) < .7*w or (top-bottom)<.7*h):
            raise ValueError(f'Контуры DXF не соответствуют одному листу {w:g}×{h:g} мм; диапазон {bounds}')
    return {'units':'mm','entities':len(msp), 'layers':sorted(layer.dxf.name for layer in doc.layers),
            'expected_sheet':expected_mm, 'bounds_mm':bounds,
            'warning':'Проверить Layout и печать 1:1 в AutoCAD'}


def import_dxf_entities(source_dxf, dest_dxf, allow_existing=False):
    """Import only verified mm DXF geometry; no false DWG decoding.

    Imported modelspace may need to be moved to paper-space by the caller.
    Use a separate destination drawing so original blocks/layers are preserved.
    """
    from ezdxf.addons import Importer
    src_info=validate_dxf_template(source_dxf)
    out=Path(dest_dxf)
    if out.exists() and not allow_existing:raise FileExistsError(str(out))
    dst=ezdxf.new('R2010');dst.header['$INSUNITS']=4
    with_src=ezdxf.readfile(source_dxf)
    importer=Importer(with_src,dst)
    importer.import_modelspace()
    importer.finalize()
    err=dst.audit()
    if err.has_errors: raise ValueError('В импортированном DXF найдены ошибки')
    dst.saveas(str(out))
    return {**src_info,'output':str(out),'imported_entities':len(dst.modelspace())}
