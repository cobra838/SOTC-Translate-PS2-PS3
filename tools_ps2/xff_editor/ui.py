"""Tkinter UI for editing menu records, without modifying PNGs."""
import json
import math
import struct
from pathlib import Path
from decimal import Decimal
import tkinter as tk
from tkinter import colorchooser, filedialog, font as tkfont, messagebox, simpledialog, ttk

from PIL import Image, ImageChops, ImageDraw, ImageTk
from model import CaptionRecord, CAPTION_FIELDS, EditGroup, FIELDS, EDIT_FIELDS, Project, load_texture, texture_index, resource_root, resource_catalog, LayoutError
from number_field import DragNumber
from linked_text import LinkedText
from tkinterdnd2 import COPY, DND_FILES, TkinterDnD
from searchable_combo import SearchableCombobox, TextEntry, edit_shortcut
from record_names import hash_name
from appearance import ScrollPanel, TableTooltip, apply_theme, set_initial_window_geometry, schedule_windows_title_bar

with Path(__file__).with_name('localization.json').open(encoding='utf-8') as stream:
    TRANSLATIONS = json.load(stream)

FIELD_LABELS = {name: 'field_' + name for name in EDIT_FIELDS}
TREE_COLUMN_LABELS = {
    'u': 'crop_x_heading',
    'v': 'crop_y_heading',
    'width': 'crop_w_heading',
    'height': 'crop_h_heading',
    'position_x': 'screen_x_heading',
    'position_y': 'screen_y_heading',
    'scale_x': 'scale_x_heading',
    'scale_y': 'scale_y_heading',
}
LANGUAGE_NAMES = {code: strings['language_name'] for code, strings in TRANSLATIONS.items()}



def format_field(value):
    packed = struct.pack('<f', value)
    for precision in range(1, 10):
        text = format(value, f'.{precision}g')
        if struct.pack('<f', float(text)) == packed:
            plain = format(Decimal(text), 'f')
            return plain if len(plain) <= len(text) else text
    return repr(value)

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


DropTk = TkinterDnD.Tk


class FileDrop:
    def __init__(self, widget, callback):
        self.widget = widget
        self.callback = callback
        self.targets = [widget, widget.canvas]
        self.closed = False
        for target in self.targets:
            target.drop_target_register(DND_FILES)
            target.dnd_bind('<<Drop>>', self.drop)

    def drop(self, event):
        if not self.closed:
            paths = self.widget.tk.splitlist(event.data)
            self.widget.after_idle(self.callback, paths)
        return COPY

    def close(self):
        if self.closed:
            return
        self.closed = True
        for target in self.targets:
            target.drop_target_unregister()


def enable_file_drop(widget, callback):
    return FileDrop(widget, callback)


class RecordDialog(simpledialog.Dialog):
    def __init__(self, owner, document, texture, duplicate=False, name=''):
        self.owner = owner
        self.document = document
        self.texture = texture
        self.duplicate = duplicate
        self.initial_name = name
        self.result = None
        super().__init__(owner, owner.t('duplicate_record_title' if duplicate else 'create_record_title'))

    def body(self, master):
        self.palette = self.owner.palette
        self.configure(background=self.palette['background'])
        master.configure(background=self.palette['background'])
        schedule_windows_title_bar(self, self.owner.theme_mode)
        self.documents = {document.path.stem: document for document in self.owner.project.documents}
        self.table_var = tk.StringVar(value=self.document.path.stem if self.document else '')
        ttk.Label(master, text=self.owner.t('menu_preview_table')).grid(row=0, column=0, sticky='w', padx=(0, 8), pady=(0, 10))
        self.table_box = SearchableCombobox(master, textvariable=self.table_var, values=sorted(self.documents), state='disabled' if self.duplicate else 'readonly', width=48, search_label=self.owner.t('menu_preview_search'))
        self.table_box.grid(row=0, column=1, sticky='ew', pady=(0, 10))
        ttk.Label(master, text=self.owner.t('new_fragment_name')).grid(row=1, column=0, sticky='w', padx=(0, 8))
        self.name_var = tk.StringVar(value=self.initial_name)
        self.name_entry = ttk.Entry(master, textvariable=self.name_var, exportselection=False, width=48)
        self.name_entry.grid(row=1, column=1, sticky='ew')
        self.name_entry.bind('<Control-KeyPress>', lambda event: edit_shortcut(self.name_entry, event))
        self.name_entry.selection_range(0, 'end')
        self.symbol_var = tk.StringVar()
        self.hash_var = tk.StringVar()
        ttk.Label(master, textvariable=self.hash_var).grid(row=2, column=1, sticky='w', pady=4)
        ttk.Label(master, textvariable=self.symbol_var, wraplength=480).grid(row=3, column=0, columnspan=2, sticky='w', pady=(0, 10))
        ttk.Label(master, text=self.owner.t('texture_label')).grid(row=4, column=0, sticky='w', padx=(0, 8))
        self.texture_var = tk.StringVar(value=self.texture or self.owner.project.textures[0])
        textures = sorted(self.owner.project.texture_names.values(), key=str.casefold)
        ttk.Combobox(master, textvariable=self.texture_var, values=textures, state='readonly', width=48).grid(row=4, column=1, sticky='ew')
        self.name_var.trace_add('write', self.update_name)
        self.table_var.trace_add('write', self.update_name)
        self.update_name()
        master.columnconfigure(1, weight=1)
        return self.name_entry

    def update_name(self, *_):
        name = self.name_var.get()
        self.document = self.documents.get(self.table_var.get())
        self.symbol_var.set('SpriteMenuPartsDef_' + self.document.path.stem + '_' + name if name and self.document else '')
        try:
            self.hash_var.set(f'0x{hash_name(name):08X}' if name else '')
        except UnicodeEncodeError:
            self.hash_var.set('')

    def buttonbox(self):
        bar = ttk.Frame(self)
        key = 'duplicate_record_confirm' if self.duplicate else 'create_record_confirm'
        ttk.Button(bar, text=self.owner.t(key), command=self.ok).pack(side='left', padx=5)
        ttk.Button(bar, text=self.owner.t('cancel_record'), command=self.cancel).pack(side='left', padx=5)
        bar.pack(pady=(0, 10))
        self.bind('<Return>', self.ok)
        self.bind('<Escape>', self.cancel)

    def validate(self):
        try:
            if self.document is None:
                messagebox.showerror(self.owner.t('error_title'), self.owner.t('select_record_table'), parent=self)
                return False
            self.owner.project.validate_record_name(self.document, self.name_var.get())
        except ValueError as error:
            messagebox.showerror(self.owner.t('error_title'), self.owner.error_text(error), parent=self)
            return False
        self.result = self.document, self.texture_var.get(), self.name_var.get()
        return True


CURRENT_SELECTION = object()


class HistoryChange(list):
    def __init__(self, values, before_selection, after_selection):
        super().__init__(values)
        self.before_selection = before_selection
        self.after_selection = after_selection


