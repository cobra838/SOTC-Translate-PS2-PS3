"""Tkinter UI for editing existing menu records, without modifying PNGs."""
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageChops, ImageDraw, ImageTk
from model import FIELDS, Project
from file_drop import DropTk, enable_file_drop

with Path(__file__).with_name('localization.json').open(encoding='utf-8') as stream:
    TRANSLATIONS = json.load(stream)

FIELD_LABELS = {name: 'field_' + name for name in FIELDS}
LANGUAGE_NAMES = {code: strings['language_name'] for code, strings in TRANSLATIONS.items()}


def background(size, mode):
    if mode != 'checker':
        return Image.new('RGBA', size, '#ffffff' if mode == 'light' else '#181d25')
    image = Image.new('RGBA', size, '#b8b8b8')
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], 12):
        for x in range(0, size[0], 12):
            if (x // 12 + y // 12) % 2:
                draw.rectangle((x, y, x + 11, y + 11), fill='#e8e8e8')
    return image


class Editor(DropTk):
    def __init__(self, language='ru'):
        super().__init__()
        if language not in TRANSLATIONS:
            raise ValueError(f'Unsupported interface language: {language}')
        self.language = language
        self._localized = []
        self._status_message = ('status_start', {})
        self.title(self.t('window_title'))
        self.geometry('1420x900')
        self.minsize(1000, 650)
        self.project = None
        self.image = None
        self.display_image = None
        self.image_path = None
        self.records = []
        self.selected = None
        self.zoom = 2.0
        self.origin = 48
        self.drag = None
        self.history = []
        self.future = []
        self.entries = {}
        self._overlap_records = []
        self._overlap_context = None
        self.overlap_var = tk.StringVar()
        self.overlap_count = tk.StringVar()
        self.texture_var = tk.StringVar()
        self.filter_var = tk.StringVar()
        self.status = tk.StringVar(value=self.t('status_start'))
        self.details = tk.StringVar()
        self.bounds = tk.StringVar()
        self.background_mode = 'dark'
        self.background_var = tk.StringVar(value=self.t('background_dark'))
        self.language_var = tk.StringVar(value=LANGUAGE_NAMES[language])
        self.alpha_var = tk.BooleanVar(value=True)
        self.overlays_var = tk.BooleanVar(value=True)
        self.snap_var = tk.BooleanVar(value=True)
        self._build()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Control-o>', lambda event: self.choose_folder())
        self.bind('<Control-s>', lambda event: self.save())
        self.bind('<Control-KeyPress>', self.history_shortcut)
        self.bind('<Escape>', self.cancel_drag)
        self._file_drop = enable_file_drop(self, self.files_dropped)

    def t(self, key, **values):
        template = TRANSLATIONS[self.language].get(key, TRANSLATIONS['ru'][key])
        return template.format(**values)

    def localized(self, key):
        variable = tk.StringVar(value=self.t(key))
        self._localized.append((key, variable))
        return variable

    def set_status(self, key, **values):
        self._status_message = key, values
        self.status.set(self.t(key, **values))

    def error_text(self, error):
        if hasattr(error, 'message_key'):
            values = {key: self.error_text(value) if isinstance(value, Exception) else value for key, value in error.values.items()}
            return self.t(error.message_key, **values)
        return str(error)

    def update_title(self):
        title = self.t('window_title_image', name=self.image_path.name) if self.image_path else self.t('window_title')
        self.title(title)

    def language_changed(self, event=None):
        code = next(code for code, name in LANGUAGE_NAMES.items() if name == self.language_var.get())
        self.set_language(code)

    def set_language(self, language):
        if language not in TRANSLATIONS:
            raise ValueError(f'Unsupported interface language: {language}')
        self.cancel_drag()
        self.language = language
        self.language_var.set(LANGUAGE_NAMES[language])
        for key, variable in self._localized:
            variable.set(self.t(key))
        for column, key in (('#0', 'table_heading'), ('record', 'record_heading'), ('rect', 'rect_heading')):
            self.tree.heading(column, text=self.t(key))
        self.background_box.configure(values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')])
        self.background_var.set(self.t('background_' + self.background_mode))
        self.paths.configure(text=f'XFF: {self.project.root}' if self.project else self.t('no_folder'))
        for index, record in enumerate(self.records):
            if self.tree.exists(str(index)):
                self.tree.item(str(index), text=self.t('record_text', mark='*' if record.dirty else '', index=record.index))
        # Keep unapplied field input and the complete undo/redo history.
        pending = {name: entry.get() for name, entry in self.entries.items()}
        self.sync_fields()
        for name, entry in self.entries.items():
            entry.delete(0, 'end')
            entry.insert(0, pending[name])
        key, values = self._status_message
        self.status.set(self.t(key, **values))
        self.update_title()
        self.draw()

    def background_changed(self, event=None):
        self.background_mode = next(mode for mode in ('dark', 'light', 'checker') if self.t('background_' + mode) == self.background_var.get())
        self.prepare_image()

    def _build(self):
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill='x')
        for label, action in [('folder_button', self.choose_folder), ('image_button', self.choose_image), ('save_button', self.save), ('copies_button', self.save_copies), ('undo_button', self.undo), ('redo_button', self.redo)]:
            ttk.Button(bar, textvariable=self.localized(label), command=action).pack(side='left', padx=3)
        language_box = ttk.Combobox(bar, values=list(LANGUAGE_NAMES.values()), textvariable=self.language_var, state='readonly', width=10)
        language_box.pack(side='right', padx=4)
        language_box.bind('<<ComboboxSelected>>', self.language_changed)
        ttk.Label(bar, textvariable=self.localized('language_label')).pack(side='right')
        paths = ttk.Frame(self, padding=(8, 0, 8, 6))
        paths.pack(fill='x')
        self.paths = ttk.Label(paths, text=self.t('no_folder'), anchor='w')
        self.paths.pack(fill='x')
        top = ttk.Frame(self, padding=(8, 0, 8, 6))
        top.pack(fill='x')
        ttk.Label(top, textvariable=self.localized('texture_label')).pack(side='left')
        self.texture_box = ttk.Combobox(top, textvariable=self.texture_var, state='readonly', width=48)
        self.texture_box.pack(side='left', padx=6)
        self.texture_box.bind('<<ComboboxSelected>>', self.texture_changed)
        ttk.Label(top, textvariable=self.localized('filter_label')).pack(side='left')
        search = ttk.Entry(top, textvariable=self.filter_var, width=28)
        search.pack(side='left', padx=6)
        self.filter_var.trace_add('write', lambda *_: self.populate())
        panes = ttk.Panedwindow(self, orient='horizontal')
        panes.pack(fill='both', expand=True, padx=8)
        left = ttk.Frame(panes)
        center = ttk.Frame(panes)
        right = ttk.Frame(panes, width=270)
        panes.add(left, weight=2)
        panes.add(center, weight=5)
        panes.add(right, weight=1)
        self.tree = ttk.Treeview(left, columns=('record', 'rect'), selectmode='browse', height=25)
        self.tree.heading('#0', text=self.t('table_heading'))
        self.tree.column('#0', width=260, minwidth=160)
        self.tree.heading('record', text=self.t('record_heading'))
        self.tree.column('record', width=40, stretch=False)
        self.tree.heading('rect', text=self.t('rect_heading'))
        self.tree.column('rect', width=130)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(left, orient='horizontal', command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind('<<TreeviewSelect>>', self.tree_selection)
        viewbar = ttk.Frame(center)
        viewbar.grid(row=0, column=0, columnspan=2, sticky='ew')
        for label, action in [('−', lambda: self.set_zoom(self.zoom / 1.25)), ('+', lambda: self.set_zoom(self.zoom * 1.25)), ('1:1', lambda: self.set_zoom(1)), ('fit_button', self.fit)]:
            ttk.Button(viewbar, textvariable=self.localized(label) if label == 'fit_button' else tk.StringVar(value=label), width=8, command=action).pack(side='left', padx=1)
        self.zoom_label = ttk.Label(viewbar, text='200%')
        self.zoom_label.pack(side='left', padx=6)
        ttk.Checkbutton(viewbar, textvariable=self.localized('all_frames'), variable=self.overlays_var, command=self.draw).pack(side='left')
        self.canvas = tk.Canvas(center, background='#282c34', highlightthickness=0, width=650, height=650)
        self.canvas.grid(row=1, column=0, sticky='nsew')
        sx = ttk.Scrollbar(center, orient='horizontal', command=self.scroll_x)
        sy = ttk.Scrollbar(center, orient='vertical', command=self.scroll_y)
        sx.grid(row=2, column=0, sticky='ew')
        sy.grid(row=1, column=1, sticky='ns')
        self.canvas.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        center.rowconfigure(1, weight=1)
        center.columnconfigure(0, weight=1)
        self.canvas.bind('<Configure>', lambda event: self.draw())
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<ButtonPress-1>', self.pointer_down)
        self.canvas.bind('<B1-Motion>', self.pointer_move)
        self.canvas.bind('<ButtonRelease-1>', self.pointer_up)
        self.canvas.bind('<Button-3>', self.overlap_menu)
        self.canvas.bind('<ButtonPress-2>', lambda event: self.canvas.scan_mark(event.x, event.y))
        self.canvas.bind('<B2-Motion>', self.pan)
        self.canvas.bind('<Motion>', self.cursor)
        ttk.Label(right, textvariable=self.overlap_count).pack(anchor='w', pady=(4, 2))
        self.overlap_box = ttk.Combobox(right, textvariable=self.overlap_var, state='disabled', width=28, height=16)
        self.overlap_box.pack(fill='x', pady=(0, 6))
        self.overlap_box.bind('<<ComboboxSelected>>', self.overlap_choice_changed)
        self.refresh_overlap_choices()
        ttk.Label(right, textvariable=self.localized('selected_record'), font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=4)
        ttk.Label(right, textvariable=self.details, wraplength=265).pack(fill='x')
        form = ttk.Frame(right)
        form.pack(fill='x', pady=6)
        for row, (name, label) in enumerate(FIELD_LABELS.items()):
            ttk.Label(form, textvariable=self.localized(label)).grid(row=row, column=0, sticky='w', pady=3)
            entry = ttk.Entry(form, width=14)
            entry.grid(row=row, column=1, padx=5)
            entry.bind('<Return>', lambda event: self.apply_fields())
            self.entries[name] = entry
        ttk.Button(right, textvariable=self.localized('apply_button'), command=self.apply_fields).pack(fill='x', pady=3)
        ttk.Button(right, textvariable=self.localized('reset_button'), command=self.reset_record).pack(fill='x', pady=3)
        ttk.Label(right, textvariable=self.bounds, wraplength=265).pack(fill='x', pady=6)
        ttk.Separator(right).pack(fill='x', pady=6)
        ttk.Label(right, textvariable=self.localized('png_preview')).pack(anchor='w')
        self.background_box = ttk.Combobox(right, values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')], textvariable=self.background_var, state='readonly')
        bg = self.background_box
        bg.pack(fill='x', pady=4)
        bg.bind('<<ComboboxSelected>>', self.background_changed)
        ttk.Checkbutton(right, textvariable=self.localized('ps2_alpha'), variable=self.alpha_var, command=self.prepare_image).pack(anchor='w')
        ttk.Checkbutton(right, textvariable=self.localized('snap'), variable=self.snap_var).pack(anchor='w', pady=4)
        self.preview = tk.Label(right, background='#181d25')
        self.preview.pack(fill='x', pady=8)
        ttk.Label(right, textvariable=self.localized('help'), wraplength=265).pack(anchor='w', pady=8)
        ttk.Label(self, textvariable=self.status, anchor='w', padding=6).pack(fill='x')

    def report_error(self, error):
        messagebox.showerror(self.t('error_title'), self.error_text(error), parent=self)

    def confirm_discard(self):
        if self.project and self.project.dirty_documents:
            return messagebox.askyesno(self.t('unsaved_title'), self.t('discard_prompt'), parent=self)
        return True

    def choose_folder(self):
        folder = filedialog.askdirectory(title=self.t('choose_folder_title'), parent=self)
        if folder:
            self.load_project(Path(folder))

    def load_project(self, folder):
        if not self.confirm_discard():
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            project = Project(folder)
            self.project = project
            self.history.clear()
            self.future.clear()
            self.selected = None
            self.texture_box.configure(values=project.textures)
            texture = self.match_texture(self.image_path)
            self.texture_var.set(texture or project.textures[0])
            self.paths.configure(text=f'XFF: {project.root}')
            self.populate()
            self.set_status('status_loaded', tables=len(project.documents), records=len(project.records), texture=self.texture_var.get())
        except Exception as error:
            self.report_error(error)
        finally:
            self.configure(cursor='')

    def match_texture(self, path):
        if not path or not self.project:
            return None
        exact = [name for name in self.project.textures if Path(name).stem == path.stem]
        if len(exact) == 1:
            return exact[0]
        matches = [name for name in self.project.textures if Path(name).stem.casefold() == path.stem.casefold()]
        return matches[0] if len(matches) == 1 else None

    def files_dropped(self, paths):
        if len(paths) != 1 or Path(paths[0]).suffix.casefold() != '.png':
            messagebox.showerror(self.t('error_title'), self.t('error_drop_png'), parent=self)
            return
        self.cancel_drag()
        self.load_image(Path(paths[0]))

    def choose_image(self):
        name = filedialog.askopenfilename(title=self.t('choose_image_title'), filetypes=[('PNG', '*.png')], parent=self)
        if name:
            self.load_image(Path(name))

    def load_image(self, path):
        try:
            with Image.open(path) as source:
                image = source.convert('RGBA')
            self.image_path = Path(path)
            self.image = image
            alpha_max = image.getchannel('A').getextrema()[1]
            self.alpha_var.set(0 < alpha_max <= 128)
            texture = self.match_texture(self.image_path)
            if self.project:
                self.texture_var.set(texture or '')
                self.selected = None
                self.populate()
            self.prepare_image()
            self.fit()
            self.update_title()
            self.set_status('status_image' if texture or not self.project else 'status_image_unmatched', path=path, width=image.width, height=image.height)
        except Exception as error:
            self.report_error(error)

    def texture_changed(self, event=None):
        self.selected = None
        self.populate()
        if self.image_path and self.image_path.stem.casefold() != Path(self.texture_var.get()).stem.casefold():
            sibling = self.image_path.with_name(Path(self.texture_var.get()).stem + '.png')
            if sibling.is_file():
                self.load_image(sibling)
            else:
                self.image = None
                self.display_image = None
                self.image_path = None
                self.draw()
                self.set_status('status_need_png')

    def populate(self):
        self.drag = None
        self.tree.delete(*self.tree.get_children())
        self.records = self.project.for_texture(self.texture_var.get()) if self.project else []
        query = self.filter_var.get().casefold()
        for index, record in enumerate(self.records):
            if query not in record.table.casefold():
                continue
            group = 'table:' + record.table
            if not self.tree.exists(group):
                self.tree.insert('', 'end', iid=group, text=record.table, open=True)
            rect = ', '.join(f'{value:g}' for value in record.rect)
            mark = '*' if record.dirty else ''
            self.tree.insert(group, 'end', iid=str(index), text=self.t('record_text', mark=mark, index=record.index), values=(record.index, rect))
        if self.selected in self.records:
            index = str(self.records.index(self.selected))
            if self.tree.exists(index):
                self.tree.selection_set(index)
        else:
            self.selected = None
        self.sync_fields()
        self.draw()

    def tree_selection(self, event=None):
        items = self.tree.selection()
        if items and items[0].isdigit():
            self.selected = self.records[int(items[0])]
            self.sync_fields()
            self.draw()

    def select_record(self, record):
        self.selected = record
        index = str(self.records.index(record))
        if self.tree.exists(index):
            self.tree.selection_set(index)
            self.tree.see(index)
        self.sync_fields()

    def sync_fields(self):
        self.refresh_overlap_choices()
        record = self.selected
        for name, entry in self.entries.items():
            entry.delete(0, 'end')
            if record:
                entry.insert(0, repr(record.value(name)))
        if not record:
            self.details.set(self.t('select_record_hint'))
            self.bounds.set('')
            self.preview.configure(image='')
            return
        self.details.set(self.t('record_details', table=record.table, index=record.index, offset=record.offset, texture_hash=record.texture_hash, fragment_hash=record.fragment_hash))
        u, v, w, h = record.rect
        text = self.t('crop_details', end_x=u + w, end_y=v + h, screen_width=w * record.value('scale_x'), screen_height=h * record.value('scale_y'))
        if self.image and (min(u, v) < 0 or u + w > self.image.width or v + h > self.image.height):
            text += self.t('outside_png')
        self.bounds.set(text)
        self.draw_preview()

    def draw_preview(self):
        if not self.selected or not self.display_image:
            self.preview.configure(image='')
            return
        u, v, w, h = self.selected.rect
        if w <= 0 or h <= 0:
            self.preview.configure(image='')
            return
        # Clip only the preview allocation; source coordinates are never clamped.
        left, top = max(0, math.floor(u)), max(0, math.floor(v))
        right, bottom = min(self.image.width, math.ceil(u + w)), min(self.image.height, math.ceil(v + h))
        if right <= left or bottom <= top:
            self.preview.configure(image='')
            return
        piece = self.display_image.crop((left, top, right, bottom))
        ratio = min(4, 260 / piece.width, 110 / piece.height)
        piece = piece.resize((max(1, round(piece.width * ratio)), max(1, round(piece.height * ratio))), Image.Resampling.NEAREST)
        self.preview_photo = ImageTk.PhotoImage(piece)
        self.preview.configure(image=self.preview_photo)

    def remember(self, document, before):
        after = document.snapshot()
        if before != after:
            self.history.append((document, before, after))
            self.history = self.history[-200:]
            self.future.clear()

    def apply_fields(self):
        if not self.selected:
            return
        try:
            try:
                values = {name: float(entry.get()) for name, entry in self.entries.items()}
            except ValueError:
                messagebox.showerror(self.t('error_title'), self.t('error_number'), parent=self)
                return
            before = self.selected.document.snapshot()
            self.selected.update(values)
            self.remember(self.selected.document, before)
            self.changed()
        except (ValueError, OverflowError) as error:
            self.report_error(error)

    def changed(self):
        self.populate()
        count = len(self.project.dirty_documents) if self.project else 0
        self.set_status('status_changed', count=count)

    def reset_record(self):
        if not self.selected:
            return
        document = self.selected.document
        before = document.snapshot()
        for name, offset in FIELDS.items():
            document.edits.pop(self.selected.offset + offset, None)
        self.remember(document, before)
        self.changed()

    def history_shortcut(self, event):
        key = event.keysym.lower()
        windows = self.tk.call('tk', 'windowingsystem') == 'win32'
        if key == 'z' or (windows and event.keycode == 90):
            return self.redo(event) if event.state & 1 else self.undo(event)
        if key == 'y' or (windows and event.keycode == 89):
            return self.redo(event)

    def undo(self, event=None):
        if event and isinstance(self.focus_get(), ttk.Entry):
            return
        self.cancel_drag()
        if self.history:
            document, before, after = self.history.pop()
            document.edits = dict(before)
            self.future.append((document, before, after))
            self.changed()
        return 'break'

    def redo(self, event=None):
        if event and isinstance(self.focus_get(), ttk.Entry):
            return
        if self.future:
            document, before, after = self.future.pop()
            document.edits = dict(after)
            self.history.append((document, before, after))
            self.changed()
        return 'break'

    def save(self):
        if not self.project:
            return
        try:
            count = self.project.save()
            self.history.clear()
            self.future.clear()
            self.populate()
            self.set_status('status_saved', count=count)
        except Exception as error:
            self.report_error(error)

    def save_copies(self):
        if not self.project or not self.project.dirty_documents:
            self.set_status('status_no_copies')
            return
        folder = filedialog.askdirectory(title=self.t('choose_copies_title'), parent=self)
        if not folder:
            return
        try:
            count = self.project.save_copies(folder)
            self.set_status('status_copies', count=count, folder=folder)
        except Exception as error:
            self.report_error(error)

    def prepare_image(self):
        if self.image:
            display = self.image.copy()
            if self.alpha_var.get():
                display.putalpha(display.getchannel('A').point([min(255, value * 2) for value in range(256)]))
            self.display_image = Image.alpha_composite(background(display.size, self.background_mode), display)
        else:
            self.display_image = None
        self.draw()
        self.draw_preview()

    def scroll_x(self, *args):
        self.canvas.xview(*args)
        self.draw()

    def scroll_y(self, *args):
        self.canvas.yview(*args)
        self.draw()

    def pan(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.draw()

    def fit(self):
        if not self.image:
            return
        self.update_idletasks()
        self.zoom = max(0.05, min((self.canvas.winfo_width() - 96) / self.image.width, (self.canvas.winfo_height() - 96) / self.image.height))
        self.draw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.draw()

    def set_zoom(self, value, point=None):
        self.cancel_drag()
        old = self.zoom
        value = max(0.05, min(32, value))
        px, py = point or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        u = (self.canvas.canvasx(px) - self.origin) / old
        v = (self.canvas.canvasy(py) - self.origin) / old
        self.zoom = value
        self.draw()
        x0, y0, x1, y1 = map(float, self.canvas.cget('scrollregion').split())
        self.canvas.xview_moveto((self.origin + u * value - px - x0) / max(1, x1 - x0))
        self.canvas.yview_moveto((self.origin + v * value - py - y0) / max(1, y1 - y0))
        self.draw()

    def wheel(self, event):
        self.set_zoom(self.zoom * (1.25 if event.delta > 0 else 0.8), (event.x, event.y))
        return 'break'

    def visible_records(self):
        query = self.filter_var.get().casefold()
        return [record for record in self.records if query in record.table.casefold()]

    def canvas_rect(self, record):
        u, v, w, h = record.rect
        return (self.origin + u * self.zoom, self.origin + v * self.zoom, self.origin + (u + w) * self.zoom, self.origin + (v + h) * self.zoom)

    def draw(self):
        if not hasattr(self, 'canvas'):
            return
        self.canvas.delete('all')
        self.zoom_label.configure(text=f'{self.zoom * 100:.0f}%')
        image = self.display_image
        if not image:
            self.canvas.configure(scrollregion=(0, 0, 800, 600))
            self.canvas.create_text(30, 30, anchor='nw', fill='white', text=self.t('canvas_empty'))
            return
        o, z = self.origin, self.zoom
        x1, y1 = o + image.width * z, o + image.height * z
        coords = [self.canvas_rect(record) for record in self.visible_records()]
        low_x = min([0] + [min(rect[0], rect[2]) - 20 for rect in coords])
        low_y = min([0] + [min(rect[1], rect[3]) - 20 for rect in coords])
        high_x = max([x1 + o] + [max(rect[0], rect[2]) + 20 for rect in coords])
        high_y = max([y1 + o] + [max(rect[1], rect[3]) + 20 for rect in coords])
        self.canvas.configure(scrollregion=(low_x, low_y, high_x, high_y))
        # Render only the visible source crop, including at very high zoom.
        left = max(0, math.floor((self.canvas.canvasx(0) - o) / z))
        top = max(0, math.floor((self.canvas.canvasy(0) - o) / z))
        right = min(image.width, math.ceil((self.canvas.canvasx(self.canvas.winfo_width()) - o) / z))
        bottom = min(image.height, math.ceil((self.canvas.canvasy(self.canvas.winfo_height()) - o) / z))
        if right > left and bottom > top:
            piece = image.crop((left, top, right, bottom))
            piece = piece.resize((max(1, round((right - left) * z)), max(1, round((bottom - top) * z))), Image.Resampling.NEAREST)
            self.photo = ImageTk.PhotoImage(piece)
            self.canvas.create_image(o + left * z, o + top * z, anchor='nw', image=self.photo)
        self.canvas.create_rectangle(o, o, x1, y1, outline='#999999', dash=(3, 3))
        if self.overlays_var.get():
            for record in self.visible_records():
                if record is not self.selected:
                    self.canvas.create_rectangle(*self.canvas_rect(record), outline='#539cae', width=1)
        if self.selected:
            x0, y0, x1, y1 = self.canvas_rect(self.selected)
            self.canvas.create_rectangle(x0, y0, x1, y1, outline='#ffd34d', width=2)
            for x, y in self.handles(self.selected).values():
                self.canvas.create_rectangle(x - 3, y - 3, x + 3, y + 3, fill='#ffd34d', outline='#222222')
            self.canvas.create_text(x0 + 2, y0 - 4, anchor='sw', fill='#ffd34d', text=f'{self.selected.table} [{self.selected.index}]')

    def handles(self, record):
        x0, y0, x1, y1 = self.canvas_rect(record)
        return {'nw': (x0, y0), 'n': ((x0 + x1) / 2, y0), 'ne': (x1, y0), 'e': (x1, (y0 + y1) / 2), 'se': (x1, y1), 's': ((x0 + x1) / 2, y1), 'sw': (x0, y1), 'w': (x0, (y0 + y1) / 2)}

    def overlap_context(self):
        return id(self.project), self.texture_var.get(), self.image_path

    def set_overlap_records(self, records):
        self._overlap_context = self.overlap_context()
        self._overlap_records = list(records)
        self.refresh_overlap_choices()

    def refresh_overlap_choices(self):
        if not hasattr(self, 'overlap_box'):
            return
        context = self.overlap_context()
        if self._overlap_context != context:
            self._overlap_records = []
            self._overlap_context = context
        visible = {id(record) for record in self.visible_records()}
        self._overlap_records = [record for record in self._overlap_records if id(record) in visible]
        labels = [self.t('overlap_record', index=record.index, table=record.table) for record in self._overlap_records]
        self.overlap_box.configure(values=labels, state='readonly' if labels else 'disabled')
        selected = next((index for index, record in enumerate(self._overlap_records) if record is self.selected), None)
        if selected is None:
            self.overlap_var.set('')
        else:
            self.overlap_box.current(selected)
        self.overlap_count.set(self.t('overlap_panel', count=len(labels)))

    def overlap_choice_changed(self, event=None):
        index = self.overlap_box.current()
        if 0 <= index < len(self._overlap_records):
            self.choose_overlap(self._overlap_records[index])

    def records_at(self, x, y):
        records = []
        for record in reversed(self.visible_records()):
            x0, y0, x1, y1 = self.canvas_rect(record)
            if min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1):
                records.append(record)
        return records

    def choose_overlap(self, record):
        self.cancel_drag()
        self.select_record(record)
        self.canvas.focus_set()
        self.draw()

    def overlap_menu(self, event):
        if not self.display_image:
            return
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        records = self.records_at(x, y)
        self.set_overlap_records(records)
        if not records:
            return
        self.cancel_drag()
        previous_menu = getattr(self, '_overlap_popup', None)
        if previous_menu is not None:
            previous_menu.destroy()
        menu = self._overlap_popup = tk.Menu(self, tearoff=False)
        menu.add_command(label=self.t('overlap_choices', count=len(records)), state='disabled')
        menu.add_separator()
        for record in records:
            prefix = '\u2713 ' if record is self.selected else '   '
            menu.add_command(label=f'{prefix}{record.table} [{record.index}]', command=lambda item=record: self.choose_overlap(item))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def hit(self, x, y):
        if self.selected:
            for name, (hx, hy) in self.handles(self.selected).items():
                if abs(x - hx) <= 7 and abs(y - hy) <= 7:
                    return self.selected, name
        ordered = ([self.selected] if self.selected else []) + list(reversed(self.visible_records()))
        for record in ordered:
            x0, y0, x1, y1 = self.canvas_rect(record)
            if min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1):
                return record, 'move'
        return None, None

    def cursor(self, event):
        if not self.display_image:
            return
        _, mode = self.hit(self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        self.canvas.configure(cursor='fleur' if mode == 'move' else 'crosshair' if mode else '')

    def pointer_down(self, event):
        if not self.display_image:
            return
        self.canvas.focus_set()
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        record, mode = self.hit(x, y)
        records = self.records_at(x, y)
        if record is not None and not any(item is record for item in records):
            records.insert(0, record)
        self.set_overlap_records(records)
        if record:
            self._cycle_on_release = record is self.selected
            self._drag_moved = False
            self.select_record(record)
            self.drag = (record, mode, x, y, record.rect, record.document.snapshot())
            self.draw()

    def pointer_move(self, event):
        if not self.drag:
            return
        record, mode, x, y, rect, before = self.drag
        dx_pixels = self.canvas.canvasx(event.x) - x
        dy_pixels = self.canvas.canvasy(event.y) - y
        if not self._drag_moved and math.hypot(dx_pixels, dy_pixels) < 3:
            return
        self._drag_moved = True
        dx = dx_pixels / self.zoom
        dy = dy_pixels / self.zoom
        if self.snap_var.get():
            dx, dy = round(dx), round(dy)
        u, v, w, h = rect
        if mode == 'move':
            u, v = u + dx, v + dy
        else:
            if 'w' in mode:
                dx = min(dx, w - 0.001)
                u, w = u + dx, w - dx
            if 'e' in mode:
                w = max(0.001, w + dx)
            if 'n' in mode:
                dy = min(dy, h - 0.001)
                v, h = v + dy, h - dy
            if 's' in mode:
                h = max(0.001, h + dy)
        try:
            record.update(dict(zip(('u', 'v', 'width', 'height'), (u, v, w, h))))
            self.sync_fields()
            self.draw()
        except (ValueError, OverflowError):
            self.cancel_drag()

    def pointer_up(self, event=None):
        if self.drag:
            record, mode, x, y, rect, before = self.drag
            self.remember(record.document, before)
            self.drag = None
            if not self._drag_moved and self._cycle_on_release and mode == 'move':
                records = self.records_at(x, y)
                if len(records) > 1:
                    index = next((index for index, item in enumerate(records) if item is record), -1)
                    self.select_record(records[(index + 1) % len(records)])
            self.changed()

    def cancel_drag(self, event=None):
        if self.drag:
            self.drag[0].document.edits = self.drag[5]
            self.drag = None
            self.sync_fields()
            self.draw()

    def destroy(self):
        handler = getattr(self, '_file_drop', None)
        if handler is not None:
            handler.close()
        super().destroy()

    def close(self):
        if self.confirm_discard():
            self.destroy()
