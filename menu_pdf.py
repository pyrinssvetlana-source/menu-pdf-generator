#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
menu_pdf.py — генератор PDF-карточек меню и общий макет из них.

Установка:  pip install "pymupdf>=1.24" pillow

Запуск:
    python menu_pdf.py --layout layout.json --data items.csv --out out --png
    python menu_pdf.py --layout layout.json --data items.csv --out out --sheet
    python menu_pdf.py --grid templates/card.pdf --out out
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import tempfile

try:
    import fitz  # PyMuPDF
except ImportError:
    sys.exit('Не установлен PyMuPDF. Выполните:  pip install "pymupdf>=1.24"')

try:
    from PIL import Image
except ImportError:
    sys.exit("Не установлен Pillow. Выполните:  pip install pillow")


WIN = os.environ.get("WINDIR", r"C:\Windows")
FALLBACK_FONTS = {
    "regular": [
        os.path.join(WIN, "Fonts", "arial.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ],
    "bold": [
        os.path.join(WIN, "Fonts", "arialbd.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ],
}

WORKDIR = tempfile.mkdtemp(prefix="menu_pdf_")
IMG_COUNTER = [0]
Image.MAX_IMAGE_PIXELS = None          # холст 144 Мп — это норма


# ---------------------------- мелкие утилиты ----------------------------

def parse_color(value, default=(0.0, 0.0, 0.0)):
    """'#RRGGBB' или [r,g,b] (0-255 либо 0-1) -> (r,g,b) в долях."""
    if value is None or value == "":
        return default
    if isinstance(value, (list, tuple)):
        vals = [float(v) for v in value][:3]
        if any(v > 1 for v in vals):
            vals = [v / 255.0 for v in vals]
        return tuple(vals)
    s = str(value).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError("Цвет ожидается в виде #RRGGBB, получено: %r" % value)
    return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def color255(value, default=(255, 255, 255)):
    """Цвет фона холста: '#RRGGBB' или [r,g,b] -> (r,g,b) 0-255."""
    if value is None or value == "":
        return default
    if isinstance(value, (list, tuple)):
        vals = [float(v) for v in value][:3]
        if all(v <= 1 for v in vals):
            vals = [v * 255 for v in vals]
        return tuple(int(round(v)) for v in vals)
    s = str(value).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError("Цвет ожидается в виде #RRGGBB, получено: %r" % value)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def parse_rect(value):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("rect задаётся как [x0, y0, x1, y1] в пунктах PDF")
    return fitz.Rect(*[float(v) for v in value])


def grown(rect, grow):
    if not grow:
        return rect
    if isinstance(grow, (int, float)):
        grow = [grow, grow, grow, grow]
    g = list(grow) + [0, 0, 0, 0]
    return fitz.Rect(rect.x0 - g[0], rect.y0 - g[1],
                     rect.x1 + g[2], rect.y1 + g[3])


def safe_name(text, fallback="card"):
    s = re.sub(r"[^\w\-. ]+", "", str(text or ""), flags=re.UNICODE).strip()
    s = re.sub(r"\s+", "_", s)
    return s[:60] or str(fallback)


class FontSet:
    """Подбор шрифта с кириллицей и кеширование по файлу."""

    def __init__(self, cfg):
        cfg = cfg or {}
        self.files = {}
        for key in ("regular", "bold"):
            self.files[key] = self._resolve(cfg.get(key), key)
        if not self.files["bold"] and self.files["regular"]:
            self.files["bold"] = self.files["regular"]
        if not self.files["regular"] and self.files["bold"]:
            self.files["regular"] = self.files["bold"]
        if not self.files["regular"]:
            print("    ! TTF с кириллицей не найден — кириллица может не отобразиться")
        self._fonts = {}

    @staticmethod
    def _resolve(path, key):
        if path:
            if not os.path.isabs(path):
                path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
            if os.path.exists(path):
                return path
            print("    ! шрифт не найден: %s — беру системный" % path)
        for cand in FALLBACK_FONTS.get(key, []):
            if os.path.exists(cand):
                return cand
        return None

    def font(self, key):
        key = key if self.files.get(key) else "regular"
        if key not in self._fonts:
            path = self.files.get(key)
            self._fonts[key] = fitz.Font(fontfile=path) if path else fitz.Font("helv")
        return self._fonts[key]

    def apply(self, page, key):
        path = self.files.get(key)
        if not path:
            return "helv"
        name = "F_" + key
        page.insert_font(fontname=name, fontfile=path)
        return name


# ---------------------------- текст ----------------------------

def wrap_text(font, text, size, width):
    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            trial = line + " " + word
            if font.text_length(trial, size) <= width:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def ellipsize(font, line, size, width):
    if font.text_length(line, size) <= width:
        return line
    text = line.rstrip()
    while text and font.text_length(text + "…", size) > width:
        text = text[:-1].rstrip()
    return (text + "…") if text else ""


def draw_text(page, rect, value, opt, fonts):
    text = "" if value is None else str(value).strip()
    if not text:
        return
    if opt.get("uppercase"):
        text = text.upper()

    key = "bold" if (opt.get("font") == "bold" or opt.get("bold")) else "regular"
    font = fonts.font(key)
    fname = fonts.apply(page, key)

    size = float(opt.get("size", 12))
    min_size = min(size, float(opt.get("min_size", 5)))
    lh = float(opt.get("lineheight", 1.18))
    pad = float(opt.get("padding", 0))
    align = str(opt.get("align", "left")).lower()
    valign = str(opt.get("valign", "top")).lower()
    color = parse_color(opt.get("color"))
    max_lines = opt.get("max_lines")

    box = fitz.Rect(rect.x0 + pad, rect.y0 + pad, rect.x1 - pad, rect.y1 - pad)
    if box.width <= 1 or box.height <= 1:
        return

    # автоподгонка по высоте
    while True:
        lines = wrap_text(font, text, size, box.width)
        if len(lines) * size * lh <= box.height or size <= min_size:
            break
        size = max(min_size, size - 0.5)

    truncated = False
    if max_lines and len(lines) > int(max_lines):
        lines = lines[: int(max_lines)]
        truncated = True
    fits = max(1, int(box.height // max(size * lh, 1)))
    if len(lines) > fits:
        lines = lines[:fits]
        truncated = True
    if truncated and lines:
        lines[-1] = ellipsize(font, lines[-1] + "…", size, box.width)

    total = len(lines) * size * lh
    if valign == "middle":
        y = box.y0 + (box.height - total) / 2
    elif valign == "bottom":
        y = box.y1 - total
    else:
        y = box.y0

    asc = font.ascender
    for line in lines:
        baseline = y + (lh * size - size) / 2 + asc * size
        if align == "center":
            x = box.x0 + (box.width - font.text_length(line, size)) / 2
        elif align == "right":
            x = box.x1 - font.text_length(line, size)
        else:
            x = box.x0
        if line:
            page.insert_text((x, baseline), line, fontname=fname,
                             fontsize=size, color=color)
        y += size * lh


# ---------------------------- картинки ----------------------------

def draw_image(page, rect, path, opt, base):
    if not path:
        return
    path = str(path)
    if not os.path.isabs(path):
        path = os.path.join(base, path)
    if not os.path.exists(path):
        print("    ! нет файла изображения: %s" % path)
        return

    mode = str(opt.get("mode", "cover")).lower()
    IMG_COUNTER[0] += 1
    target = os.path.join(WORKDIR, "img_%04d.jpg" % IMG_COUNTER[0])

    with Image.open(path) as im:
        im = im.convert("RGB")
        iw, ih = im.size
        if mode == "cover" and rect.width > 0 and rect.height > 0:
            want = rect.width / rect.height
            if iw / ih > want:                      # шире рамки — режем бока
                nw = max(1, int(round(ih * want)))
                left = (iw - nw) // 2
                im = im.crop((left, 0, left + nw, ih))
            else:                                   # выше рамки — режем верх/низ
                nh = max(1, int(round(iw / want)))
                top = (ih - nh) // 2
                im = im.crop((0, top, iw, top + nh))
        need_w = int(rect.width / 72.0 * 200)       # ~200 dpi
        if im.width < need_w:
            k = need_w / float(im.width)
            im = im.resize((need_w, max(1, int(round(im.height * k)))), Image.LANCZOS)
        im.save(target, "JPEG", quality=92)

    page.insert_image(rect, filename=target, overlay=True)


def draw_field(page, rect, value, opt, fonts, base):
    ftype = str(opt.get("type", "text")).lower()
    if ftype == "image":
        draw_image(page, rect, value, opt, base)
        return
    if opt.get("fill"):
        color = parse_color(opt.get("fill"))
        radius_pt = float(opt.get("radius", 0) or 0)
        # PyMuPDF ожидает radius как долю от минимальной стороны (0..0.5)
        if radius_pt > 0 and min(rect.width, rect.height) > 0:
            radius = min(radius_pt / min(rect.width, rect.height), 0.5)
        else:
            radius = 0
        try:
            page.draw_rect(rect, color=None, fill=color, width=0, radius=radius)
        except (TypeError, ValueError):
            page.draw_rect(rect, color=None, fill=color, width=0)
    draw_text(page, rect, value, opt, fonts)


def erase(page, rect):
    """Стирает текст-заглушку, не закрашивая фон."""
    page.add_redact_annot(rect, fill=False)
    try:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                              graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    except (TypeError, AttributeError):
        page.apply_redactions()


# ---------------------------- сборка карточки ----------------------------

def build_one(spec, row, out_pdf, base, png=False, dpi=150):
    tpl = spec.get("file") or ""
    if tpl and not os.path.isabs(tpl):
        tpl = os.path.join(base, tpl)
    if not tpl or not os.path.exists(tpl):
        raise FileNotFoundError("не найден шаблон: %s" % tpl)

    doc = fitz.open(tpl)
    index = int(spec.get("page", 0) or 0)
    if index >= doc.page_count:
        raise ValueError("в шаблоне %d стр., запрошена %d" % (doc.page_count, index + 1))
    page = doc[index]
    fonts = FontSet(spec.get("fonts"))

    placed = []
    for name, opt in (spec.get("fields") or {}).items():
        rect = parse_rect(opt.get("rect"))
        if rect is None and opt.get("token"):
            hits = page.search_for(opt["token"])
            if not hits:
                print("    ! токен %s не найден в шаблоне" % opt["token"])
                continue
            rect = hits[0]
        if rect is None:
            print("    ! у поля %r нет rect или token" % name)
            continue
        rect = grown(rect, opt.get("grow"))
        value = row.get(name, opt.get("text", ""))
        placed.append((name, rect, opt, value))

    # 1) стираем заглушки, 2) фото, 3) текст и плашки
    for _, rect, opt, _ in placed:
        if opt.get("token"):
            erase(page, rect)
    for _, rect, opt, value in placed:
        if str(opt.get("type", "text")).lower() == "image":
            draw_field(page, rect, value, opt, fonts, base)
    for _, rect, opt, value in placed:
        if str(opt.get("type", "text")).lower() != "image":
            draw_field(page, rect, value, opt, fonts, base)

    folder = os.path.dirname(out_pdf)
    if folder:
        os.makedirs(folder, exist_ok=True)
    doc.save(out_pdf, garbage=3, deflate=True)
    if png:
        page.get_pixmap(dpi=dpi, alpha=False).save(os.path.splitext(out_pdf)[0] + ".png")
    doc.close()


# ---------------------------- данные ----------------------------

def load_rows(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = data.get("items", [])
        return [dict(r) for r in data]
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        return [dict(r) for r in csv.DictReader(f, dialect=dialect)]


# ---------------------------- сетка координат ----------------------------

def make_grid(path, out_dir, dpi=150, step=50):
    doc = fitz.open(path)
    page = doc[0]
    r = page.rect
    shape = page.new_shape()
    for x in range(0, int(r.width) + 1, step):
        shape.draw_line(fitz.Point(x, 0), fitz.Point(x, r.height))
    for y in range(0, int(r.height) + 1, step):
        shape.draw_line(fitz.Point(0, y), fitz.Point(r.width, y))
    shape.finish(color=(1, 0.2, 0.2), width=0.25)
    shape.commit()
    for x in range(0, int(r.width) + 1, step):
        page.insert_text((x + 1.5, 7), str(x), fontsize=5.5, color=(1, 0.2, 0.2))
    for y in range(step, int(r.height) + 1, step):
        page.insert_text((1.5, y - 1.5), str(y), fontsize=5.5, color=(1, 0.2, 0.2))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir,
                       os.path.splitext(os.path.basename(path))[0] + "_grid.png")
    page.get_pixmap(dpi=dpi).save(out)
    print("Размер страницы: %.1f x %.1f pt" % (r.width, r.height))
    print("Сетка сохранена: %s" % out)
    doc.close()


# ---------------------------- общий макет ----------------------------

SHEET_DEFAULTS = {
    "width_px": 16001,
    "height_px": 9000,
    "dpi": 300,
    "margin": 0,
    "gap_x": 0,
    "gap_y": 0,
    "columns": 0,          # 0 — подобрать автоматически
    "rows": 0,
    "background": "#ffffff",
    "fit": "contain",      # contain — целиком в ячейке, cover — заполнить с обрезкой
    "format": "png,pdf",
    "quality": 92,
    "name": "sheet",
}


def cover_crop(img, width, height):
    want = width / height
    iw, ih = img.size
    if iw / ih > want:
        nw = max(1, int(round(ih * want)))
        left = (iw - nw) // 2
        return img.crop((left, 0, left + nw, ih))
    nh = max(1, int(round(iw / want)))
    top = (ih - nh) // 2
    return img.crop((0, top, iw, top + nh))


def pixmap_image(pix):
    if pix.stride == pix.width * 3:
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples,
                           "raw", "RGB", pix.stride)


def card_sizes_pt(paths):
    sizes = []
    for path in paths:
        doc = fitz.open(path)
        rect = doc[0].rect
        sizes.append((rect.width, rect.height))
        doc.close()
    return sizes


def sheet_grid(cfg, sizes_px):
    W, H = int(cfg["width_px"]), int(cfg["height_px"])
    margin = float(cfg["margin"])
    gap_x = float(cfg["gap_x"])
    gap_y = float(cfg["gap_y"])
    usable_w = W - 2 * margin
    usable_h = H - 2 * margin
    cols = int(cfg["columns"])
    rows = int(cfg["rows"])
    cw = max(s[0] for s in sizes_px)
    ch = max(s[1] for s in sizes_px)
    if cols <= 0:
        cols = max(1, int((usable_w + gap_x) // max(cw + gap_x, 1)))
    if rows <= 0:
        rows = max(1, int((usable_h + gap_y) // max(ch + gap_y, 1)))
    cell_w = (usable_w - gap_x * (cols - 1)) / cols
    cell_h = (usable_h - gap_y * (rows - 1)) / rows
    return cols, rows, cell_w, cell_h


def build_sheets(pdf_paths, cfg, out_dir):
    """Раскладывает готовые карточки на общий холст и сохраняет PNG/PDF."""
    W, H = int(cfg["width_px"]), int(cfg["height_px"])
    dpi = float(cfg["dpi"])
    margin = float(cfg["margin"])
    gap_x = float(cfg["gap_x"])
    gap_y = float(cfg["gap_y"])
    fit = str(cfg["fit"]).lower()
    bg = color255(cfg.get("background"))
    formats = [f.strip().lower() for f in str(cfg["format"]).split(",") if f.strip()]
    name = str(cfg.get("name") or "sheet")

    sizes_px = [(w / 72.0 * dpi, h / 72.0 * dpi) for w, h in card_sizes_pt(pdf_paths)]
    cols, rows, cell_w, cell_h = sheet_grid(cfg, sizes_px)
    per_sheet = cols * rows
    sheets = (len(pdf_paths) + per_sheet - 1) // per_sheet

    print("Общий макет: %d × %d px = %.0f × %.0f мм при %g dpi"
          % (W, H, W / dpi * 25.4, H / dpi * 25.4, dpi))
    print("    сетка %d × %d = %d карточек на лист, листов %d"
          % (cols, rows, per_sheet, sheets))

    os.makedirs(out_dir, exist_ok=True)
    made = []

    for sheet_index in range(sheets):
        chunk = pdf_paths[sheet_index * per_sheet:(sheet_index + 1) * per_sheet]
        canvas = Image.new("RGB", (W, H), bg)

        for i, path in enumerate(chunk):
            row, col = divmod(i, cols)
            x0 = margin + col * (cell_w + gap_x)
            y0 = margin + row * (cell_h + gap_y)
            cw_px, ch_px = sizes_px[sheet_index * per_sheet + i]

            scale = min(cell_w / cw_px, cell_h / ch_px)
            if fit == "cover":
                scale = max(cell_w / cw_px, cell_h / ch_px)
            zoom = dpi / 72.0 * scale

            doc = fitz.open(path)
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            doc.close()
            img = pixmap_image(pix)
            if fit == "cover":
                img = cover_crop(img, cell_w, cell_h)

            x = int(round(x0 + (cell_w - img.width) / 2))
            y = int(round(y0 + (cell_h - img.height) / 2))
            canvas.paste(img, (x, y))

        suffix = "" if sheets == 1 else "_%02d" % (sheet_index + 1)
        for fmt in formats:
            path = os.path.join(out_dir, "%s%s.%s" % (name, suffix, fmt))
            if fmt == "png":
                canvas.save(path, "PNG", dpi=(dpi, dpi))
            elif fmt in ("jpg", "jpeg"):
                canvas.save(path, "JPEG", quality=int(cfg["quality"]), dpi=(dpi, dpi))
            elif fmt == "pdf":
                canvas.save(path, "PDF", resolution=dpi)
            else:
                print("    ! неизвестный формат: %s" % fmt)
                continue
            made.append(path)
            print("    сохранено: %s" % path)
        canvas.close()

    return made


# ---------------------------- main ----------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Карточки из шаблона и общий макет")
    ap.add_argument("--layout", default="layout.json")
    ap.add_argument("--data", help="items.csv или items.json")
    ap.add_argument("--template", help="PDF-шаблон (перекрывает file из layout)")
    ap.add_argument("--out", default="out")
    ap.add_argument("--png", action="store_true", help="сохранять PNG-превью")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--combined", default="", help="общий PDF со всеми карточками")
    ap.add_argument("--name-field", default="name", help="колонка для имени файла")
    ap.add_argument("--grid", help="нарисовать сетку на шаблоне и выйти")
    ap.add_argument("--sheet", action="store_true",
                    help="собрать карточки на общий макет 16001 × 9000")
    ap.add_argument("--sheet-dpi", type=float, help="плотность общего макета")
    ap.add_argument("--sheet-columns", type=int)
    ap.add_argument("--sheet-rows", type=int)
    ap.add_argument("--sheet-gap", type=float, help="отступ между карточками, px")
    ap.add_argument("--sheet-format", help="png,pdf или jpg,pdf")
    args = ap.parse_args(argv)

    if args.grid:
        make_grid(args.grid, args.out, args.dpi)
        return 0

    if not args.data:
        ap.error("укажите --data items.csv или items.json")
    if not os.path.exists(args.layout):
        ap.error("нет файла %s" % args.layout)

    with open(args.layout, encoding="utf-8-sig") as f:
        layout = json.load(f)

    templates = layout.get("templates")
    if not templates:                       # плоский layout = один макет
        templates = {"default": {
            "file": layout.get("file"),
            "page": layout.get("page", 0),
            "fonts": layout.get("fonts"),
            "fields": layout.get("fields", {}),
        }}
    if args.template:
        first = layout.get("default_template") or next(iter(templates))
        templates[first]["file"] = args.template

    default_key = layout.get("default_template") or next(iter(templates))
    if default_key not in templates:
        ap.error("default_template %r отсутствует в templates" % default_key)

    base = os.path.dirname(os.path.abspath(args.layout))
    rows = load_rows(args.data)
    produced, errors = [], 0

    for i, row in enumerate(rows, 1):
        key = str(row.get("template") or "").strip() or default_key
        spec = templates.get(key)
        if spec is None:
            print("    ! макет %r не найден, беру %r" % (key, default_key))
            spec = templates[default_key]
        label = safe_name(row.get(args.name_field, ""), "%03d" % i)
        out_pdf = os.path.join(args.out, "%03d_%s.pdf" % (i, label))
        try:
            build_one(spec, row, out_pdf, base, args.png, args.dpi)
            produced.append(out_pdf)
            print("[%d/%d] %s" % (i, len(rows), os.path.basename(out_pdf)))
        except Exception as exc:            # одна плохая строка не рушит всё
            errors += 1
            print("[%d/%d] ОШИБКА: %s" % (i, len(rows), exc))

    if args.combined and produced:
        combined = fitz.open()
        for path in produced:
            part = fitz.open(path)
            combined.insert_pdf(part)
            part.close()
        folder = os.path.dirname(os.path.abspath(args.combined))
        os.makedirs(folder, exist_ok=True)
        combined.save(args.combined, garbage=3, deflate=True)
        combined.close()
        print("Общий PDF: %s (%d стр.)" % (args.combined, len(produced)))

    if args.sheet:
        if not produced:
            print("Общий макет не собран: нет готовых карточек")
        else:
            sheet_cfg = dict(SHEET_DEFAULTS)
            sheet_block = layout.get("sheet") or {}
            sheet_cfg.update({k: v for k, v in sheet_block.items()
                              if k in SHEET_DEFAULTS})
            if args.sheet_dpi is not None:
                sheet_cfg["dpi"] = args.sheet_dpi
            if args.sheet_columns is not None:
                sheet_cfg["columns"] = args.sheet_columns
            if args.sheet_rows is not None:
                sheet_cfg["rows"] = args.sheet_rows
            if args.sheet_gap is not None:
                sheet_cfg["gap_x"] = args.sheet_gap
                sheet_cfg["gap_y"] = args.sheet_gap
            if args.sheet_format:
                sheet_cfg["format"] = args.sheet_format
            if not sheet_block:
                print("    (блока sheet в layout.json нет — беру 16001 × 9000 при 300 dpi)")
            made = build_sheets(produced, sheet_cfg, args.out)
            print("Общий макет: %s" % ", ".join(os.path.basename(p) for p in made))

    print("Готово: %d из %d, ошибок: %d" % (len(produced), len(rows), errors))
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        shutil.rmtree(WORKDIR, ignore_errors=True)