class Editor(DropTk):
    def __init__(self, language='ru'):
        super().__init__()
        self.withdraw()
        if language not in TRANSLATIONS:
            raise ValueError(f'Unsupported interface language: {language}')
        self.language = language
        self._localized = []
        self._status_message = ('status_start', {})
        self.title(self.t('window_title'))
        self.minsize(1, 1)
        self.project = None
        self.image = None
        self.display_image = None
        self.image_path = None
        self.image_directory = None
        self.nto_folder = None
        self.records = []
        self.selected = None
        self.zoom = 2.0
        self.origin = 48
        self.drag = None
        self._field_drag = None
        self.history = []
        self.future = []
        self.entries = {}
        self._overlap_records = []
        self._overlap_context = None
        self.overlap_var = tk.StringVar()
        self.overlap_count = tk.StringVar()
        self.link_rects_var = tk.BooleanVar(value=False)
        self.compensate_uv_var = tk.BooleanVar(value=False)
        self.compensate_width_var = tk.BooleanVar(value=False)
        self.link_count = tk.StringVar()
        self.texture_var = tk.StringVar()
        self.texture_display_var = tk.StringVar()
        self.creator_atlas_var = tk.BooleanVar(value=False)
        self._view_image = None
        self._texture_keys = []
        self.texture_var.trace_add('write', self.refresh_texture_labels)
        self.filter_var = tk.StringVar()
        self.show_record_name = tk.BooleanVar(value=False)
        self.tree_columns = {name: tk.BooleanVar(value=name in ('u', 'v', 'width', 'height')) for name in TREE_COLUMN_LABELS}
        self.status = tk.StringVar(value=self.t('status_start'))
        self.details = tk.StringVar()
        self.bounds = tk.StringVar()
        self.background_mode = 'dark'
        self.background_var = tk.StringVar(value=self.t('background_dark'))
        self.language_var = tk.StringVar(value=LANGUAGE_NAMES[language])
        self.theme_mode = 'dark'
        self.theme_var = tk.StringVar(value=self.t('theme_dark'))
        self.alpha_var = tk.BooleanVar(value=True)
        self.overlays_var = tk.BooleanVar(value=True)
        self.snap_var = tk.BooleanVar(value=True)
        self.style = apply_theme(self, self.theme_mode)
        self._build()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Control-o>', lambda event: self._texture_editor.open() if self._texture_editor.active() else self.choose_folder())
        self.bind('<Control-s>', lambda event: self.save())
        self.bind('<Control-KeyPress>', self.history_shortcut)
        self.bind('<Escape>', self.clear_selection)
        self._file_drop = enable_file_drop(self, self.files_dropped)
        set_initial_window_geometry(self)
        self.deiconify()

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
        for column, key in (('#0', 'table_heading'), ('record', 'record_heading')) + tuple(TREE_COLUMN_LABELS.items()):
            self.tree.heading(column, text=self.t(key))
        self.preview_notebook.tab(self.atlas_page, text=self.t('atlas_tab'))
        self.background_box.configure(values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')])
        self.background_var.set(self.t('background_' + self.background_mode))
        self.theme_var.set(self.t('theme_' + self.theme_mode))
        self.paths.configure(text=f'{self.project.platform.upper()}: {self.project.root}' if self.project else self.t('no_folder'))
        for index, record in enumerate(self.records):
            if self.tree.exists(str(index)):
                self.tree.item(str(index), text=self.record_label(record))
        # Keep unapplied field input and the complete undo/redo history.
        pending = {name: entry.get() for name, entry in self.entries.items()}
        self.sync_fields()
        for name, entry in self.entries.items():
            entry.delete(0, 'end')
            entry.insert(0, pending[name])
        key, values = self._status_message
        self.status.set(self.t(key, **values))
        self.update_title()
        self.schedule_tree_layout()
        self.draw()
        self._compare_tab.relabel()
        self._texture_editor.relabel()
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is not None and preview.winfo_exists():
            preview.relabel()
        self.layout_record_actions()
        self.application_menu.relabel()

    def background_changed(self, event=None):
        self.background_mode = next(mode for mode in ('dark', 'light', 'checker') if self.t('background_' + mode) == self.background_var.get())
        self.prepare_image()
        self._compare_tab.draw()

    def theme_changed(self, event=None):
        self.theme_mode = next(mode for mode in ('light', 'dark') if self.t('theme_' + mode) == self.theme_var.get())
        self.table_tooltip.hide()
        self.style = apply_theme(self, self.theme_mode)
        self.panes.configure(background=self.palette['background'])
        self.right_panel.viewport.configure(background=self.palette['background'])
        self.canvas.configure(background=self.palette['canvas'])
        self.preview.configure(background=self.palette['field'])
        self.details_view.apply_theme()
        self.update_color_swatch()
        self._compare_tab.apply_theme()
        self._texture_editor.relabel()
        self.schedule_tree_layout()
        self.draw()
        self.application_menu.relabel()

    def _build(self):
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill='x')
        for label, action in [('folder_button', self.choose_folder), ('image_button', self.choose_image), ('save_button', self.save), ('undo_button', self.undo), ('redo_button', self.redo)]:
            ttk.Button(bar, textvariable=self.localized(label), command=action).pack(side='left', padx=3)
        paths = ttk.Frame(self, padding=(8, 0, 8, 6))
        paths.pack(fill='x')
        self.paths = ttk.Label(paths, text=self.t('no_folder'), anchor='w')
        self.paths.pack(fill='x')
        self.preview_notebook = ttk.Notebook(self)
        self.preview_notebook.pack(fill='both', expand=True, padx=8)
        self.atlas_page = ttk.Frame(self.preview_notebook)
        self.preview_notebook.add(self.atlas_page, text=self.t('atlas_tab'))
        top = ttk.Frame(self.atlas_page, padding=(0, 4, 0, 6))
        top.pack(fill='x')
        ttk.Label(top, textvariable=self.localized('texture_label')).pack(side='left')
        self.texture_box = ttk.Combobox(top, textvariable=self.texture_display_var, state='readonly', width=48)
        self.texture_box.pack(side='left', padx=6)
        self.texture_box.bind('<<ComboboxSelected>>', self.choose_texture)
        ttk.Label(top, textvariable=self.localized('filter_label')).pack(side='left')
        search = TextEntry(top, textvariable=self.filter_var, width=28)
        search.pack(side='left', padx=6)
        self.filter_var.trace_add('write', lambda *_: self.populate())
        panes = self.panes = tk.PanedWindow(self.atlas_page, orient='horizontal', background=self.palette['background'], borderwidth=0, sashwidth=7, sashrelief='flat', opaqueresize=True)
        panes.pack(fill='both', expand=True)
        left = ttk.Frame(panes, width=380)
        left.grid_propagate(False)
        center = ttk.Frame(panes)
        self.right_panel = ScrollPanel(panes)
        right = self.right_panel.body
        panes.add(left, minsize=0, width=380, stretch='never')
        panes.add(center, minsize=0, stretch='always')
        panes.add(self.right_panel, minsize=0, width=340, stretch='never')
        self.tree = ttk.Treeview(left, columns=('record', 'u', 'v', 'width', 'height', 'position_x', 'position_y', 'scale_x', 'scale_y', 'name'), displaycolumns=('u', 'v', 'width', 'height'), selectmode='browse', height=25, style='Menu.Treeview')
        self.tree.heading('#0', text=self.t('table_heading'), anchor='w')
        self.tree.column('#0', width=200, minwidth=1, stretch=False)
        self.tree.heading('record', text=self.t('record_heading'))
        self.tree.column('record', width=0, minwidth=0, stretch=False)
        for column, key in TREE_COLUMN_LABELS.items():
            self.tree.heading(column, text=self.t(key), anchor='center')
            self.tree.column(column, width=40, minwidth=1, stretch=False, anchor='e')
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind('<Configure>', self.schedule_tree_layout)
        self.tree.bind('<<ThemeChanged>>', self.schedule_tree_layout)
        self.tree.bind('<ButtonPress-1>', self.tree_header_press, add='+')
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind('<<TreeviewSelect>>', self.tree_selection)
        self.tree.bind('<Button-3>', self.tree_preview)
        self.tree.bind('<Insert>', lambda event: self.create_record())
        self.tree.bind('<Delete>', lambda event: self.delete_record())
        self.table_tooltip = TableTooltip(self.tree)
        viewbar = ttk.Frame(center)
        viewbar.grid(row=0, column=0, columnspan=2, sticky='ew')
        for label, action in [('−', lambda: self.set_zoom(self.zoom / 1.25)), ('+', lambda: self.set_zoom(self.zoom * 1.25)), ('1:1', lambda: self.set_zoom(1)), ('fit_button', self.fit)]:
            button = ttk.Button(viewbar, width=8, command=action)
            if label == 'fit_button':
                button.configure(textvariable=self.localized(label))
            else:
                button.configure(text=label)
            button.pack(side='left', padx=1)
        self.zoom_label = ttk.Label(viewbar, text='200%')
        self.zoom_label.pack(side='left', padx=6)
        ttk.Checkbutton(viewbar, textvariable=self.localized('all_frames'), variable=self.overlays_var, command=self.draw).pack(side='left')
        self.texture_dimensions = ttk.Label(viewbar)
        self.texture_dimensions.pack(side='left', padx=6)
        ttk.Checkbutton(viewbar, textvariable=self.localized('atlas_from_creator'), variable=self.creator_atlas_var, command=self.creator_atlas_changed).pack(side='left', padx=4)
        transfer = ttk.Button(viewbar, textvariable=self.localized('texture_editor_txt_to_table'), command=lambda: self._texture_editor.txt_to_table())
        transfer.pack(side='left', padx=4)
        self.canvas = tk.Canvas(center, background=self.palette['canvas'], highlightthickness=0, width=650, height=650, confine=False)
        self.canvas.grid(row=1, column=0, sticky='nsew')
        sx = ttk.Scrollbar(center, orient='horizontal', command=self.scroll_x)
        sy = ttk.Scrollbar(center, orient='vertical', command=self.scroll_y)
        sx.grid(row=2, column=0, sticky='ew')
        sy.grid(row=1, column=1, sticky='ns')
        self.canvas.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        center.rowconfigure(1, weight=1)
        center.columnconfigure(0, weight=1)
        self.canvas.bind('<Configure>', self.schedule_draw)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<ButtonPress-1>', self.pointer_down)
        self.canvas.bind('<Delete>', lambda event: self.delete_record())
        self.canvas.bind('<B1-Motion>', self.pointer_move)
        self.canvas.bind('<ButtonRelease-1>', self.pointer_up)
        self.canvas.bind('<Button-3>', self.overlap_menu)
        self.canvas.bind('<ButtonPress-2>', self.begin_pan)
        self.canvas.bind('<B2-Motion>', self.pan)
        self.canvas.bind('<Motion>', self.cursor)
        ttk.Label(right, textvariable=self.overlap_count).pack(anchor='w', pady=(4, 2))
        self.overlap_box = ttk.Combobox(right, textvariable=self.overlap_var, state='disabled', width=28, height=16)
        self.overlap_box.pack(fill='x', pady=(0, 6))
        self.overlap_box.bind('<<ComboboxSelected>>', self.overlap_choice_changed)
        ttk.Checkbutton(right, textvariable=self.localized('linked_rects'), variable=self.link_rects_var, command=self.sync_fields, style='Link.Toolbutton').pack(fill='x', pady=(0, 3))
        ttk.Label(right, textvariable=self.link_count).pack(anchor='w', pady=(0, 6))
        self.refresh_overlap_choices()
        record_actions = self.record_actions = ttk.Frame(right)
        record_actions.pack(fill='x', pady=(0, 6))
        self.record_action_buttons = []
        self._record_action_columns = None
        self._delete_tip_job = None
        self._delete_tip = None
        for column, (label, action) in enumerate([('create_record_button', self.create_record), ('duplicate_record_button', lambda: self.create_record(duplicate=True)), ('delete_record_button', self.delete_record)]):
            button = ttk.Button(record_actions, textvariable=self.localized(label), command=action)
            button.grid(row=0, column=column, sticky='ew', padx=(0, 3), pady=(0, 3))
            self.record_action_buttons.append(button)
            if label == 'delete_record_button':
                self.delete_button = button
                button.bind('<Enter>', self.queue_delete_tip, add='+')
                for sequence in ('<Leave>', '<ButtonPress>', '<Configure>', '<Destroy>'):
                    button.bind(sequence, self.hide_delete_tip, add='+')
        record_actions.bind('<Configure>', self.layout_record_actions)
        record_actions.bind('<<ThemeChanged>>', self.layout_record_actions)
        ttk.Label(right, textvariable=self.localized('selected_record'), font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=4)
        self.details_view = LinkedText(right, self)
        self.details_view.pack(fill='x')
        self._details_trace = self.details.trace_add('write', self.update_record_details)
        compensation = ttk.Frame(right)
        compensation.pack(fill='x', pady=(4, 0))
        ttk.Checkbutton(compensation, textvariable=self.localized('compensate_uv'), variable=self.compensate_uv_var, style='Link.Toolbutton').pack(side='left')
        ttk.Checkbutton(compensation, textvariable=self.localized('compensate_width'), variable=self.compensate_width_var, style='Link.Toolbutton').pack(side='left', padx=(0, 4))
        form = ttk.Frame(right)
        form.pack(fill='x', pady=6)
        form.columnconfigure(0, weight=1, uniform='properties')
        form.columnconfigure(1, weight=1, uniform='properties')
        crops = ttk.Frame(form)
        crops.grid(row=0, column=0, columnspan=2, sticky='ew')
        crops.columnconfigure(0, weight=1, uniform='crop_fields')
        crops.columnconfigure(1, weight=1, uniform='crop_fields')
        for row, (name, label) in enumerate(FIELD_LABELS.items()):
            cell = ttk.Frame(crops if row < 4 else form)
            cell.grid(row=row // 2 if row < 4 else (row-4) // 2+1, column=row % 2, sticky='ew', padx=3, pady=3)
            ttk.Label(cell, textvariable=self.localized(label), width=1).pack(fill='x')
            step = 0.01 if name.startswith('scale_') else 1.0
            entry = DragNumber(cell, width=8, step=step, begin=lambda field=name: self.begin_field_drag(field), change=self.change_field_drag, finish=self.finish_field_drag, cancel=self.cancel_field_drag, undo=self.undo, redo=self.redo)
            entry.pack(fill='x')
            entry.bind('<Return>', lambda event: self.apply_fields())
            self.entries[name] = entry
        self.caption_form = ttk.Frame(right)
        self.caption_entries = {}
        for row, name in enumerate(CAPTION_FIELDS):
            cell = ttk.Frame(self.caption_form)
            cell.grid(row=row // 2, column=row % 2, sticky='ew', padx=3, pady=3)
            self.caption_form.columnconfigure(row % 2, weight=1)
            ttk.Label(cell, textvariable=self.localized('caption_' + name)).pack(fill='x')
            entry = DragNumber(cell, width=8, step=1 if name in ('atlas_strip', 'bottom_margin') else 0.1, begin=lambda field=name: self.begin_field_drag(field), change=self.change_field_drag, finish=self.finish_field_drag, cancel=self.cancel_field_drag, undo=self.undo, redo=self.redo)
            entry.pack(fill='x')
            entry.bind('<Return>', lambda event: self.apply_fields())
            self.caption_entries[name] = entry
        color_bar = ttk.Frame(right)
        color_bar.pack(fill='x', pady=3)
        self.color_swatch = tk.Label(color_bar, width=3, relief='solid', borderwidth=1, cursor='hand2')
        self.color_swatch.pack(side='left', padx=(0, 6), fill='y')
        self.color_swatch.bind('<Button-1>', lambda event: self.choose_record_color())
        self.color_picker = ttk.Button(color_bar, textvariable=self.localized('choose_record_color'), command=self.choose_record_color, state='disabled')
        self.color_picker.pack(side='left', fill='x', expand=True)
        self.update_color_swatch()
        ttk.Label(right, textvariable=self.localized('record_color_hint'), wraplength=265).pack(fill='x', pady=(0, 4))
        ttk.Button(right, textvariable=self.localized('reset_button'), command=self.reset_record).pack(fill='x', pady=3)
        ttk.Label(right, textvariable=self.bounds, wraplength=265).pack(fill='x', pady=6)
        ttk.Separator(right).pack(fill='x', pady=6)
        ttk.Label(right, textvariable=self.localized('record_preview')).pack(anchor='w')
        self.preview = tk.Label(right, background=self.palette['field'])
        self.preview.pack(fill='x', pady=8)
        self.background_box = ttk.Combobox(right, values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')], textvariable=self.background_var, state='readonly')
        bg = self.background_box
        bg.pack(fill='x', pady=4)
        bg.bind('<<ComboboxSelected>>', self.background_changed)
        ttk.Checkbutton(right, textvariable=self.localized('ps2_alpha'), variable=self.alpha_var, command=self.prepare_image).pack(anchor='w')
        ttk.Checkbutton(right, textvariable=self.localized('snap'), variable=self.snap_var).pack(anchor='w', pady=4)
        self.right_panel.bind_wheel()
        from menu_preview import MenuPreview
        MenuPreview(self, docked=True)
        self.preview_notebook.select(self.atlas_page)
        from compare_ui import CompareTab
        self._compare_tab = CompareTab(self)
        from texture_editor import TextureEditor
        self._texture_editor = TextureEditor(self)
        ttk.Label(self, textvariable=self.status, anchor='w', padding=6).pack(fill='x')
        self.application_menu = ApplicationMenu(self)

    def queue_delete_tip(self, event=None):
        self.hide_delete_tip()
        self._delete_tip_job = self.after(400, self.show_delete_tip)

    def show_delete_tip(self):
        self._delete_tip_job = None
        colors = self.palette
        window = self._delete_tip = tk.Toplevel(self)
        window.overrideredirect(True)
        window.attributes('-topmost', True)
        tk.Label(window, text=self.t('delete_record_hint'), background=colors['surface'], foreground=colors['text'], relief='solid', borderwidth=1, padx=8, pady=5, justify='left', wraplength=min(420, self.winfo_screenwidth() - 24)).pack()
        window.update_idletasks()
        x = self.delete_button.winfo_rootx()
        y = self.delete_button.winfo_rooty() + self.delete_button.winfo_height() + 4
        x = max(0, min(x, self.winfo_screenwidth() - window.winfo_reqwidth() - 8))
        y = max(0, min(y, self.winfo_screenheight() - window.winfo_reqheight() - 8))
        window.geometry(f'+{x}+{y}')

    def hide_delete_tip(self, event=None):
        if self._delete_tip_job is not None:
            self.after_cancel(self._delete_tip_job)
            self._delete_tip_job = None
        if self._delete_tip is not None:
            self._delete_tip.destroy()
            self._delete_tip = None

    def layout_record_actions(self, event=None):
        buttons = self.record_action_buttons
        available = max(1, self.record_actions.winfo_width())
        widths = [button.winfo_reqwidth() + 3 for button in buttons]
        columns = len(buttons)
        while columns > 1:
            required = sum(max(widths[column::columns]) for column in range(columns))
            if required <= available:
                break
            columns -= 1
        if columns == self._record_action_columns:
            return
        self._record_action_columns = columns
        for index, button in enumerate(buttons):
            button.grid_configure(row=index // columns, column=index % columns)

    def report_error(self, error):
        messagebox.showerror(self.t('error_title'), self.error_text(error), parent=self)

    def confirm_discard(self):
        if self.project and self.project.dirty_documents:
            return messagebox.askyesno(self.t('unsaved_title'), self.t('discard_prompt'), parent=self)
        return True

    def update_record_details(self, *_):
        links = []
        if self.selected:
            record = self.selected
            table = record.table
            links.append((table, lambda table=table: self.open_table_preview(table)))
        self.details_view.set_content(self.details.get(), links)

    def open_table_preview(self, table, record=None):
        if not self.project:
            return
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is None:
            from menu_preview import MenuPreview
            preview = MenuPreview(self, table, docked=True)
        preview.refresh(table)
        if record is not None and preview.list.exists(str(record.index)):
            preview.list.selection_set(str(record.index))
            preview.list.see(str(record.index))
        if preview.docked:
            self.preview_notebook.select(preview)
        else:
            preview.window.deiconify()
            preview.window.lift()
            preview.window.focus_force()

    def tree_preview(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return 'break'
        self.tree.selection_set(item)
        self.tree.focus(item)
        if item.startswith('table:'):
            self.open_table_preview(item[len('table:'):])
        elif item.isdigit():
            record = self.records[int(item)]
            self.select_record(record)
            self.draw()
            self.open_table_preview(record.table, record)
        return 'break'

    def open_png_atlas(self, path):
        self.load_image(path)
        self.preview_notebook.select(self.atlas_page)
        self.deiconify()
        self.lift()
        self.focus_force()

    def show_menu_preview(self):
        if not self.project:
            messagebox.showinfo(self.t('menu_preview_title'), self.t('no_folder'), parent=self)
            return
        from menu_preview import MenuPreview
        existing = getattr(self, '_menu_preview_instance', None)
        if existing is not None and existing.winfo_exists():
            if existing.docked:
                self.preview_notebook.select(existing)
            else:
                existing.window.deiconify()
                existing.window.lift()
            return
        table = self.selected.table if self.selected else None
        focus = self.tree.focus()
        if not table and focus.startswith('table:'):
            table = focus[len('table:'):]
        if not table and self.records:
            table = self.records[0].table
        MenuPreview(self, table, docked=True)

    def choose_folder(self):
        folder = filedialog.askdirectory(title=self.t('choose_folder_title'), parent=self)
        if folder:
            self.load_project(Path(folder))

    def load_project(self, folder, elf=None, loader=None):
        if not self.confirm_discard():
            return
        folder = Path(folder)
        native = folder.suffix.casefold() == '.bin' if folder.is_file() else (folder / 'spritemenu_parts').is_dir() or any(folder.glob('*.bin'))
        if native and elf is None:
            source = filedialog.askopenfilename(title=self.t('ps3_source'), filetypes=[('ELF / SELF', '*.elf *.self'), ('All files', '*')], parent=self)
            if not source:
                return
            elf = Path(source)
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            project = Project(folder, elf=elf, loader=loader)
            previous_platform = self.project.platform if self.project else None
            self.project = project
            if previous_platform is not None and previous_platform != project.platform:
                self.image = self.display_image = self.image_path = None
                self.image_directory = None
                self.update_title()
            self.history.clear()
            self.future.clear()
            self.selected = None
            self.refresh_texture_labels()
            texture = self.match_texture(self.image_path)
            self.texture_var.set(texture or project.textures[0])
            source = f' | {project.source_elf}' if project.source_elf else ''
            self.paths.configure(text=f'{project.platform.upper()}: {project.root}{source}')
            for button in self.record_action_buttons:
                button.configure(state='disabled' if project.platform == 'ps3' else 'normal')
            if project.platform == 'ps3' and self.image is None:
                self.alpha_var.set(True)
            self.populate()
            if project.platform == 'ps3' and self.image_directory is not None and self.image is None:
                self.texture_changed()
            preview = getattr(self, '_menu_preview_instance', None)
            if preview is not None:
                preview.ps2_alpha.set(self.alpha_var.get())
                preview.enabled.clear()
                preview.dynamic_values.clear()
                preview.highlighted_record = None
                preview._selection_table = None
                if previous_platform is not None and previous_platform != project.platform:
                    preview.folder = None
                    preview._follow_image_folder = True
                preview.refresh()
            self.set_status('status_loaded', tables=len(project.documents), records=len(project.records), texture=self.texture_var.get())
            self._compare_tab.schedule_editor_refresh()
            self.application_menu.relabel()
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
        if len(paths) != 1 or Path(paths[0]).suffix.casefold() not in ('.png', '.dds', '.ctxr'):
            messagebox.showerror(self.t('error_title'), self.t('error_drop_png'), parent=self)
            return
        self.cancel_drag()
        self.load_image(Path(paths[0]))

    def choose_resources(self):
        path = filedialog.askdirectory(title=self.t('resources_folder'), parent=self)
        if path:
            self.set_resource_folder(Path(path))

    def set_resource_folder(self, path):
        resource_catalog.cache_clear()
        self.image_directory = Path(path).resolve()
        self.image = self.display_image = self.image_path = None
        if self.project:
            self.texture_changed()
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is not None:
            preview.folder = self.image_directory
            preview._follow_image_folder = True
            preview.refresh()

    def choose_image(self):
        name = filedialog.askopenfilename(title=self.t('choose_image_title'), filetypes=[('PNG / DDS / CTXR', '*.png *.dds *.ctxr')], parent=self)
        if name:
            self.load_image(Path(name))

    def load_image(self, path):
        try:
            logical = self.match_texture(Path(path))
            native = bool(self.project and self.project.platform == 'ps3')
            image = load_texture(path, logical_path=logical, ps3=native, resource_folder=self.image_directory, context=self.project.context if native else None, nto_folder=self.nto_folder)
            self.image_path = Path(path)
            self.image_directory = (self.image_directory or resource_root(path)) if native else self.image_path.parent
            self.image = image
            alpha_max = image.getchannel('A').getextrema()[1]
            self.alpha_var.set(bool(image.info.get('ps3_raw_alpha')) or 0 < alpha_max <= 128)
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

    def refresh_texture_labels(self, *_):
        self._texture_keys = list(self.project.textures) if self.project else []
        native = self.project and self.project.platform == 'ps3'
        paths = texture_index(self.image_directory, 'ps3') if native and self.image_directory else {}
        labels = []
        for name in self._texture_keys:
            if not native:
                labels.append(name)
                continue
            if self.image_path and self.image_path.stem.casefold() == Path(name).stem.casefold():
                candidates = [self.image_path]
            else:
                candidates = paths.get(Path(name).stem.casefold(), [])
            if len(candidates) == 1:
                path = candidates[0]
                root = resource_root(self.image_directory or path)
                labels.append(path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path))
            else:
                key = 'texture_file_ambiguous' if candidates else 'texture_file_missing'
                labels.append(self.t(key, name=Path(name).stem))
        current = self.texture_var.get()
        index = self._texture_keys.index(current) if current in self._texture_keys else -1
        self.texture_display_var.set(labels[index] if index >= 0 else '')
        if hasattr(self, 'texture_box'):
            self.texture_box.configure(values=labels)
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is not None and preview.winfo_exists():
            preview.texture_box.configure(values=labels)

    def choose_texture(self, event):
        index = event.widget.current()
        if 0 <= index < len(self._texture_keys):
            self.texture_var.set(self._texture_keys[index])
            self.texture_changed()

    def texture_changed(self, event=None):
        self.selected = None
        self.populate()
        stem = Path(self.texture_var.get()).stem
        if self.image_path and self.image_path.stem.casefold() == stem.casefold():
            return
        if self.image_directory is None:
            return
        native = self.project and self.project.platform == 'ps3'
        if native:
            candidates = texture_index(self.image_directory, 'ps3').get(stem.casefold(), [])
            sibling = candidates[0] if len(candidates) == 1 else None
        else:
            suffixes = ('.png', '.dds', '.ctxr')
            sibling = next((self.image_directory / (stem + suffix) for suffix in suffixes if (self.image_directory / (stem + suffix)).is_file()), None)
        if sibling is not None:
            self.load_image(sibling)
        else:
            self.image = None
            self.display_image = None
            self.image_path = None
            self.update_title()
            self.draw()
            self.set_status('status_need_png')

    def update_tree_view(self):
        columns = [column for column, variable in self.tree_columns.items() if variable.get()]
        self.tree.configure(displaycolumns=columns)
        for index, record in enumerate(self.records):
            if self.tree.exists(str(index)):
                self.tree.item(str(index), text=self.record_label(record))
        self.table_tooltip.hide()
        self._tree_metrics = None
        self.schedule_tree_layout()

    def record_label(self, record):
        label = self.t('record_text', mark='*' if record.dirty else '', index=record.index)
        return label + (' · ' + record.name if self.show_record_name.get() and record.name else '')

    def populate(self):
        self.drag = None
        context = id(self.project), self.texture_var.get(), self.filter_var.get()
        preserve_view = getattr(self, '_tree_context', None) == context
        self._tree_context = context
        self._tree_metrics = None
        xview, yview = self.tree.xview(), self.tree.yview()
        closed = {item for item in self.tree.get_children() if not self.tree.item(item, 'open')} if preserve_view else set()
        self.tree.delete(*self.tree.get_children())
        self.records = self.project.for_texture(self.texture_var.get()) if self.project else []
        query = self.filter_var.get().casefold()
        for index, record in enumerate(self.records):
            if query not in record.table.casefold():
                continue
            group = 'table:' + record.table
            if not self.tree.exists(group):
                self.tree.insert('', 'end', iid=group, text=record.table, open=group not in closed)
            coordinates = tuple(f'{value:g}' for value in record.rect)
            coordinates += tuple(format_field(record.value(name)) for name in ('position_x', 'position_y', 'scale_x', 'scale_y'))
            self.tree.insert(group, 'end', iid=str(index), text=self.record_label(record), values=(record.index,) + coordinates + (record.name,))
        if self.project:
            populated = {record.document.path for record in self.project.records}
            for document in self.project.documents:
                if document.path not in populated and query in document.path.stem.casefold():
                    self.tree.insert('', 'end', iid='table:' + document.path.stem, text=document.path.stem, open=True)
        if self.selected in self.records:
            index = str(self.records.index(self.selected))
            if self.tree.exists(index):
                self.tree.selection_set(index)
        else:
            self.selected = None
        if preserve_view:
            self.tree.xview_moveto(xview[0])
            self.tree.yview_moveto(yview[0])
        else:
            self.tree.xview_moveto(0)
            self.tree.yview_moveto(0)
        self.schedule_tree_layout()
        self.sync_fields()
        self.draw()

    def tree_header_press(self, event):
        # Column widths follow the pane. Do not let a header separator drag
        # push the numeric columns out of the visible area.
        if self.tree.identify_region(event.x, event.y) == 'separator':
            return 'break'

    def schedule_tree_layout(self, event=None):
        if getattr(self, '_tree_layout_job', None) is None:
            self._tree_layout_job = self.after(30, self.layout_tree_columns)

    def layout_tree_columns(self):
        self._tree_layout_job = None
        available = max(1, self.tree.winfo_width() - 2)
        font_spec = self.style.lookup('Menu.Treeview', 'font') or ('Segoe UI', 10)
        metrics_key = (str(font_spec), float(self.tk.call('tk', 'scaling')))
        if getattr(self, '_tree_font_key', None) != metrics_key:
            self._tree_font = tkfont.Font(root=self, font=font_spec)
            self._tree_font_key = metrics_key
        font = self._tree_font
        pad = max(4, round(font.measure('0') * 0.7))
        rowheight = font.metrics('linespace') + 2 * pad
        if getattr(self, '_tree_rowheight', None) != rowheight:
            self.style.configure('Menu.Treeview', rowheight=rowheight)
            self._tree_rowheight = rowheight
        columns = tuple(self.tree.cget('displaycolumns'))
        headings = tuple(str(self.tree.heading(column, 'text')) for column in columns)
        cached = getattr(self, '_tree_metrics', None)
        if cached is not None and cached[:2] == (metrics_key, headings):
            preferred = cached[2]
        else:
            preferred = []
            for column, heading in zip(columns, headings):
                texts = {heading, '000'}
                for group in self.tree.get_children():
                    texts.update(self.tree.set(item, column) for item in self.tree.get_children(group))
                preferred.append(max(font.measure(text) for text in texts) + 2 * pad)
            self._tree_metrics = metrics_key, headings, preferred
        # Keep all numeric columns on screen even when the pane is narrow.
        # Long table names use the existing full-name tooltip.
        budget = max(len(columns), min(sum(preferred), int(available * 0.66)))
        ratio = min(1.0, budget / max(1, sum(preferred)))
        widths = [max(1, int(width * ratio)) for width in preferred]
        name_width = max(1, available - sum(widths))
        for column, width in [('#0', name_width)] + list(zip(columns, widths)):
            if self.tree.column(column, 'width') != width:
                self.tree.column(column, width=width)
        self.tree.xview_moveto(0)

    def tree_selection(self, event=None):
        items = self.tree.selection()
        if items and items[0].isdigit():
            self.selected = self.records[int(items[0])]
            self.sync_fields()
            self.draw()
        elif items and items[0].startswith('table:'):
            self.selected = None
            self.sync_fields()
            self.draw()

    def select_record(self, record):
        self.selected = record
        index = str(self.records.index(record))
        if self.tree.exists(index):
            self.tree.selection_set(index)
            self.tree.see(index)
        self.sync_fields()

    def update_color_swatch(self):
        if self.selected is None or isinstance(self.selected, CaptionRecord):
            self.color_swatch.configure(background=self.palette['field'])
            self.color_picker.configure(state='disabled')
            return
        channels = [min(255, max(0, round(self.selected.value(name) * 255 / 128))) for name in ('red', 'green', 'blue')]
        self.color_swatch.configure(background='#' + ''.join(f'{channel:02x}' for channel in channels))
        self.color_picker.configure(state='normal')

    def choose_record_color(self):
        if self.selected is None or isinstance(self.selected, CaptionRecord):
            return
        color, _ = colorchooser.askcolor(color=self.color_swatch.cget('background'), parent=self, title=self.t('choose_record_color'))
        if color is None:
            return
        values = {name: round(channel * 128 / 255) for name, channel in zip(('red', 'green', 'blue'), color)}
        group = self.create_edit(self.selected)
        group.update(values)
        self.remember_changes(group.before)
        self.changed()

    def sync_fields(self):
        self.refresh_overlap_choices()
        count = len(self.matching_records(self.selected)) if self.selected else 0
        self.link_count.set(self.t('linked_count', count=count))
        record = self.selected
        caption = isinstance(record, CaptionRecord)
        for name, entry in self.entries.items():
            entry.configure(state='normal')
            entry.set_value(format_field(record.value(name)) if record else '')
            entry.configure(state='readonly' if caption else 'normal')
        if caption:
            self.caption_form.pack(fill='x', pady=6, before=self.color_swatch.master)
            for name, entry in self.caption_entries.items():
                entry.set_value(format_field(record.value(name)))
        else:
            self.caption_form.pack_forget()
        self.update_color_swatch()
        if not record:
            self.details.set(self.t('select_record_hint'))
            self.bounds.set('')
            self.preview.configure(image='')
            return
        self.details.set(self.t('record_details_bin' if record.document.platform == 'ps3' else 'record_details', table=record.table, index=record.index, offset=record.offset, texture_hash=record.texture_hash, fragment_hash=record.fragment_hash, name=record.name or '—'))
        u, v, w, h = record.rect
        text = self.t('crop_details', end_x=u + w, end_y=v + h, screen_width=w * record.value('scale_x'), screen_height=h * record.value('scale_y'))
        logical = self.image.info.get('logical_size', self.image.size) if self.image and self.project.platform == 'ps3' else self.image.size if self.image else (0, 0)
        if self.image and (min(u, v) < 0 or u + w > logical[0] or v + h > logical[1]):
            text += self.t('outside_png')
        self.bounds.set(text)
        self.draw_preview()

    def draw_preview(self):
        if not self.selected or self._view_image is None:
            self.preview.configure(image='')
            return
        from menu_preview import compose_record_preview
        piece = compose_record_preview(self.selected, self._view_image, self.alpha_var.get())
        if piece is None:
            self.preview.configure(image='')
            return
        piece = Image.alpha_composite(background(piece.size, self.background_mode), piece)
        ratio = min(4, 260 / piece.width, 110 / piece.height)
        piece = piece.resize((max(1, round(piece.width * ratio)), max(1, round(piece.height * ratio))), Image.Resampling.NEAREST)
        self.preview_photo = ImageTk.PhotoImage(piece)
        self.preview.configure(image=self.preview_photo)

    def matching_records(self, record):
        if not record or not self.project:
            return []
        return [item for item in self.project.for_texture(record.texture) if item.rect == record.rect]

    def record_document(self):
        if not self.project:
            return None
        focus = self.tree.focus()
        if focus.startswith('table:'):
            return next((document for document in self.project.documents if document.path.stem == focus[len('table:'):]), None)
        return self.selected.document if self.selected else None

    def create_record(self, duplicate=False):
        if isinstance(self.selected, CaptionRecord):
            return
        if self.project and self.project.platform == 'ps3':
            return
        self.finish_field_drag()
        self.pointer_up()
        if self.project is None or (duplicate and self.selected is None):
            return
        document = self.selected.document if duplicate else self.record_document()
        template = self.selected if duplicate else None
        texture = template.texture if template else self.texture_var.get()
        dialog = RecordDialog(self, document, texture, duplicate, template.name if template else '')
        if dialog.result is None:
            return
        document, texture, name = dialog.result
        before = document.state()
        selection_before = self.record_selection()
        try:
            created = self.project.create_record(document, texture, name, template)
            self.selected = created
            self.remember(document, before, selection_before)
            self.texture_var.set(created.texture)
            self.structure_changed([document])
            self.select_record(created)
        except Exception as error:
            self.report_error(error)

    def delete_record(self):
        if self.project and self.project.platform == 'ps3':
            return
        self.finish_field_drag()
        self.pointer_up()
        if self.selected is None:
            return
        record = self.selected
        document = record.document
        before = document.state()
        selection_before = self.record_selection()
        self.refresh_overlap_choices()
        overlaps = list(self._overlap_records)
        position = next((index for index, item in enumerate(overlaps) if item is record), None)
        remaining_keys = []
        if position is not None:
            for item in overlaps:
                if item is record:
                    continue
                index = item.index - (item.document is document and item.index > record.index)
                remaining_keys.append((item.document.path, index))
        try:
            records = self.project.delete_record(record)
            current = {(item.document.path, item.index): item for item in self.project.records}
            overlaps = [current[key] for key in remaining_keys if key in current]
            if overlaps:
                self.selected = overlaps[position % len(overlaps)]
            else:
                self.selected = records[min(record.index - 1, len(records) - 1)] if records else None
            self.remember(document, before, selection_before)
            self.structure_changed([document])
            self.set_overlap_records(overlaps)
            if overlaps:
                self.select_record(self.selected)
            elif self.selected is None:
                item = 'table:' + document.path.stem
                if self.tree.exists(item):
                    self.tree.selection_set(item)
                    self.tree.focus(item)
        except Exception as error:
            self.report_error(error)

    def structure_changed(self, documents):
        self.set_overlap_records([])
        self.refresh_texture_labels()
        self.changed()
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is not None and preview.winfo_exists():
            changed_tables = {document.path.stem for document in documents}
            preview.enabled = {key: value for key, value in preview.enabled.items() if key[0] not in changed_tables}
            preview.dynamic_values = {key: value for key, value in preview.dynamic_values.items() if key[0] not in changed_tables}
            preview.refresh(preview.table.get())

    def record_selection(self):
        return (self.selected.document, self.selected.index) if self.selected else None

    def restore_history(self, changes, after=False):
        selected = changes.after_selection if after else changes.before_selection
        structural = []
        for document, before, current in changes:
            previous_data = document.data
            document.restore(current if after else before)
            if previous_data != document.data:
                self.project.reload_document(document)
                structural.append(document)
        if selected:
            document, index = selected
            records = [record for record in self.project.records if record.document is document]
            self.selected = records[min(index - 1, len(records) - 1)] if records else None
            if self.selected:
                self.texture_var.set(self.selected.texture)
        else:
            self.selected = None
        if structural:
            self.structure_changed(structural)
        else:
            self.changed()

    def create_edit(self, record):
        records = self.matching_records(record) if self.link_rects_var.get() else [record]
        caption = isinstance(record, CaptionRecord)
        return EditGroup(record, records, compensate_uv=not caption and self.compensate_uv_var.get(), compensate_width=not caption and self.compensate_width_var.get())

    def remember(self, document, before, selection_before=CURRENT_SELECTION):
        self.remember_changes([(document, before)], selection_before)

    def remember_changes(self, snapshots, selection_before=CURRENT_SELECTION):
        changes = []
        for document, before in snapshots:
            if isinstance(before, dict):
                before = document.working, before
            after = document.state()
            if before != after:
                changes.append((document, before, after))
        if changes:
            selection_after = self.record_selection()
            if selection_before is CURRENT_SELECTION:
                selection_before = selection_after
            self.history.append(HistoryChange(changes, selection_before, selection_after))
            self.history = self.history[-200:]
            self.future.clear()

    def begin_field_drag(self, name):
        if self.selected is None or isinstance(self.selected, CaptionRecord) and name not in CAPTION_FIELDS:
            return False
        self.cancel_drag()
        self._field_drag = self.selected, name, self.create_edit(self.selected)
        return True

    def change_field_drag(self, value):
        if self._field_drag is None:
            return False
        record, name, group = self._field_drag
        try:
            group.update({name: value})
        except (ValueError, OverflowError) as error:
            self.after_idle(self.report_error, error)
            return False
        self.sync_fields()
        self.schedule_draw()
        self.refresh_menu_preview()
        return True

    def finish_field_drag(self):
        if self._field_drag is None:
            return
        record, name, group = self._field_drag
        self._field_drag = None
        self.remember_changes(group.before)
        self.changed()
        self.canvas.focus_set()

    def cancel_field_drag(self):
        if self._field_drag is None:
            return
        record, name, group = self._field_drag
        self._field_drag = None
        group.restore()
        self.sync_fields()
        self.draw()
        self.refresh_menu_preview()

    def apply_fields(self):
        if not self.selected:
            return
        try:
            try:
                entries = self.caption_entries if isinstance(self.selected, CaptionRecord) else self.entries
                values = {name: float(entry.get()) for name, entry in entries.items()}
            except ValueError:
                messagebox.showerror(self.t('error_title'), self.t('error_number'), parent=self)
                return
            values = {name: value for name, value in values.items() if struct.pack('<f', value) != struct.pack('<f', self.selected.value(name))}
            if not values:
                return
            group = self.create_edit(self.selected)
            group.update(values)
            self.remember_changes(group.before)
            self.changed()
        except (ValueError, OverflowError) as error:
            self.report_error(error)

    def refresh_menu_preview(self):
        texture_editor = getattr(self, '_texture_editor', None)
        if texture_editor is not None:
            texture_editor.sync_frames()
        comparison = getattr(self, '_compare_tab', None)
        if comparison is not None:
            comparison.schedule_editor_refresh()
        preview = getattr(self, '_menu_preview_instance', None)
        if preview is not None and preview.winfo_exists():
            preview.schedule_render()

    def changed(self):
        self.populate()
        self.refresh_menu_preview()
        count = len(self.project.dirty_documents) if self.project else 0
        self.set_status('status_changed', count=count)

    def reset_record(self):
        if not self.selected:
            return
        group = self.create_edit(self.selected)
        group.reset()
        self.remember_changes(group.before)
        self.changed()

    def history_shortcut(self, event):
        key = event.keysym.lower()
        windows = self.tk.call('tk', 'windowingsystem') == 'win32'
        if key == 'z' or (windows and event.keycode == 90):
            return self.redo(event) if event.state & 1 else self.undo(event)
        if key == 'y' or (windows and event.keycode == 89):
            return self.redo(event)

    def undo(self, event=None):
        if self._texture_editor.active():
            return self._texture_editor.undo(event)
        if event and isinstance(self.focus_get(), ttk.Entry) and not isinstance(self.focus_get(), DragNumber):
            return
        self.cancel_drag()
        if self.history:
            changes = self.history.pop()
            self.future.append(changes)
            self.restore_history(changes)
        return 'break'

    def redo(self, event=None):
        if self._texture_editor.active():
            return self._texture_editor.redo(event)
        if event and isinstance(self.focus_get(), ttk.Entry) and not isinstance(self.focus_get(), DragNumber):
            return
        if self.future:
            changes = self.future.pop()
            self.history.append(changes)
            self.restore_history(changes, after=True)
        return 'break'

    def save(self):
        if self._texture_editor.active():
            return self._texture_editor.save_txt()
        self.finish_field_drag()
        self.pointer_up()
        if not self.project:
            return
        try:
            count = self.project.save()
            self.history.clear()
            self.future.clear()
            self.populate()
            self.set_status('status_saved', count=count)
            self._compare_tab.schedule_editor_refresh()
        except Exception as error:
            self.report_error(error)

    def save_copies(self):
        self.finish_field_drag()
        self.pointer_up()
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

    def creator_atlas_changed(self):
        editor = getattr(self, '_texture_editor', None)
        if self.creator_atlas_var.get() and editor is not None:
            editor.render()
        self.prepare_image()

    def prepare_image(self):
        image = self.image
        editor = getattr(self, '_texture_editor', None)
        if self.creator_atlas_var.get() and editor is not None:
            name = self.texture_var.get() or (self.image_path.stem if self.image_path else '')
            generated = editor.preview_texture(name)
            if generated is not None:
                image = generated
        self._view_image = image
        if image is not None:
            display = image.copy()
            if self.alpha_var.get() and not image.info.get('alpha_normalized'):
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

    def begin_pan(self, event):
        popup = getattr(self, '_overlap_popup', None)
        if popup is not None and popup.winfo_exists():
            popup.destroy()
        x = event.x_root - self.canvas.winfo_rootx()
        y = event.y_root - self.canvas.winfo_rooty()
        self.canvas.focus_set()
        self.canvas.scan_mark(x, y)
        return 'break'

    def pan(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.draw()

    def fit(self):
        image = self._view_image
        if image is None:
            return
        self.update_idletasks()
        self.zoom = max(0.05, min((self.canvas.winfo_width() - 96) / image.width, (self.canvas.winfo_height() - 96) / image.height))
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

    def atlas_scale(self):
        image = self._view_image
        if image is not None and self.project and self.project.platform == 'ps3':
            width, height = image.info.get('logical_size', image.size)
            return image.width / width, image.height / height
        return 1.0, 1.0

    def canvas_rect(self, record):
        u, v, w, h = record.rect
        tx, ty = self.atlas_scale()
        return (self.origin + u * self.zoom * tx, self.origin + v * self.zoom * ty, self.origin + (u + w) * self.zoom * tx, self.origin + (v + h) * self.zoom * ty)

    def schedule_draw(self, event=None):
        if getattr(self, '_draw_job', None) is None:
            self._draw_job = self.after(30, self.flush_draw)

    def flush_draw(self):
        self._draw_job = None
        self.draw()

    def draw_atlas(self, image):
        o, z = self.origin, self.zoom
        scaled_width = max(1, round(image.width * z))
        scaled_height = max(1, round(image.height * z))
        if scaled_width * scaled_height <= 4_000_000:
            # Keep a reusable image for ordinary atlas sizes. Resizing the
            # application then needs no Pillow resize or PhotoImage upload.
            key = (id(image), scaled_width, scaled_height, 'full')
            box = None
            x, y = o, o
            size = scaled_width, scaled_height
        else:
            left = max(0, math.floor((self.canvas.canvasx(0) - o) / z))
            top = max(0, math.floor((self.canvas.canvasy(0) - o) / z))
            right = min(image.width, math.ceil((self.canvas.canvasx(self.canvas.winfo_width()) - o) / z))
            bottom = min(image.height, math.ceil((self.canvas.canvasy(self.canvas.winfo_height()) - o) / z))
            if right <= left or bottom <= top:
                self.canvas.itemconfigure('atlas', state='hidden')
                return
            box = left, top, right, bottom
            size = max(1, round((right - left) * z)), max(1, round((bottom - top) * z))
            key = (id(image), z, box)
            x, y = o + left * z, o + top * z
        if key != getattr(self, '_atlas_key', None):
            piece = image if box is None else image.crop(box)
            if piece.size != size:
                piece = piece.resize(size, Image.Resampling.NEAREST)
            self.photo = ImageTk.PhotoImage(piece)
            self._atlas_key = key
            if self.canvas.find_withtag('atlas'):
                self.canvas.itemconfigure('atlas', image=self.photo)
            else:
                self.canvas.create_image(x, y, anchor='nw', image=self.photo, tags=('atlas',))
        self.canvas.coords('atlas', x, y)
        self.canvas.itemconfigure('atlas', state='normal')
        self.canvas.tag_lower('atlas')

    def draw(self):
        if not hasattr(self, 'canvas'):
            return
        self.canvas.delete('overlay')
        self.zoom_label.configure(text=f'{self.zoom * 100:.0f}%')
        image = self.display_image
        self.texture_dimensions.configure(text=f'{image.width}×{image.height}' if image is not None else '')
        if not image:
            self.canvas.delete('atlas')
            self._atlas_key = None
            self.canvas.configure(scrollregion=(0, 0, 800, 600))
            self.canvas.create_text(30, 30, anchor='nw', fill=self.palette['text'], text=self.t('canvas_empty'), tags=('overlay',))
            return
        o, z = self.origin, self.zoom
        x1, y1 = o + image.width * z, o + image.height * z
        coords = [self.canvas_rect(record) for record in self.visible_records()]
        low_x = min([0] + [min(rect[0], rect[2]) - 20 for rect in coords])
        low_y = min([0] + [min(rect[1], rect[3]) - 20 for rect in coords])
        high_x = max([x1 + o] + [max(rect[0], rect[2]) + 20 for rect in coords])
        high_y = max([y1 + o] + [max(rect[1], rect[3]) + 20 for rect in coords])
        self.canvas.configure(scrollregion=(low_x, low_y, high_x, high_y))
        self.draw_atlas(image)
        self.canvas.create_rectangle(o, o, x1, y1, outline='#999999', dash=(3, 3), tags=('overlay',))
        if self.overlays_var.get():
            for record in self.visible_records():
                if record is not self.selected:
                    self.canvas.create_rectangle(*self.canvas_rect(record), outline='#539cae', width=1, tags=('overlay',))
        if self.selected:
            x0, y0, x1, y1 = self.canvas_rect(self.selected)
            self.canvas.create_rectangle(x0, y0, x1, y1, outline='#ffd34d', width=2, tags=('overlay',))
            for x, y in self.handles(self.selected).values():
                self.canvas.create_rectangle(x - 3, y - 3, x + 3, y + 3, fill='#ffd34d', outline='#222222', tags=('overlay',))
            self.canvas.create_text(x0 + 2, y0 - 4, anchor='sw', fill='#ffd34d', text=f'{self.selected.table} [{self.selected.index}]', tags=('overlay',))

    def handles(self, record):
        if isinstance(record, CaptionRecord):
            return {}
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
        popup = self._overlap_popup = tk.Toplevel(self, borderwidth=0, highlightthickness=0, relief='flat')
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self)
        menu_font = tkfont.nametofont('TkMenuFont')
        row_height = menu_font.metrics('linespace') + 10
        header_height = row_height + 4
        title = self.t('overlap_choices', count=len(records))
        labels = [('\u2713  ' if record is self.selected else '    ') + f'{record.table} [{record.index}]' for record in records]
        width = min(popup.winfo_screenwidth() - 48, max(260, max(menu_font.measure(label) for label in labels + [title]) + 24))
        height = header_height + min(16, len(records)) * row_height
        listing = tk.Canvas(popup, width=width, height=height, background=self.palette['surface'], borderwidth=0, highlightthickness=1, highlightbackground=self.palette['border'], highlightcolor=self.palette['border'], takefocus=True)
        listing.pack(fill='both', expand=True)
        listing.configure(scrollregion=(0, 0, width, header_height + len(records) * row_height))
        listing.create_text(12, header_height / 2, anchor='w', text=title, font='TkMenuFont', fill=self.palette['muted'])
        active = [next((index for index, record in enumerate(records) if record is self.selected), 0)]
        for index, label in enumerate(labels):
            top = header_height + index * row_height
            listing.create_rectangle(3, top, width - 3, top + row_height, fill=self.palette['surface'], outline='', tags=(f'row{index}',))
            listing.create_text(10, top + row_height / 2, anchor='w', text=label, font='TkMenuFont', fill=self.palette['text'], tags=(f'text{index}',))

        def highlight(index):
            previous = active[0]
            listing.itemconfigure(f'row{previous}', fill=self.palette['surface'])
            listing.itemconfigure(f'text{previous}', fill=self.palette['text'])
            active[0] = index
            listing.itemconfigure(f'row{index}', fill=self.palette['accent'])
            listing.itemconfigure(f'text{index}', fill=self.palette['selection'])

        def hover(event):
            index = int((listing.canvasy(event.y) - header_height) // row_height)
            if 0 <= index < len(records):
                highlight(index)

        def step(offset):
            highlight((active[0] + offset) % len(records))
            top = header_height + active[0] * row_height
            visible_top = listing.canvasy(0)
            visible_bottom = listing.canvasy(listing.winfo_height())
            if top < visible_top:
                listing.yview_moveto(top / (header_height + len(records) * row_height))
            elif top + row_height > visible_bottom:
                listing.yview_moveto((top + row_height - height) / (header_height + len(records) * row_height))
            return 'break'

        highlight(active[0])
        listing.bind('<Motion>', hover)
        listing.bind('<Up>', lambda event: step(-1))
        listing.bind('<Down>', lambda event: step(1))
        if len(records) > 16:
            listing.bind('<MouseWheel>', lambda event: listing.yview_scroll(-1 if event.delta > 0 else 1, 'units') or 'break')

        def close(event=None):
            if popup.winfo_exists():
                popup.destroy()

        def choose(event=None):
            if event is not None and event.num == 1:
                index = int((listing.canvasy(event.y) - header_height) // row_height)
                if not 0 <= index < len(records):
                    return 'break'
                active[0] = index
            record = records[active[0]]
            close()
            self.choose_overlap(record)
            return 'break'

        listing.bind('<ButtonRelease-1>', choose)
        listing.bind('<Return>', choose)
        popup.bind('<Escape>', lambda event: close() or 'break')
        popup.bind('<ButtonPress-2>', self.begin_pan)
        outside_binding = self.bind('<ButtonPress-1>', close, add='+')
        pan_binding = self.bind('<ButtonPress-2>', close, add='+')

        def cleanup(event):
            if event.widget is popup:
                self.unbind('<ButtonPress-1>', outside_binding)
                self.unbind('<ButtonPress-2>', pan_binding)
                if self._overlap_popup is popup:
                    self._overlap_popup = None

        popup.bind('<Destroy>', cleanup)
        popup.update_idletasks()
        x = max(0, min(event.x_root, popup.winfo_screenwidth() - popup.winfo_reqwidth()))
        y = max(0, min(event.y_root, popup.winfo_screenheight() - popup.winfo_reqheight()))
        popup.geometry(f'+{x}+{y}')
        popup.deiconify()
        listing.focus_set()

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
        if record is None:
            self.clear_selection()
            return
        records = self.records_at(x, y)
        if record is not None and not any(item is record for item in records):
            records.insert(0, record)
        self.set_overlap_records(records)
        if record:
            self._cycle_on_release = record is self.selected
            self._drag_moved = False
            self.select_record(record)
            if not isinstance(record, CaptionRecord):
                self.drag = (record, mode, x, y, record.rect, self.create_edit(record))
            self.draw()

    def pointer_move(self, event):
        if not self.drag:
            return
        record, mode, x, y, rect, group = self.drag
        dx_pixels = self.canvas.canvasx(event.x) - x
        dy_pixels = self.canvas.canvasy(event.y) - y
        if not self._drag_moved and math.hypot(dx_pixels, dy_pixels) < 3:
            return
        self._drag_moved = True
        tx, ty = self.atlas_scale()
        dx = dx_pixels / (self.zoom * tx)
        dy = dy_pixels / (self.zoom * ty)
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
            group.update(dict(zip(('u', 'v', 'width', 'height'), (u, v, w, h))))
            self.sync_fields()
            self.draw()
            self.refresh_menu_preview()
        except (ValueError, OverflowError):
            self.cancel_drag()

    def pointer_up(self, event=None):
        if self.drag:
            record, mode, x, y, rect, group = self.drag
            self.remember_changes(group.before)
            self.drag = None
            if not self._drag_moved and self._cycle_on_release and mode == 'move':
                records = self.records_at(x, y)
                if len(records) > 1:
                    index = next((index for index, item in enumerate(records) if item is record), -1)
                    self.select_record(records[(index + 1) % len(records)])
            self.changed()

    def clear_selection(self, event=None):
        for entry in self.entries.values():
            if isinstance(entry, DragNumber):
                entry.cancel_scrub()
        self.cancel_field_drag()
        self.cancel_drag()
        self.selected = None
        selection = self.tree.selection()
        if selection:
            self.tree.selection_remove(*selection)
        self.tree.focus('')
        self.set_overlap_records([])
        self.sync_fields()
        self.draw()
        return 'break'

    def cancel_drag(self, event=None):
        if self.drag:
            self.drag[5].restore()
            self.drag = None
            self.sync_fields()
            self.draw()
            self.refresh_menu_preview()

    def destroy(self):
        if getattr(self, '_details_trace', None) is not None:
            self.details.trace_remove('write', self._details_trace)
            self._details_trace = None
        layout_job = getattr(self, '_tree_layout_job', None)
        if layout_job is not None:
            self.after_cancel(layout_job)
            self._tree_layout_job = None
        job = getattr(self, '_draw_job', None)
        if job is not None:
            self.after_cancel(job)
            self._draw_job = None
        self.hide_delete_tip()
        tooltip = getattr(self, 'table_tooltip', None)
        if tooltip is not None:
            tooltip.hide()
        handler = getattr(self, '_file_drop', None)
        if handler is not None:
            handler.close()
        super().destroy()

    def close(self):
        if self.confirm_discard() and self._texture_editor.confirm_discard():
            self.destroy()


class MenuPopup(tk.Toplevel):
    def __init__(self, controller, model, x, y, parent_popup=None):
        super().__init__(controller.editor, borderwidth=0, highlightthickness=1)
        self.withdraw()
        self.overrideredirect(True)
        self.transient(controller.editor)
        self.controller = controller
        self.model = model
        self.parent_popup = parent_popup
        self.child_popup = None
        self.selected = None
        self.rows = {}
        self.colors = controller.editor.palette
        self.configure(background=self.colors['surface'], highlightbackground=self.colors['border'])
        last = model.index('end')
        for index in range(0 if last is None else last + 1):
            kind = model.type(index)
            if kind == 'separator':
                tk.Frame(self, height=1, background=self.colors['border']).pack(fill='x', padx=4, pady=4)
                continue
            row = tk.Frame(self, background=self.colors['surface'])
            row.pack(fill='x', padx=2, pady=1)
            label = str(model.entrycget(index, 'label'))
            mark = ''
            if kind in ('radiobutton', 'checkbutton'):
                variable = str(model.entrycget(index, 'variable'))
                value = str(model.entrycget(index, 'value' if kind == 'radiobutton' else 'onvalue'))
                try:
                    if str(self.getvar(variable)) == value:
                        mark = '●' if kind == 'radiobutton' else '✓'
                except tk.TclError:
                    pass
            enabled = str(model.entrycget(index, 'state')) != 'disabled'
            foreground = self.colors['text'] if enabled else self.colors['muted']
            columns = (mark, label, '›' if kind == 'cascade' else str(model.entrycget(index, 'accelerator')))
            for column, text in enumerate(columns):
                item = tk.Label(row, text=text, anchor='w' if column == 1 else 'center', background=self.colors['surface'], foreground=foreground, padx=6, pady=4)
                item.grid(row=0, column=column, sticky='ew')
                item.bind('<Enter>', lambda event, index=index: self.hover(index))
                item.bind('<ButtonRelease-1>', lambda event, index=index: self.choose(index))
            row.columnconfigure(1, weight=1)
            row.bind('<Enter>', lambda event, index=index: self.hover(index))
            self.rows[index] = row
        self.bind('<Escape>', lambda event: self.controller.close() or 'break')
        self.bind('<Up>', lambda event: self.step(-1))
        self.bind('<Down>', lambda event: self.step(1))
        self.bind('<Return>', lambda event: self.choose(self.selected))
        self.bind('<Right>', self.right)
        self.bind('<Left>', self.left)
        self.bind('<FocusOut>', controller.lost_focus)
        self.update_idletasks()
        x = max(0, min(x, self.winfo_screenwidth() - self.winfo_reqwidth()))
        y = max(0, min(y, self.winfo_screenheight() - self.winfo_reqheight()))
        self.geometry(f'+{x}+{y}')
        self.deiconify()
        self.focus_force()

    def enabled(self, index):
        return index in self.rows and str(self.model.entrycget(index, 'state')) != 'disabled'

    def hover(self, index):
        if not self.enabled(index) or self.selected == index:
            return
        if self.child_popup is not None:
            self.child_popup.destroy()
            self.child_popup = None
        self.selected = index
        for key, row in self.rows.items():
            color = self.colors['accent'] if key == index else self.colors['surface']
            row.configure(background=color)
            for label in row.winfo_children():
                label.configure(background=color)
        if self.model.type(index) == 'cascade':
            model = self.nametowidget(self.model.entrycget(index, 'menu'))
            row = self.rows[index]
            self.child_popup = MenuPopup(self.controller, model, self.winfo_rootx() + self.winfo_width() - 2, row.winfo_rooty(), self)

    def choose(self, index):
        if not self.enabled(index):
            return 'break'
        self.hover(index)
        if self.model.type(index) == 'cascade':
            if self.child_popup:
                self.child_popup.focus_force()
                self.child_popup.step(1)
        else:
            self.model.invoke(index)
            self.controller.close()
        return 'break'

    def step(self, direction):
        choices = [index for index in self.rows if self.enabled(index)]
        if choices:
            current = choices.index(self.selected) if self.selected in choices else (-1 if direction > 0 else 0)
            self.hover(choices[(current + direction) % len(choices)])
        return 'break'

    def right(self, event=None):
        if self.selected is not None and self.model.type(self.selected) == 'cascade':
            return self.choose(self.selected)
        self.controller.open((self.controller.active + 1) % len(self.controller.buttons))
        return 'break'

    def left(self, event=None):
        if self.parent_popup is not None:
            parent = self.parent_popup
            parent.child_popup = None
            self.destroy()
            parent.focus_force()
        else:
            self.controller.open((self.controller.active - 1) % len(self.controller.buttons))
        return 'break'

    def destroy(self):
        if self.child_popup is not None:
            self.child_popup.destroy()
            self.child_popup = None
        super().destroy()


class ApplicationMenu:
    def __init__(self, editor):
        self.editor = editor
        self.help_window = None
        self._active = None
        self.popup = None
        self.buttons = []
        self.menus = []
        self.relabel()
        editor.bind('<ButtonPress-1>', self.outside, add='+')
        editor.bind('<Escape>', lambda event: self.close(), add='+')
        editor.bind('<FocusOut>', self.lost_focus, add='+')

    def relabel(self):
        e = self.editor
        self.close(restore=False)
        self.buttons = []
        self.menus = []
        old = getattr(self, 'bar', None)
        self.bar = ttk.Frame(e, padding=(4, 0))
        first = next(child for child in e.winfo_children() if child is not self.bar and child is not old and child.winfo_manager() == 'pack')
        self.bar.pack(fill='x', before=first)
        if old is not None:
            old.destroy()
        def menu(key):
            index = len(self.buttons)
            colors = e.palette
            button = tk.Menubutton(self.bar, text=e.t(key), background=colors['background'], foreground=colors['text'], activebackground=colors['hover'], activeforeground=colors['text'], borderwidth=0, highlightthickness=0, relief='flat', indicatoron=False, padx=7, pady=3)
            result = tk.Menu(button, tearoff=False)
            button.configure(menu=result)
            button.pack(side='left')
            button.bind('<ButtonPress-1>', lambda event, index=index: self.toggle(index))
            button.bind('<ButtonRelease-1>', lambda event: 'break')
            button.bind('<Enter>', lambda event, index=index: self.hover(index))
            self.buttons.append(button)
            self.menus.append(result)
            return result
        file = menu('file_menu')
        for key, command, shortcut in [('folder_button', e.choose_folder, 'Ctrl+O'), ('image_button', e.choose_image, ''), ('resources_folder', e.choose_resources, ''), ('save_button', e.save, 'Ctrl+S'), ('copies_button', e.save_copies, '')]:
            file.add_command(label=e.t(key), command=self.action(command), accelerator=shortcut)
        file.add_separator()
        file.add_command(label=e.t('exit_menu'), command=self.action(e.close))
        edit = menu('edit_menu')
        for key, command, shortcut in [('undo_button', e.undo, 'Ctrl+Z'), ('redo_button', e.redo, 'Ctrl+Y'), ('create_record_button', e.create_record, 'Insert'), ('duplicate_record_button', lambda: e.create_record(duplicate=True), ''), ('delete_record_button', e.delete_record, 'Delete')]:
            structural = key in ('create_record_button', 'duplicate_record_button', 'delete_record_button')
            disabled = structural and e.project is not None and e.project.platform == 'ps3'
            edit.add_command(label=e.t(key), command=self.action(command), accelerator=shortcut, state='disabled' if disabled else 'normal')
        view = menu('view_menu')
        shown = tk.Menu(view, tearoff=False)
        view.add_cascade(label=e.t('show_menu'), menu=shown)
        shown.add_checkbutton(label=e.t('show_record_name'), variable=e.show_record_name, command=self.action(e.update_tree_view))
        shown.add_separator()
        for column, key in TREE_COLUMN_LABELS.items():
            shown.add_checkbutton(label=e.t(key), variable=e.tree_columns[column], command=self.action(e.update_tree_view))
        themes = tk.Menu(view, tearoff=False)
        view.add_cascade(label=e.t('theme_label'), menu=themes)
        for mode in ('light', 'dark'):
            themes.add_radiobutton(label=e.t('theme_' + mode), variable=e.theme_var, value=e.t('theme_' + mode), command=self.action(e.theme_changed))
        languages = tk.Menu(view, tearoff=False)
        view.add_cascade(label=e.t('language_label'), menu=languages)
        for code, name in (('ru', 'Русский'), ('en', 'English')):
            languages.add_command(label=name, command=self.action(lambda code=code: e.set_language(code)))
        menu('help_menu').add_command(label=e.t('controls_help'), command=self.action(self.show_help))

    @property
    def active(self):
        return self._active

    def action(self, command):
        def invoke():
            self.close()
            command()
        return invoke

    def toggle(self, index):
        if self.active == index:
            self.close()
        else:
            self.open(index)
        return 'break'

    def open(self, index):
        self.close(restore=False)
        self._active = index
        button = self.buttons[index]
        button.configure(state='active')
        self.popup = MenuPopup(self, self.menus[index], button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def hover(self, index):
        if self.active is not None and self.active != index:
            self.open(index)

    def close(self, restore=True):
        self._active = None
        popup, self.popup = self.popup, None
        if popup is not None:
            popup.destroy()
            if restore:
                self.editor.focus_force()
        for button in self.buttons:
            if button.winfo_exists():
                button.configure(state='normal')

    def lost_focus(self, event=None):
        if self.active is not None:
            self.editor.after_idle(self.check_focus)

    def check_focus(self):
        if self.active is None:
            return
        focus = self.editor.focus_get()
        if focus is None:
            self.close(restore=False)
        elif not isinstance(focus.winfo_toplevel(), MenuPopup) and focus not in self.buttons:
            self.close(restore=False)

    def outside(self, event):
        if self.active is not None and event.widget not in self.buttons:
            self.close(restore=False)

    def show_help(self):
        if self.help_window is not None and self.help_window.winfo_exists():
            self.help_window.lift()
            return
        e = self.editor
        window = self.help_window = tk.Toplevel(e)
        window.title(e.t('controls_help'))
        window.palette = e.palette
        window.configure(background=e.palette['background'])
        schedule_windows_title_bar(window, e.theme_mode)
        window.geometry('640x440')
        window.transient(e)
        text = tk.Text(window, wrap='word', borderwidth=0, padx=16, pady=12, background=e.palette['background'], foreground=e.palette['text'])
        scroll = ttk.Scrollbar(window, command=text.yview)
        scroll.pack(side='right', fill='y')
        text.pack(fill='both', expand=True)
        text.configure(yscrollcommand=scroll.set)
        text.insert('1.0', e.t('help'))
        text.configure(state='disabled')
        window.bind('<Escape>', lambda event: window.destroy())
