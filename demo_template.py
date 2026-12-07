#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
demo_template.py — демонстрационный шаблон карточки.

Нужен, чтобы проверить сборку, когда своего макета ещё нет: если шаблона
(templates/card.pdf) нет, menu_app.py рисует этот шаблон сам — белый лист
с тонкими рамками в тех местах, куда попадут плашка, название, описание,
цена и фото. Рамки берутся из layout.json, поэтому демо-карточка выглядит
как настоящая.

Свой шаблон всегда важнее: этот модуль вызывается только когда PDF нет.
"""
from __future__ import annotations

import os

PAGE_W = 420.0          # A5 в пунктах PDF
PAGE_H = 595.0

# Куда попадут поля, если в layout.json нет своих rect.
HINTS = {
    "badge": (250.0, 40.0, 335.0, 70.0),
    "name": (40.0, 90.0, 330.0, 150.0),
    "desc": (40.0, 155.0, 330.0, 235.0),
    "price": (40.0, 250.0, 200.0, 285.0),
    "photo": (40.0, 300.0, 335.0, 520.0),
}
HINT_ORDER = ("badge", "name", "desc", "price", "photo")

LINE = (0.86, 0.86, 0.86)      # тонкая серая линия
SOFT = (0.96, 0.96, 0.96)      # заливка под фото
LABEL = (0.62, 0.62, 0.62)     # подписи
TOKEN = (0.72, 0.72, 0.72)     # метки {{...}}


def default_fields(layout):
    """Поля макета по умолчанию из layout.json (может быть пусто)."""
    layout = layout or {}
    templates = layout.get("templates") or {}
    key = layout.get("default_template")
    spec = templates.get(key) if key in templates else None
    if spec is None and templates:
        spec = next(iter(templates.values()))
    if spec is None:
        spec = layout                       # «плоский» layout
    return spec.get("fields") or {}


def page_size(fields, default=(PAGE_W, PAGE_H)):
    """A5, но если поля в layout выходят за лист — растягиваем лист."""
    width, height = default
    for opt in (fields or {}).values():
        rect = opt.get("rect") if isinstance(opt, dict) else None
        if not rect or len(rect) != 4:
            continue
        try:
            width = max(width, float(rect[2]) + 24)
            height = max(height, float(rect[3]) + 24)
        except (TypeError, ValueError):
            continue
    return width, height


def _as_rect(value):
    try:
        return fitz_rect(value)
    except Exception:
        return None


def fitz_rect(value):
    import fitz
    return fitz.Rect(*[float(v) for v in value])


def make_demo_template(path, layout=None):
    """Рисует демо-шаблон и сохраняет его в path. Возвращает path."""
    import fitz

    fields = default_fields(layout)
    width, height = page_size(fields)

    doc = fitz.open()
    page = doc.new_page(width=width, height=height)

    # белый фон и рамка карточки
    page.draw_rect(fitz.Rect(0, 0, width, height), color=None, fill=(1, 1, 1))
    page.draw_rect(fitz.Rect(24, 24, width - 24, height - 24), color=LINE, width=0.8)

    for name in HINT_ORDER:
        opt = fields.get(name) or {}
        rect = _as_rect(opt.get("rect")) if opt.get("rect") else None
        if rect is None:
            rect = fitz.Rect(*HINTS[name])

        if str(opt.get("type", "text")).lower() == "image":
            page.draw_rect(rect, color=LINE, width=0.8, fill=SOFT)
            page.insert_text((rect.x0 + 6, rect.y0 + 14), "ФОТО",
                             fontsize=7, color=LABEL)
        else:
            page.draw_rect(rect, color=LINE, width=0.6)
            token = str(opt.get("token") or "")
            if token:                       # макет работает по меткам
                page.insert_text((rect.x0 + 4, rect.y0 + 12), token,
                                 fontsize=8, color=TOKEN)

    page.insert_text((24, height - 12),
                     "Демонстрационный шаблон — создан программой",
                     fontsize=6, color=LABEL)

    folder = os.path.dirname(os.path.abspath(str(path)))
    if folder:
        os.makedirs(folder, exist_ok=True)
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path
