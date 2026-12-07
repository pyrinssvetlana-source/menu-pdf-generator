#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_demo.py — создаёт демонстрационный шаблон templates/card.pdf.

Нужен, если своего макета ещё нет: после этого программа собирает карточки
на простом демо-шаблоне, без ошибки «не найден шаблон».

Запуск:
    py -3 make_demo.py

Свой шаблон важнее: положите его в templates/card.pdf — демо-файл просто
заменится вашим (или выберите свой через «Выбрать…» в окне).
"""
from __future__ import annotations

import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

try:
    import demo_template
except SystemExit:
    raise
except Exception as exc:
    print("Не удалось загрузить demo_template.py: %s" % exc)
    print("Файл должен лежать рядом с menu_pdf.py.")
    sys.exit(1)


def main():
    layout = {}
    layout_path = os.path.join(BASE, "layout.json")
    if os.path.exists(layout_path):
        try:
            with open(layout_path, encoding="utf-8-sig") as f:
                layout = json.load(f)
        except Exception as exc:
            print("! layout.json не прочитан (%s) — делаю шаблон по умолчанию" % exc)
    else:
        print("! layout.json не найден — делаю шаблон по умолчанию")

    out = os.path.join(BASE, "templates", "card.pdf")
    if os.path.exists(out):
        print("templates/card.pdf уже есть — перезаписываю демонстрационным.")

    try:
        demo_template.make_demo_template(out, layout)
    except ImportError:
        print('Нет PyMuPDF. Выполните:  py -m pip install "pymupdf>=1.24" pillow')
        return 1
    except Exception as exc:
        print("Не получилось создать шаблон: %s" % exc)
        return 1

    print("Готово: %s" % out)
    print("Теперь запустите run_app.bat — шаблон уже на месте.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
