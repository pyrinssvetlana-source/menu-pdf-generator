#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
menu_app.py — окно для правки карточек меню и сборки PDF / общего макета.

Запуск:
    py -3 menu_app.py        (или двойным щелчком по run_app.bat)

Рядом должны лежать menu_pdf.py и layout.json, установлены pymupdf и pillow
(см. README). Работает через те же функции, что и menu_pdf.py, — результат
полностью совпадает с запуском из командной строки.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

try:
    import menu_pdf
except SystemExit as exc:      # нет pymupdf/pillow — menu_pdf завершается с текстом ошибки
    _root = tk.Tk()
    _root.withdraw()
    messagebox.showerror(
        "Не хватает библиотек",
        (str(exc) or "") + "\n\nУстановите зависимости:\n"
        "pip install \"pymupdf>=1.24\" pillow",
    )
    sys.exit(1)


class QueueWriter:
    """Подменяет stdout, чтобы печать программы шла в журнал окна."""

    def __init__(self, q):
        self.q = q

    def write(self, text):
        if text:
            self.q.put(text)

    def flush(self):
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Карточки меню — сборка PDF")
        self.geometry("1120x820")
        self.minsize(960, 700)

        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.items = []
        self.selected = None
        self.log_queue = queue.Queue()
        self.busy = False
        self.last_out = ""

        self.var_template = tk.StringVar()
        self.var_layout = tk.StringVar()
        self.var_out = tk.StringVar()
        self.var_name = tk.StringVar()
        self.var_price = tk.StringVar()
        self.var_badge = tk.StringVar()
        self.var_photo = tk.StringVar()
        self.var_item_template = tk.StringVar()
        self.var_cols = tk.StringVar(value="0")
        self.var_rows = tk.StringVar(value="0")
        self.var_gap = tk.StringVar(value="0")

        self._build_ui()
        self._init_paths()
        self._reload_templates()
        self._load_items()
        self._append("Проверьте шаблон и layout.json, затем «Собрать карточки».\n")
        self.after(120, self._drain_log)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------------------- интерфейс ----------------------------

    def _build_ui(self):
        p = {"padx": 6, "pady": 3}
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview", rowheight=24)

        top = ttk.LabelFrame(self, text="Файлы")
        top.pack(fill="x", padx=10, pady=(10, 4))

        ttk.Label(top, text="Шаблон PDF:").grid(row=0, column=0, sticky="w", **p)
        ttk.Entry(top, textvariable=self.var_template).grid(row=0, column=1, sticky="we", **p)
        ttk.Button(top, text="Выбрать…", command=self._pick_template).grid(row=0, column=2, **p)

        ttk.Label(top, text="layout.json:").grid(row=1, column=0, sticky="w", **p)
        ttk.Entry(top, textvariable=self.var_layout).grid(row=1, column=1, sticky="we", **p)
        ttk.Button(top, text="Выбрать…", command=self._pick_layout).grid(row=1, column=2, **p)

        ttk.Label(top, text="Папка результата:").grid(row=2, column=0, sticky="w", **p)
        ttk.Entry(top, textvariable=self.var_out).grid(row=2, column=1, sticky="we", **p)
        ttk.Button(top, text="Выбрать…", command=self._pick_out).grid(row=2, column=2, **p)
        top.columnconfigure(1, weight=1)

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=10, pady=4)

        left = ttk.LabelFrame(body, text="Карточки")
        left.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(left, columns=("name", "price", "badge"),
                                 show="headings", height=14)
        self.tree.heading("name", text="Название")
        self.tree.heading("price", text="Цена")
        self.tree.heading("badge", text="Плашка")
        self.tree.column("name", width=260)
        self.tree.column("price", width=90, anchor="e")
        self.tree.column("badge", width=110)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        right = ttk.LabelFrame(body, text="Данные карточки")
        right.pack(side="left", fill="both", padx=(8, 0))
        right.columnconfigure(0, weight=1)

        ttk.Label(right, text="Название").grid(row=0, column=0, sticky="w", padx=8, pady=(10, 0))
        ttk.Entry(right, textvariable=self.var_name, width=44).grid(
            row=1, column=0, columnspan=2, sticky="we", padx=8)

        ttk.Label(right, text="Описание").grid(row=2, column=0, sticky="w", padx=8, pady=(10, 0))
        self.txt_desc = tk.Text(right, height=4, width=44, wrap="word")
        self.txt_desc.grid(row=3, column=0, columnspan=2, sticky="we", padx=8)

        ttk.Label(right, text="Цена").grid(row=4, column=0, sticky="w", padx=8, pady=(10, 0))
        ttk.Entry(right, textvariable=self.var_price, width=18).grid(row=5, column=0, sticky="w", padx=8)
        ttk.Label(right, text="Плашка").grid(row=4, column=1, sticky="w", padx=8, pady=(10, 0))
        ttk.Entry(right, textvariable=self.var_badge, width=18).grid(row=5, column=1, sticky="w", padx=8)

        ttk.Label(right, text="Фото").grid(row=6, column=0, sticky="w", padx=8, pady=(10, 0))
        photo_row = ttk.Frame(right)
        photo_row.grid(row=7, column=0, columnspan=2, sticky="we", padx=8)
        ttk.Entry(photo_row, textvariable=self.var_photo).pack(side="left", fill="x", expand=True)
        ttk.Button(photo_row, text="…", width=3, command=self._pick_photo).pack(side="left", padx=(4, 0))

        ttk.Label(right, text="Макет (template)").grid(row=8, column=0, sticky="w", padx=8, pady=(10, 0))
        self.cmb_template = ttk.Combobox(right, textvariable=self.var_item_template,
                                         width=22, state="readonly")
        self.cmb_template.grid(row=9, column=0, sticky="w", padx=8)

        buttons = ttk.Frame(right)
        buttons.grid(row=10, column=0, columnspan=2, sticky="we", padx=8, pady=12)
        ttk.Button(buttons, text="Обновить в списке", command=self._apply_form).pack(side="left")
        ttk.Button(buttons, text="Добавить", command=self._add_item).pack(side="left", padx=4)
        ttk.Button(buttons, text="Дублировать", command=self._dup_item).pack(side="left")
        ttk.Button(buttons, text="Удалить", command=self._del_item).pack(side="left", padx=4)

        build = ttk.LabelFrame(self, text="Сборка")
        build.pack(fill="x", padx=10, pady=4)
        ttk.Button(build, text="Собрать карточки",
                   command=lambda: self._start(sheet=False)).pack(side="left", padx=6, pady=8)
        ttk.Button(build, text="Собрать общий макет 16001 × 9000",
                   command=lambda: self._start(sheet=True)).pack(side="left", padx=6)
        ttk.Button(build, text="Открыть результат",
                   command=self._open_out).pack(side="left", padx=6)
        ttk.Label(build, text="   Колонки").pack(side="left")
        ttk.Entry(build, textvariable=self.var_cols, width=5).pack(side="left")
        ttk.Label(build, text="Ряды").pack(side="left", padx=(8, 0))
        ttk.Entry(build, textvariable=self.var_rows, width=5).pack(side="left")
        ttk.Label(build, text="Отступ").pack(side="left", padx=(8, 0))
        ttk.Entry(build, textvariable=self.var_gap, width=5).pack(side="left")
        ttk.Label(build, text="(0 — подобрать)").pack(side="left", padx=(6, 0))

        log_frame = ttk.LabelFrame(self, text="Журнал")
        log_frame.pack(fill="both", expand=False, padx=10, pady=(4, 10))
        self.log = ScrolledText(log_frame, height=9, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)

    # ---------------------------- пути и настройки ----------------------------

    def _init_paths(self):
        template = os.path.join(self.base_dir, "templates", "card.pdf")
        self.var_template.set(template if os.path.exists(template) else "")
        self.var_layout.set(os.path.join(self.base_dir, "layout.json"))
        self.var_out.set(os.path.join(self.base_dir, "out"))

    def _read_layout(self):
        path = self.var_layout.get().strip()
        if not path or not os.path.exists(path):
            return {}
        try:
            with open(path, encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception as exc:
            self._append("! не прочитан %s: %s\n" % (path, exc))
            return {}

    def _reload_templates(self):
        layout = self._read_layout()
        templates = layout.get("templates") or {}
        self.cmb_template["values"] = list(templates.keys())
        sheet = layout.get("sheet") or {}
        self.var_cols.set(str(sheet.get("columns", 0) or 0))
        self.var_rows.set(str(sheet.get("rows", 0) or 0))
        self.var_gap.set(str(sheet.get("gap_x", 0) or 0))

    def _pick_template(self):
        path = filedialog.askopenfilename(
            title="Шаблон карточки", initialdir=self.base_dir,
            filetypes=[("PDF", "*.pdf"), ("Все файлы", "*.*")])
        if path:
            self.var_template.set(path)
            self._append("Шаблон: %s\n" % path)

    def _pick_layout(self):
        path = filedialog.askopenfilename(
            title="layout.json", initialdir=self.base_dir,
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")])
        if path:
            self.var_layout.set(path)
            self._reload_templates()
            self._append("Настройки: %s\n" % path)

    def _pick_out(self):
        path = filedialog.askdirectory(title="Папка результата", initialdir=self.base_dir)
        if path:
            self.var_out.set(path)

    def _pick_photo(self):
        path = filedialog.askopenfilename(
            title="Фото блюда", initialdir=self.base_dir,
            filetypes=[("Изображения", "*.jpg *.jpeg *.png *.webp *.tif *.tiff"),
                       ("Все файлы", "*.*")])
        if path:
            self.var_photo.set(path)

    # ---------------------------- список карточек ----------------------------

    def _items_path(self):
        return os.path.join(self.base_dir, "menu_items.json")

    def _load_items(self):
        path = self._items_path()
        data = None
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    data = data.get("items", [])
            except Exception as exc:
                self._append("! не прочитан menu_items.json: %s\n" % exc)
                data = None
        if data:
            self.items = [dict(r) for r in data]
        else:
            self.items = [
                {"name": "Чизмаки тунец",
                 "desc": "Простой ролл с рисом, творожным сыром, нори и тунцом.",
                 "price": "220 р.", "badge": "НОВИНКА", "photo": ""},
                {"name": "Чизмаки лосось",
                 "desc": "Ролл с лососем, творожным сыром и нори.",
                 "price": "260 р.", "badge": "", "photo": ""},
            ]
        self.selected = None
        self._refresh_tree(select=0)

    def _save_items(self):
        try:
            with open(self._items_path(), "w", encoding="utf-8") as f:
                json.dump({"items": self.items}, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            self._append("! не удалось сохранить список: %s\n" % exc)

    def _refresh_tree(self, select=None):
        self.tree.delete(*self.tree.get_children())
        for i, item in enumerate(self.items):
            self.tree.insert("", "end", iid=str(i),
                             values=(item.get("name", ""),
                                     item.get("price", ""),
                                     item.get("badge", "")))
        if self.items:
            index = 0 if select is None else max(0, min(select, len(self.items) - 1))
            self.tree.selection_set(str(index))
            self.tree.see(str(index))
            self.selected = index
            self._fill_form(self.items[index])
        else:
            self.selected = None
            self._fill_form({})

    def _form_data(self):
        data = {
            "name": self.var_name.get().strip(),
            "desc": self.txt_desc.get("1.0", "end").strip(),
            "price": self.var_price.get().strip(),
            "badge": self.var_badge.get().strip(),
            "photo": self.var_photo.get().strip(),
        }
        template = self.var_item_template.get().strip()
        if template:
            data["template"] = template
        return data

    def _fill_form(self, item):
        self.var_name.set(item.get("name", ""))
        self.txt_desc.delete("1.0", "end")
        self.txt_desc.insert("1.0", item.get("desc", ""))
        self.var_price.set(item.get("price", ""))
        self.var_badge.set(item.get("badge", ""))
        self.var_photo.set(item.get("photo", ""))
        self.var_item_template.set(item.get("template", ""))

    def _on_select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index == self.selected:
            return
        if self.selected is not None and self.selected < len(self.items):
            self.items[self.selected] = self._form_data()
        self.selected = index
        self._fill_form(self.items[index])

    def _apply_form(self, store_only=False):
        if self.selected is None or self.selected >= len(self.items):
            return
        data = self._form_data()
        self.items[self.selected] = data
        iid = str(self.selected)
        if self.tree.exists(iid):
            self.tree.item(iid, values=(data.get("name", ""),
                                        data.get("price", ""),
                                        data.get("badge", "")))
        if not store_only:
            self._save_items()
            self._append("Сохранено: %s\n" % (data.get("name") or "без названия"))

    def _add_item(self):
        self._apply_form(store_only=True)
        self.items.append({"name": "Новая карточка", "desc": "",
                           "price": "", "badge": "", "photo": ""})
        self.selected = None
        self._refresh_tree(select=len(self.items) - 1)
        self._save_items()

    def _dup_item(self):
        if self.selected is None:
            return
        self._apply_form(store_only=True)
        clone = dict(self.items[self.selected])
        clone["name"] = (clone.get("name") or "Карточка") + " (копия)"
        self.items.insert(self.selected + 1, clone)
        index = self.selected + 1
        self.selected = None
        self._refresh_tree(select=index)
        self._save_items()

    def _del_item(self):
        if self.selected is None:
            return
        name = self.items[self.selected].get("name", "")
        if not messagebox.askyesno("Удалить", "Удалить карточку «%s»?" % name):
            return
        del self.items[self.selected]
        self.selected = None
        self._refresh_tree(select=0)
        self._save_items()

    # ---------------------------- сборка ----------------------------

    @staticmethod
    def _int(value):
        try:
            return int(str(value).strip() or 0)
        except ValueError:
            return 0

    def _start(self, sheet):
        if self.busy:
            messagebox.showinfo("Подождите", "Сборка уже идёт.")
            return
        self._apply_form(store_only=True)
        self._save_items()
        if not self.items:
            messagebox.showinfo("Пусто", "Добавьте хотя бы одну карточку.")
            return
        self.busy = True
        self._append("\n=== %s ===\n" % ("Карточки и общий макет" if sheet else "Карточки"))
        threading.Thread(target=self._worker, args=(sheet,), daemon=True).start()

    def _worker(self, sheet):
        old_stdout = sys.stdout
        sys.stdout = QueueWriter(self.log_queue)
        try:
            produced, layout, out_dir = self._build_cards()
            if sheet:
                self._build_sheet(produced, layout, out_dir)
            self._emit("Готово: %d карточ(ек), папка %s\n" % (len(produced), out_dir))
        except Exception as exc:
            self._emit("ОШИБКА: %s\n" % exc)
        finally:
            sys.stdout = old_stdout
            self.busy = False

    def _build_cards(self):
        layout_path = self.var_layout.get().strip()
        if not layout_path or not os.path.exists(layout_path):
            raise FileNotFoundError("не выбран файл layout.json")
        with open(layout_path, encoding="utf-8-sig") as f:
            layout = json.load(f)

        templates = layout.get("templates")
        if not templates:
            templates = {"default": {
                "file": layout.get("file"),
                "page": layout.get("page", 0),
                "fonts": layout.get("fonts"),
                "fields": layout.get("fields", {}),
            }}
        default_key = layout.get("default_template") or next(iter(templates))

        override = self.var_template.get().strip()
        if override and os.path.exists(override):
            for spec in templates.values():
                spec["file"] = override

        base = os.path.dirname(os.path.abspath(layout_path))
        out_dir = self.var_out.get().strip() or os.path.join(self.base_dir, "out")
        os.makedirs(out_dir, exist_ok=True)

        produced = []
        for i, item in enumerate(self.items, 1):
            row = {k: item.get(k, "") for k in ("name", "desc", "price", "badge", "photo")}
            if item.get("template"):
                row["template"] = item["template"]
            key = str(row.get("template") or "").strip() or default_key
            spec = templates.get(key)
            if spec is None:
                self._emit("  ! макет %r не найден, беру %r\n" % (key, default_key))
                spec = templates[default_key]
            label = menu_pdf.safe_name(row.get("name", ""), "%03d" % i)
            out_pdf = os.path.join(out_dir, "%03d_%s.pdf" % (i, label))
            menu_pdf.build_one(spec, row, out_pdf, base, True, 150)
            produced.append(out_pdf)
            self._emit("  [%d/%d] %s\n" % (i, len(self.items), os.path.basename(out_pdf)))

        self.last_out = out_dir
        return produced, layout, out_dir

    def _build_sheet(self, produced, layout, out_dir):
        cfg = dict(menu_pdf.SHEET_DEFAULTS)
        cfg.update({k: v for k, v in (layout.get("sheet") or {}).items()
                    if k in menu_pdf.SHEET_DEFAULTS})
        cols = self._int(self.var_cols.get())
        rows = self._int(self.var_rows.get())
        gap = self._int(self.var_gap.get())
        if cols:
            cfg["columns"] = cols
        if rows:
            cfg["rows"] = rows
        if gap:
            cfg["gap_x"] = gap
            cfg["gap_y"] = gap
        made = menu_pdf.build_sheets(produced, cfg, out_dir)
        if made:
            self._emit("  макет: %s\n" % ", ".join(os.path.basename(p) for p in made))

    def _open_out(self):
        path = self.last_out or self.var_out.get().strip()
        if not path or not os.path.isdir(path):
            messagebox.showinfo("Пока пусто", "Папка результата ещё не создана.")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)      # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            self._append("! не удалось открыть папку: %s\n" % exc)

    # ---------------------------- журнал ----------------------------

    def _append(self, text):
        """Дописать в журнал. Вызывать только из главного потока."""
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _emit(self, text):
        """Строка в журнал из фонового потока — только через очередь."""
        self.log_queue.put(text)

    def _drain_log(self):
        while True:
            try:
                text = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append(text)
        self.after(120, self._drain_log)

    def _on_close(self):
        try:
            self._apply_form(store_only=True)
            self._save_items()
        except Exception:
            pass
        self.destroy()


def main():
    App().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
