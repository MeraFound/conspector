"""Отрисовка конспекта «рукописью» в тетрадь.

Работает по схеме Notebook: фон + раскладка (координаты строк). Фон может быть штатным
(notebook_*.jpg) или пользовательским (после notebook_cv.prepare_custom_notebook).
Блоки данных: {"type": "text"|"table"|"image"|"graph", ...}.
"""
from __future__ import annotations

import hashlib
import random
import math
import re
from bisect import bisect_left
import numpy as np
import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import config
import pencil
import photo_ink
from grid_anchor import trace_grid

try:                                   # перенос слов; необязательная зависимость
    import pyphen
    _HYPH = pyphen.Pyphen(lang="ru")
except Exception:                      # pragma: no cover
    _HYPH = None

COLOR_BLUE_INK = (30, 50, 160, 255)
COLOR_PENCIL = pencil.PENCIL_RGB + (230,)
BASE_DIR = Path(__file__).resolve().parent

LEGACY_START_Y = 73
LEGACY_STEP = 40
LEGACY_FONT = 45
LEGACY_MARGINS = {False: {"left": 123, "right": 28}, True: {"left": 61, "right": 123}}   # is_right_page
BUILTIN_SCALE = 2          # штатные фоны 765x1024 рисуем в 2x — PDF получается чётче


class TooManyPages(Exception):
    pass


def _font_metric_height(font: ImageFont.FreeTypeFont, sample: str) -> float:
    boxes = [font.getbbox(ch) for ch in sample if ch.strip()]
    hs = [max(0, b[3] - b[1]) for b in boxes if b is not None]
    return float(max(hs) if hs else 0.0)


def _calibrate_size_for_cell(font_path: str, initial: float, cell_px: float, *, lower_fill: float = 0.95, upper_fill: float = 1.10) -> float:
    """Choose a font size so lowercase ~fills one cell and capitals exceed it a bit."""
    try:
        probe = ImageFont.truetype(font_path, max(8, int(round(initial))))
        lower_h = _font_metric_height(probe, 'аешпмнорсхуке')
        upper_h = _font_metric_height(probe, 'БДЖЛФЙТА')
        if lower_h <= 0 or upper_h <= 0:
            return float(initial)
        lower_target = max(8.0, cell_px * lower_fill)
        upper_target = max(lower_target + 1.0, cell_px * upper_fill)
        # Satisfy lowercase target first, then ensure capitals are not too small.
        scale = max(lower_target / lower_h, upper_target / upper_h)
        size = float(initial) * scale
        return float(np.clip(size, initial * 0.9, initial * 1.7))
    except Exception:
        return float(initial)


@dataclass
class Notebook:
    """Фон + раскладка. rows — y-координаты базовых линий строк (px фона)."""
    backgrounds: list                    # PIL RGBA; страницы чередуют их по кругу (левая/правая)
    rows: list
    step: float
    font_size: float
    margins: list                        # на каждый фон: {"left":..,"right":..}
    bottom: int = 0
    name: str = ""
    meta: dict = field(default_factory=dict)


_bg_cache: dict = {}


def _load_bg(name: str, scale: int) -> Image.Image:
    key = (name, scale)
    if key not in _bg_cache:
        p = BASE_DIR / name
        im = Image.open(p).convert("RGBA") if p.exists() else Image.new("RGBA", (765, 1024), (255, 255, 255, 255))
        if scale != 1:
            im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
        _bg_cache[key] = im
    return _bg_cache[key]


