"""CAD text font selection. Does not ship or redistribute user font assets.

ISOCPEUR is a mandatory choice only when the user has its actual TTF.
The PDF reference contains an embedded SUBSET, not the full alphabet.
A provided fonts-GOST.zip offers substitute GOST Type A/B fonts; never
misreport substitutes as genuine ISOCPEUR.
"""
from __future__ import annotations
import io
import os
from pathlib import Path
import tempfile
import zipfile
from fontTools.ttLib import TTFont as FontInspector
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

BASE=Path(__file__).resolve().parent
VALIDATION_CHARS='АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдежзийклмнопрстуфхцчшщъыьэюя0123456789№.- '


def _font_family(data:bytes):
    f=FontInspector(io.BytesIO(data),lazy=False)
    try:
        fam={r.toUnicode().lower() for r in f['name'].names if r.nameID in (1,4)}
        cmap=f.getBestCmap() or {}
        return fam, cmap
    finally:f.close()


def _register(font_name,bytes_or_path):
    if isinstance(bytes_or_path,bytes):
        # Some otherwise valid GOST fonts have a non-ASCII internal PostScript
        # name. ReportLab rejects those. Sanitize only an in-memory copy of
        # nameID=6; never alter or redistribute the student's original font.
        ft=FontInspector(io.BytesIO(bytes_or_path))
        try:
            for r in ft['name'].names:
                if r.nameID == 6:
                    r.string=font_name.encode('utf-16-be' if r.platformID==3 else 'latin1')
            out=io.BytesIO();ft.save(out);bytes_or_path=out.getvalue()
        finally:ft.close()
        with tempfile.TemporaryDirectory(prefix='conspector_typeface_') as directory:
            path=Path(directory)/('cadfont.ttf')
            path.write_bytes(bytes_or_path)
            pdfmetrics.registerFont(TTFont(font_name,str(path)))
    else:
        pdfmetrics.registerFont(TTFont(font_name,str(bytes_or_path)))


def select_cad_font():
    """Return (ReportLab font name, DXF filename, mode, full_cyrillic).

    Sources, in order:
    1) exact ISOCPEUR provided in environment or private local assets
    2) GOST_AU.TTF in user's own fonts-GOST.zip
    3) installed Cyrillic-capable fallback
    """
    candidates=[]
    if os.getenv('CONSPECTOR_ISOCPEUR_TTF'):
        candidates.append(Path(os.environ['CONSPECTOR_ISOCPEUR_TTF']))
    candidates.extend([BASE/'assets'/'ISOCPEUR.ttf',BASE/'fonts'/'ISOCPEUR.ttf'])
    for p in candidates:
        if not p.is_file():continue
        try:
            fam,cmap=_font_family(p.read_bytes())
            if not any('isocpeur' in s for s in fam):continue
            if not all(ord(c) in cmap for c in VALIDATION_CHARS):continue
            _register('ConspectorExactISO',p)
            return ('ConspectorExactISO','ISOCPEUR.ttf','exact_ISOCPEUR',True)
        except Exception:
            continue
    archive=Path(os.getenv('CONSPECTOR_GOST_ZIP') or BASE/'fonts-GOST.zip')
    if archive.is_file():
        try:
            with zipfile.ZipFile(archive) as z:
                face=os.getenv('CONSPECTOR_GOST_FACE','A_ITALIC').upper()
                # The practical work No.8 asks for GOST Type A, 75-degree slant.
                choices={
                    'A_ITALIC': ('ГОСТ тип А наклонный.ttf','gost type a','ConspectorGOSTAItalic'),
                    'B_ITALIC': ('ГОСТ тип В наклонный.ttf','gost type в','ConspectorGOSTBItalic'),
                    'AU':('GOST_AU.TTF','gost type au','ConspectorGOSTAU'),
                    'BU':('GOST_BU.TTF','gost type bu','ConspectorGOSTBU'),
                }
                target_name,expected,name=choices.get(face,choices['A_ITALIC'])
                target=next((n for n in z.namelist() if n.split('/')[-1].lower()==target_name.lower()),None)
                if target:
                    data=z.read(target)
                    fam,cmap=_font_family(data)
                    # Some GOST font files have legacy mojibake name records,
                    # but all candidate files are explicitly selected by filename.
                    if all(ord(c) in cmap for c in VALIDATION_CHARS):
                        _register(name,data)
                        return (name,target_name,'GOST_'+face+'_substitute',True)
        except Exception:pass
    for path in ['/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                 'C:/Windows/Fonts/arial.ttf']:
        p=Path(path)
        if p.exists():
            try:
                _register('ConspectorCyrFallback',p)
                return ('ConspectorCyrFallback',p.name,'generic_substitute',True)
            except Exception:pass
    return ('Helvetica','txt.shx','generic_substitute',False)
