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
        # Тёмная тема как в макете Preview
        BG = "#0f172a"
        SURFACE = "#1e293b"
        SURFACE2 = "#334155"
        TEXT = "#f1f5f9"
        MUTED = "#94a3b8"
        BORDER = "#475569"
        PRIMARY = "#8b5cf6"
        ACCENT = "#06b6d4"
        SUCCESS = "#10b981"

        self.configure(bg=BG)
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=SURFACE, foreground=TEXT, fieldbackground=SURFACE2,
                       bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        style.configure("TLabel", background=SURFACE, foreground=TEXT)
        style.configure("TEntry", fieldbackground=SURFACE2, foreground=TEXT, insertcolor=TEXT)
        style.configure("TCombobox", fieldbackground=SURFACE2, foreground=TEXT)
        style.configure("TButton", background=PRIMARY, foreground="white", borderwidth=0, focusthickness=0)
        style.map("TButton", background=[("active", "#7c3aed"), ("disabled", SURFACE2)])
        style.configure("TFrame", background=SURFACE)
        style.configure("TLabelframe", background=SURFACE, foreground=MUTED, bordercolor=BORDER)
        style.configure("TLabelframe.Label", background=SURFACE, foreground=MUTED)
        style.configure("Treeview", background=SURFACE2, foreground=TEXT, fieldbackground=SURFACE2,
                       rowheight=26, bordercolor=BORDER)
        style.configure("Treeview.Heading", background=SURFACE, foreground=MUTED)
        style.map("Treeview", background=[("selected", PRIMARY)], foreground=[("selected", "white")])
        style.configure("Vertical.TScrollbar", background=SURFACE2, troughcolor=SURFACE, arrowcolor=MUTED)

        # Заголовок с градиентом
        header = tk.Canvas(self, height=70, bg=BG, highlightthickness=0)
        header.pack(fill="x")
        header.create_rectangle(0, 0, 2000, 70, fill=BG, outline="")
        header.create_text(32, 28, anchor="w", text="Генератор PDF-карточек меню",
                           fill=PRIMARY, font=("Segoe UI", 20, "bold"))
        header.create_text(32, 52, anchor="w", text="Создание карточек и общего листа 16001×9000 px",
                           fill=MUTED, font=("Segoe UI", 11))

        # Основная область
        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        # Левая панель — файлы и карточки
        left_panel = tk.Frame(main, bg=SURFACE, bd=0, highlightthickness=1,
                              highlightbackground=BORDER)
        left_panel.pack(side="left", fill="both", expand=True, padx=(0, 6))

        # Файлы
        files_frame = tk.LabelFrame(left_panel, text="Файлы", bg=SURFACE, fg=MUTED,
                                    font=("Segoe UI", 10, "bold"), bd=1, relief="solid")
        files_frame.pack(fill="x", padx=10, pady=(10, 6))
        files_frame.columnconfigure(1, weight=1)

        def file_row(row, label, var, cmd):
            tk.Label(files_frame, text=label, bg=SURFACE, fg=TEXT,
                     font=("Segoe UI", 10)).grid(row=row, column=0, sticky="w", padx=8, pady=4)
            e = tk.Entry(files_frame, textvariable=var, bg=SURFACE2, fg=TEXT,
                         insertbackground=TEXT, relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=PRIMARY)
            e.grid(row=row, column=1, sticky="we", padx=4, pady=4, ipady=4)
            b = tk.Button(files_frame, text="Выбрать…", command=cmd, bg=PRIMARY, fg="white",
                          relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
                          activebackground="#7c3aed", activeforeground="white")
            b.grid(row=row, column=2, padx=8, pady=4)

        file_row(0, "Шаблон PDF:", self.var_template, self._pick_template)
        file_row(1, "layout.json:", self.var_layout, self._pick_layout)
        file_row(2, "Папка результата:", self.var_out, self._pick_out)

        # Карточки
        cards_frame = tk.LabelFrame(left_panel, text="Карточки", bg=SURFACE, fg=MUTED,
                                    font=("Segoe UI", 10, "bold"), bd=1, relief="solid")
        cards_frame.pack(fill="both", expand=True, padx=10, pady=6)

        self.tree = ttk.Treeview(cards_frame, columns=("name", "price", "badge"),
                                 show="headings", height=12)
        self.tree.heading("name", text="Название")
        self.tree.heading("price", text="Цена")
        self.tree.heading("badge", text="Плашка")
        self.tree.column("name", width=280)
        self.tree.column("price", width=90, anchor="e")
        self.tree.column("badge", width=120)
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll = ttk.Scrollbar(cards_frame, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y", pady=8, padx=(0, 8))
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Правая панель — данные карточки
        right_panel = tk.Frame(main, bg=SURFACE, bd=0, highlightthickness=1,
                               highlightbackground=BORDER, width=420)
        right_panel.pack(side="right", fill="y", padx=(6, 0))
        right_panel.pack_propagate(False)

        data_frame = tk.LabelFrame(right_panel, text="Данные карточки", bg=SURFACE, fg=MUTED,
                                   font=("Segoe UI", 10, "bold"), bd=1, relief="solid")
        data_frame.pack(fill="both", expand=True, padx=10, pady=10)
        data_frame.columnconfigure(0, weight=1)

        def field_label(text, row, col=0):
            tk.Label(data_frame, text=text, bg=SURFACE, fg=MUTED,
                     font=("Segoe UI", 9)).grid(row=row, column=col, sticky="w", padx=8, pady=(10, 2))

        def entry_widget(var, row, colspan=2, width=None):
            e = tk.Entry(data_frame, textvariable=var, bg=SURFACE2, fg=TEXT,
                         insertbackground=TEXT, relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=PRIMARY)
            e.grid(row=row, column=0, columnspan=colspan, sticky="we", padx=8, pady=(0, 4),
                   ipady=6)
            if width:
                e.configure(width=width)
            return e

        field_label("Название", 0)
        entry_widget(self.var_name, 1)

        field_label("Описание", 2)
        self.txt_desc = tk.Text(data_frame, height=4, bg=SURFACE2, fg=TEXT,
                                insertbackground=TEXT, relief="flat", bd=0,
                                highlightthickness=1, highlightbackground=BORDER,
                                highlightcolor=PRIMARY, wrap="word", font=("Segoe UI", 10))
        self.txt_desc.grid(row=3, column=0, columnspan=2, sticky="we", padx=8, pady=(0, 4))

        field_label("Цена", 4, 0)
        entry_widget(self.var_price, 5, colspan=1, width=18)
        field_label("Плашка", 4, 1)
        # разместим плашку рядом
        badge_e = tk.Entry(data_frame, textvariable=self.var_badge, bg=SURFACE2, fg=TEXT,
                           insertbackground=TEXT, relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=BORDER, highlightcolor=PRIMARY)
        badge_e.grid(row=5, column=1, sticky="we", padx=8, pady=(0, 4), ipady=6)

        field_label("Фото", 6)
        photo_row = tk.Frame(data_frame, bg=SURFACE)
        photo_row.grid(row=7, column=0, columnspan=2, sticky="we", padx=8, pady=(0, 4))
        photo_e = tk.Entry(photo_row, textvariable=self.var_photo, bg=SURFACE2, fg=TEXT,
                           insertbackground=TEXT, relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=BORDER, highlightcolor=PRIMARY)
        photo_e.pack(side="left", fill="x", expand=True, ipady=6)
        photo_btn = tk.Button(photo_row, text="…", command=self._pick_photo, bg=PRIMARY,
                              fg="white", relief="flat", bd=0, padx=8, pady=4, cursor="hand2")
        photo_btn.pack(side="left", padx=(4, 0))

        field_label("Макет (template)", 8)
        self.cmb_template = ttk.Combobox(data_frame, textvariable=self.var_item_template,
                                         width=22, state="readonly")
        self.cmb_template.grid(row=9, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 4))

        btn_frame = tk.Frame(data_frame, bg=SURFACE)
        btn_frame.grid(row=10, column=0, columnspan=2, sticky="we", padx=8, pady=12)
        for text, cmd in [("Обновить", self._apply_form), ("Добавить", self._add_item),
                          ("Дублировать", self._dup_item), ("Удалить", self._del_item)]:
            b = tk.Button(btn_frame, text=text, command=cmd, bg=SURFACE2, fg=TEXT,
                          relief="flat", bd=0, padx=10, pady=6, cursor="hand2",
                          activebackground=PRIMARY, activeforeground="white")
            b.pack(side="left", padx=(0, 4))

        # Сборка
        build_frame = tk.Frame(self, bg=SURFACE, bd=0, highlightthickness=1,
                               highlightbackground=BORDER)
        build_frame.pack(fill="x", padx=12, pady=4)

        build_inner = tk.Frame(build_frame, bg=SURFACE)
        build_inner.pack(fill="x", padx=10, pady=8)

        def build_btn(text, cmd, color=PRIMARY):
            b = tk.Button(build_inner, text=text, command=cmd, bg=color, fg="white",
                          relief="flat", bd=0, padx=14, pady=8, cursor="hand2",
                          font=("Segoe UI", 10, "bold"), activebackground="#7c3aed")
            b.pack(side="left", padx=(0, 6))
            return b

        build_btn("Собрать карточки", lambda: self._start(sheet=False))
        build_btn("Собрать макет 16001×9000", lambda: self._start(sheet=True), ACCENT)
        build_btn("Открыть результат", self._open_out, SUCCESS)

        tk.Label(build_inner, text="   Колонки", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(build_inner, textvariable=self.var_cols, bg=SURFACE2, fg=TEXT, width=5,
                 relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
                 insertbackground=TEXT).pack(side="left", padx=4, ipady=4)
        tk.Label(build_inner, text="Ряды", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))
        tk.Entry(build_inner, textvariable=self.var_rows, bg=SURFACE2, fg=TEXT, width=5,
                 relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
                 insertbackground=TEXT).pack(side="left", padx=4, ipady=4)
        tk.Label(build_inner, text="Отступ", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))
        tk.Entry(build_inner, textvariable=self.var_gap, bg=SURFACE2, fg=TEXT, width=5,
                 relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
                 insertbackground=TEXT).pack(side="left", padx=4, ipady=4)
        tk.Label(build_inner, text="(0 — подобрать)", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(6, 0))

        # Журнал
        log_frame = tk.Frame(self, bg=SURFACE, bd=0, highlightthickness=1,
                             highlightbackground=BORDER)
        log_frame.pack(fill="both", expand=False, padx=12, pady=(4, 10))
        tk.Label(log_frame, text="Журнал", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(6, 2))
        self.log = ScrolledText(log_frame, height=8, state="disabled", wrap="word",
                                bg=SURFACE2, fg=MUTED, insertbackground=TEXT,
                                relief="flat", bd=0, font=("Consolas", 10))
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    # ---------------------------- пути и настройки ----------------------------

    def _init_paths(self):
        template = os.path.join(self.base_dir, "templates", "card.pdf")
        if not os.path.exists(template):
            try:
                import demo_template
                import json as _json
                layout_path = os.path.join(self.base_dir, "layout.json")
                layout = {}
                if os.path.exists(layout_path):
                    with open(layout_path, encoding="utf-8-sig") as f:
                        layout = _json.load(f)
                demo_template.make_demo_template(template, layout)
                self._append("Демо-шаблон создан: %s\n" % template)
            except Exception as exc:
                self._append("! не удалось создать демо-шаблон: %s\n" % exc)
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