def builtin_notebook(kind: str = "bg_grid") -> Notebook:
    s = BUILTIN_SCALE
    prefix = "notebook_lines" if kind == "bg_lines" else "notebook_grid"
    left, right = _load_bg(f"{prefix}_left.jpg", s), _load_bg(f"{prefix}_right.jpg", s)
    h = left.height
    n = max(1, int((h / s - LEGACY_START_Y - 40) // LEGACY_STEP))
    rows = [(LEGACY_START_Y + i * LEGACY_STEP) * s for i in range(n)]
    sc = lambda m: {k: v * s for k, v in m.items()}
    return Notebook([left, right], rows, LEGACY_STEP * s, LEGACY_FONT * s,
                    [sc(LEGACY_MARGINS[False]), sc(LEGACY_MARGINS[True])], name=kind)


def custom_notebook(image: Image.Image, layout: dict) -> Notebook:
    """Тетрадь пользователя. layout — результат notebook_cv (rows, line_step, margins, font_scale)."""
    W, H = image.size
    step = float(layout["line_step"])
    rows = layout.get("rows")
    bottom = int(layout.get("bottom_margin", 0.04 * H))
    if not rows:
        start = int(layout.get("start_y", 150))
        rows = [start + i * step for i in range(int((H - start - bottom) // step))]
    rows = [int(r) for r in rows if r < H - bottom]
    trace=photo_ink.red_margin_trace(image) if layout.get('margin_side')!='right' else None
    if layout.get('native_photo') and layout.get('grid_anchored'):
        tracked=trace_grid(image,float(layout.get('pitch',0)))
        if tracked is None:
            raise ValueError('Не удалось подтвердить линии сетки при подготовке печати.')
        surface=tracked.surface
    else:
        surface=photo_ink.estimate_surface(image,layout.get('pitch'))
    meta={"kind": layout.get("kind"),
          "surface": surface,
          "red_margin_trace": trace,
          "cell_px": float(layout.get("cell") or layout.get("pitch") or 0),
          "lower_fill": 0.95,
          "upper_fill": 1.10}
    return Notebook([image.convert("RGBA")], rows, step, 45.0 * float(layout.get("font_scale", step / 40.0)),
                    [{"left": int(layout["left_margin"]), "right": int(layout["right_margin"])}],
                    bottom=bottom, name="custom", meta=meta)


def page_dpi(width_px: int) -> float:
    return width_px / 8.27            # ширина листа А4 в дюймах


def save_pdf(pages: list, path) -> None:
    """True A4 PDF page without stretching grid squares or handwriting.

    Page images are letterboxed on white A4 canvas rather than distorted.
    """
    if not pages:
        raise ValueError('No pages')
    width = pages[0].width
    height = int(round(width * 297 / 210))
    result=[]
    for source in pages:
        rgb=source.convert('RGB')
        if rgb.width!=width:
            rgb=rgb.resize((width,round(rgb.height*width/rgb.width)),Image.Resampling.LANCZOS)
        if rgb.height > height:
            # No cropping: contain all user content and preserve image aspect.
            ratio=height/rgb.height
            rgb=rgb.resize((round(rgb.width*ratio),height),Image.Resampling.LANCZOS)
        canvas=Image.new('RGB',(width,height),'white')
        canvas.paste(rgb,((width-rgb.width)//2,(height-rgb.height)//2))
        result.append(canvas)
    result[0].save(str(path),save_all=True,append_images=result[1:],format='PDF',resolution=page_dpi(width))


class _Writer:
    def __init__(self, nb: Notebook, font_path: str, seed: int, max_pages: int, page_sink=None):
        self.nb = nb
        self.font_path = font_path
        self.rng = random.Random(seed)
        self.max_pages = max_pages
        self.fonts: dict = {}
        self._size = float(nb.font_size)
        cell_px = float(nb.meta.get('cell_px', 0) or 0)
        if cell_px > 0:
            self._size = _calibrate_size_for_cell(font_path, self._size, cell_px,
                                                  lower_fill=nb.meta.get('lower_fill', 0.95),
                                                  upper_fill=nb.meta.get('upper_fill', 1.10))
        self.pages: list = []
        self.page_sink = page_sink
        self.page_count = 0
        self.page_no = 0
        self.row = 0
        self.dirty = False
        self._new_page(first=True)

    # ---- шрифт
    def font(self, size: float) -> ImageFont.FreeTypeFont:
        key = round(size, 1)
        if key not in self.fonts:
            try:
                self.fonts[key] = ImageFont.truetype(self.font_path, max(8, int(round(size))))
            except Exception:
                self.fonts[key] = ImageFont.load_default()
        return self.fonts[key]

    @property
    def size(self) -> float:
        return self._size

    @property
    def spacing(self) -> float:
        return -0.03 * self.size

    def margins(self) -> dict:
        m=self.nb.margins[self.page_no % len(self.nb.margins)].copy()
        trace=self.nb.meta.get('red_margin_trace')
        if trace is not None and self.row<len(self.nb.rows):
            ys,xs,_=trace
            line_y=self.baseline()
            proposed=int(np.interp(line_y,ys,xs)+max(15,self.nb.step*0.25))
            m['left']=max(m['left'],proposed)
        return m

    def text_width(self) -> int:
        m = self.margins()
        return int((self.img.width - m["left"] - m["right"]) * 0.965)

    # ---- страницы
    def _new_page(self, first=False):
        if not first:
            self.page_no += 1
        bg = self.nb.backgrounds[self.page_no % len(self.nb.backgrounds)]
        self.background = bg.copy()
        self.img = Image.new("RGBA",bg.size,(0,0,0,0))  # ink-only overlay
        self.draw = ImageDraw.Draw(self.img)
        self.row = 0
        self.dirty = False

    def _append_current(self):
        if self.page_count >= self.max_pages:
            raise TooManyPages(f"Слишком большой документ: лимит {self.max_pages} стр. за один раз.")
        if self.nb.name == "custom":
            rgb=photo_ink.composite_photo(self.background,self.img,self.nb.meta.get("surface"),
                                         seed=self.page_no+11,opacity=0.89)
        else:
            rgb=Image.alpha_composite(self.background,self.img).convert("RGB")
        if self.page_sink:
            self.page_sink(rgb)
        else:
            self.pages.append(rgb)
        self.page_count+=1

    def commit(self):
        self._append_current()
        self._new_page()

    def finish(self):
        if self.dirty or self.page_count==0:
            self._append_current()
        return self.page_count if self.page_sink else self.pages

    def rows_left(self) -> int:
        return len(self.nb.rows) - self.row

    def baseline(self) -> int:
        return int(self.nb.rows[self.row])

    def advance(self, n: int = 1):
        """Сдвиг на n строк; перелистывание, если страница кончилась."""
        self.row += n
        if self.row >= len(self.nb.rows):
            self.commit()

    # ---- текст
    def advance_of(self, word: str, f) -> float:
        return sum(f.getlength(c) + self.spacing for c in word)

    def put_line(self, text: str, x0: float, y: int):
        """Одна строка с естественной «дрожью» руки."""
        if self.page_count >= self.max_pages:
            raise TooManyPages(f"Лимит {self.max_pages} страниц на один запрос")
        size = self.size
        tilt = self.rng.uniform(-0.012, 0.012) * self.nb.step / max(1, self.text_width()) * 6
        x = x0
        for ch in text:
            f = self.font(size * self.rng.uniform(0.975, 1.025))
            dy = self.rng.gauss(0, 0.006 * self.nb.step) + tilt * (x - x0) * 0.6
            if ch != " ":
                self.draw.text((x, y + dy), ch, font=f, fill=COLOR_BLUE_INK, anchor="ls")
            x += f.getlength(ch) + self.spacing + (self.rng.gauss(0, 0.004 * size) if ch != " " else 0.0)
        self.dirty = True

    def _try_hyphenate(self, word: str, space: float, font):
        """Break a Russian word *at the right margin*, not only oversized words.

        Avoid fractions, identifiers and short broken fragments. Never drop text.
        """
        if not _HYPH or not re.fullmatch(r"[А-Яа-яЁё]{7,}", word):
            return None
        cuts = _HYPH.positions(word)
        for k in reversed(cuts):
            head, tail = word[:k]+'-', word[k:]
            if k >= 3 and len(tail) >= 3 and self.advance_of(head,font) <= space:
                return head,tail
        return None

    def _split_long(self, word: str, f, maxw: float) -> list[str]:
        """Use proper hyphen positions, with a safe character fallback for URLs."""
        if self.advance_of(word,f)<=maxw:
            return [word]
        pieces=[]
        while word and self.advance_of(word,f)>maxw:
            found=self._try_hyphenate(word,maxw,f)
            if found:
                head,word=found
            else:
                # Only overlong tokens are split by characters.
                k=1
                while k<len(word) and self.advance_of(word[:k+1]+'-',f)<=maxw:
                    k+=1
                head,word=word[:k]+'-',word[k:]
            pieces.append(head)
        if word:pieces.append(word)
        return pieces

    def write_paragraph(self, paragraph: str, indent: float=0.0):
        if not paragraph.strip():
            # One visual gap at most. Avoid losing an entire physical row
            # when the source has stacked blank paragraphs.
            if self.row>0 and self.rows_left()>3:
                self.advance(1)
            return
        f=self.font(self.size)
        words=paragraph.replace('\t',' ').split()
        line=[]
        first=True

        def limit():
            return self.text_width()-(indent if first else 0)
        def flush():
            nonlocal first,line
            if line:
                x=self.margins()['left']+(indent if first else 0)
                self.put_line(' '.join(line),x,self.baseline())
                self.advance()
                line=[]
            first=False

        for word in words:
            while word:
                maxw=limit()
                candidate=' '.join(line+[word])
                if self.advance_of(candidate,f)<=maxw:
                    line.append(word)
                    word=''
                    break
                if line:
                    used=self.advance_of(' '.join(line)+' ',f)
                    available=maxw-used
                    piece=self._try_hyphenate(word,available,f)
                    if piece:
                        line.append(piece[0])
                        flush()
                        word=piece[1]
                        continue
                    flush()
                    continue
                # Word itself is longer than the full writable width.
                seg=self._split_long(word,f,maxw)
                if len(seg)>1:
                    line.append(seg[0]);flush();word=word[len(seg[0])-1:]
                else:
                    line.append(word);word=''
        flush()

    def write_text(self, block: str):
        # Condense multiple consecutive empty paragraphs into a single gap.
        paragraphs=block.split('\n')
        last_blank=False
        for par in paragraphs:
            if not par.strip():
                if not last_blank:self.write_paragraph('')
                last_blank=True
            else:
                self.write_paragraph(par)
                last_blank=False

    def pencil_rule(self, start, end, color=(75,80,85,205), width=2):
        """Hand-drawn table rule, with endpoints anchored and tiny waviness."""
        import math
        x0,y0=start; x1,y1=end
        length=math.hypot(x1-x0,y1-y0)
        n=max(2, int(length/19.0))
        pts=[]
        for i in range(n+1):
            t=i/n
            wobble=self.rng.uniform(-1.0,1.0)*(math.sin(math.pi*t)**2)
            nx=-(y1-y0)/max(1.0,length);ny=(x1-x0)/max(1.0,length)
            pts.append((x0+(x1-x0)*t+nx*wobble,y0+(y1-y0)*t+ny*wobble))
        self.draw.line(pts,fill=color,width=width,joint="curve")

    # ---- Таблицы: ни одна ячейка не теряется при переносе между страницами.
    def write_table(self, rows:list):
        rows=[r for r in rows if isinstance(r,list) and r]
        if not rows:return
        if len(rows)>200:raise ValueError('Таблица слишком длинная (>200 строк).')
        ncols=max(len(row) for row in rows)
        if ncols>12:raise ValueError('Таблица слишком широкая (>12 столбцов).')
        step=self.nb.step
        font=self.font(min(self.size*.74,step*.66))
        weights=[max(4,min(24,max(len(str(r[c])) if c<len(r) else 0 for r in rows)+1)) for c in range(ncols)]
        widths=[self.text_width()*x/sum(weights) for x in weights]
        def wrap_cell(text,width):
            if len(str(text))>config.MAX_TEXT_CHARS:raise ValueError('Ячейка слишком большая')
            usable=max(5,width-self.size*.32)
            segments=[];line=''
            for word in str(text).replace('\n',' ').split():
                candidate=(line+' '+word).strip()
                if font.getlength(candidate)<=usable:
                    line=candidate;continue
                if line:segments.append(line);line=''
                while font.getlength(word)>usable and len(word)>1:
                    k=1
                    while k<len(word) and font.getlength(word[:k+1])<=usable:k+=1
                    segments.append(word[:k]);word=word[k:]
                line=word
            if line or not segments:segments.append(line)
            return segments
        wrapped=[[wrap_cell(r[c] if c<len(r) else '',widths[c]) for c in range(ncols)] for r in rows]
        if len(wrapped)>1:
            required=sum(max(len(c) for c in wr) for wr in wrapped[:2])
            if required<=len(self.nb.rows) and self.rows_left()<required:
                self.commit()
        for wr in wrapped:
            height=max(len(c) for c in wr)
            off=0
            while off<height:
                if self.rows_left()<2:self.commit()
                count=min(height-off,self.rows_left())
                m=self.margins();left=m['left']
                ytop=self.baseline()-step*.44
                last=self.nb.rows[self.row+count-1]
                ybottom=last+step*.48
                positions=[left]
                for w in widths:positions.append(positions[-1]+w)
                for x in positions:
                    self.pencil_rule((x,ytop),(x,ybottom),color=(76,80,84,195),width=max(2,int(self.size/27)))
                for y in (ytop,ybottom):
                    self.pencil_rule((left,y),(positions[-1],y),color=(76,80,84,195),width=max(2,int(self.size/27)))
                for c,lines in enumerate(wr):
                    x=positions[c]+.10*self.size
                    for j,text in enumerate(lines[off:off+count]):
                        baseline=self.nb.rows[self.row+j]
                        self.draw.text((x,baseline),text,font=font,fill=COLOR_BLUE_INK,anchor='ls')
                self.dirty=True
                off+=count
                self.advance(count)

    def write_image(self, im:Image.Image, width_frac:float=.75):
        if im.width<1 or im.height<1:return
        rows=self.nb.rows
        if len(rows)<4:raise TooManyPages('Слишком мало строк для рисунка.')
        try:wanted=float(width_frac)
        except (TypeError,ValueError):wanted=.75
        wanted=min(.90,max(.25,wanted))
        # Figures do not need to fill the whole writing width. A smaller plot
        # saves space while retaining labels and the correct aspect ratio.
        target_w=int(self.text_width()*wanted)
        target_h=int(target_w*im.height/im.width)
        # Hard cap: avoid an image consuming most of the photographed paper.
        cap_h=int((rows[-1]-rows[0])*.44)
        if target_h>cap_h:
            target_h=cap_h;target_w=int(im.width*cap_h/im.height)
        def available_height():
            return rows[-1]-self.baseline()+self.nb.step*.42
        # Use available space if at least ~80% of the intended height fits.
        if available_height()<target_h+self.nb.step*.25:
            if available_height()>=target_h*.80 and self.rows_left()>=3:
                scale=max(.72,(available_height()-self.nb.step*.40)/target_h)
                target_h=int(target_h*scale);target_w=int(target_w*scale)
            else:self.commit()
        y=int(self.baseline()-self.nb.step*.34)
        target_h=min(target_h,int(rows[-1]-y+self.nb.step*.28))
        if target_h<=15:
            self.commit();y=int(self.baseline()-self.nb.step*.34)
        image=im.convert('RGBA').resize((target_w,target_h),Image.Resampling.LANCZOS)
        x=int(self.margins()['left'])
        self.img.alpha_composite(image,(x,y))
        self.dirty=True
        next_y=y+target_h+self.nb.step*.22
        new_row=bisect_left(rows,next_y)
        if new_row<=self.row:new_row=self.row+1
        # After a graphic, begin immediately at the next safe physical baseline.
        self.advance(new_row-self.row)


def _seed(extracted_data) -> int:
    h = hashlib.sha1(repr([(i.get("type"), i.get("content") or i.get("rows")) for i in extracted_data])
                     .encode("utf-8", "ignore")).hexdigest()
    return int(h[:8], 16)


def generate_handwritten_pages(extracted_data: list, font_path: str, notebook: Notebook | None = None,
                               notebook_type: str = "bg_grid", max_pages: int | None = None, page_sink=None):
    nb = notebook or builtin_notebook(notebook_type)
    wr = _Writer(nb, font_path, _seed(extracted_data), max_pages or config.MAX_PAGES_PER_JOB, page_sink=page_sink)
    for index, item in enumerate(extracted_data):
        t = item.get("type", "text")
        # Keep a short explanatory caption with its following graph/figure.
        if t == "text" and index+1<len(extracted_data) and extracted_data[index+1].get("type") in ("graph","image"):
            raw=str(item.get("content", ""))
            if len(raw)<110 and wr.row>0:
                est_lines=max(1,int(len(raw)/max(12,wr.text_width()/(wr.size*0.48)))+1+raw.count('\n'))
                if wr.rows_left()<min(len(nb.rows),est_lines+3):
                    wr.commit()
        if t == "text":
            wr.write_text(item.get("content", ""))
        elif t == "table":
            wr.write_table(item.get("rows", []))
        elif t in ("graph", "image"):
            im = item.get("image")
            if im is not None:
                wr.write_image(im, item.get("width_frac", 0.8))
    return wr.finish()


def render_handwritten_pdf(extracted_data: list, font_path: str, pdf_path: str, notebook: Notebook | None = None,
                           notebook_type: str = "bg_grid", max_pages: int | None = None,
                           jpeg_quality: int = 85) -> int:
    """Low-memory PDF renderer: at most one rendered page is held in RAM at a time.

    Keeps precise A4 media size, preserves image ratio without stretching grid,
    and does not retain a list of 60 large page images.
    """
    import fitz
    pdf=fitz.open()
    path=Path(pdf_path)
    path.parent.mkdir(parents=True,exist_ok=True)
    def sink(rgb: Image.Image):
        b=io.BytesIO()
        rgb.save(b,format="JPEG",quality=jpeg_quality,optimize=True)
        # A4 portrait = 595.28 by 841.89 pt.
        page=pdf.new_page(width=595.2756,height=841.8898)
        ratio=min(page.rect.width/rgb.width,page.rect.height/rgb.height)
        w=rgb.width*ratio;h=rgb.height*ratio
        x=(page.rect.width-w)/2;y=(page.rect.height-h)/2
        page.insert_image(fitz.Rect(x,y,x+w,y+h),stream=b.getvalue())
    try:
        n=generate_handwritten_pages(extracted_data,font_path,notebook=notebook,
            notebook_type=notebook_type,max_pages=max_pages,page_sink=sink)
        if n<1:
            raise ValueError("Нет страниц для PDF")
        pdf.save(str(path),garbage=4,deflate=True)
        return n
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        pdf.close()
