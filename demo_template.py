#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
demo_template.py — демонстрационный шаблон карточки.

Нужен, чтобы проверить сборку, когда своего макета ещё нет: если шаблона
(templates/card.pdf) нет, menu_app.py рисует этот шаблон сам — белая карточка
с закруглёнными углами, тонкой рамкой, местом под фото слева и текстом справа.
Рамки берутся из layout.json, поэтому демо-карточка выглядит как настоящая.

Свой шаблон всегда важнее: этот модуль вызывается только когда PDF нет.
"""
from __future__ import annotations

import os

PAGE_W = 520.0
PAGE_H = 160.0

# Куда попадут поля, если в layout.json нет своих rect.
HINTS = {
    "photo": (20.0, 20.0, 150.0, 140.0),
    "name": (165.0, 25.0, 340.0, 55.0),
    "desc": (165.0, 60.0, 500.0, 110.0),
    "price": (165.0, 115.0, 280.0, 145.0),
    "badge": (350.0, 25.0, 500.0, 50.0),
}
HINT_ORDER = ("photo", "name", "desc", "price", "badge")

LINE = (0.82, 0.82, 0.82)      # тонкая серая линия
SOFT = (0.94, 0.94, 0.94)      # заливка под фото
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
    """Размер страницы из layout, но не меньше PAGE_W/PAGE_H."""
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

    # белый фон
    page.draw_rect(fitz.Rect(0, 0, width, height), color=None, fill=(1, 1, 1))

    # внешняя рамка с закруглёнными углами
    outer = fitz.Rect(2, 2, width - 2, height - 2)
    radius = 8.0 / min(outer.width, outer.height)
    try:
        page.draw_rect(outer, color=LINE, width=0.8, radius=radius, fill=None)
    except (TypeError, ValueError):
        page.draw_rect(outer, color=LINE, width=0.8)

    for name in HINT_ORDER:
        opt = fields.get(name) or {}
        rect = _as_rect(opt.get("rect")) if opt.get("rect") else None
        if rect is None:
            rect = fitz.Rect(*HINTS[name])

        if str(opt.get("type", "text")).lower() == "image":
            # место под фото — мягкая заливка
            page.draw_rect(rect, color=None, fill=SOFT)
            page.insert_text((rect.x0 + 6, rect.y0 + 14), "ФОТО",
                             fontsize=7, color=LABEL)
        elif name == "badge":
            # плашка рисуется в шаблоне, программа только вносит текст
            fill = (0.88, 0.21, 0.17)
            radius = 4.0 / min(rect.width, rect.height)
            try:
                page.draw_rect(rect, color=None, fill=fill, radius=radius)
            except (TypeError, ValueError):
                page.draw_rect(rect, color=None, fill=fill)
        else:
            token = str(opt.get("token") or "")
            if token:
                page.insert_text((rect.x0 + 4, rect.y0 + 12), token,
                                 fontsize=8, color=TOKEN)

    page.insert_text((6, height - 6),
                     "Демонстрационный шаблон — создан программой",
                     fontsize=6, color=LABEL)

    folder = os.path.dirname(os.path.abspath(str(path)))
    if folder:
        os.makedirs(folder, exist_ok=True)
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path
