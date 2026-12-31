"""Static menu composition from the editor's live XFF records. No file writes."""
import math
from copy import copy
import struct
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from PIL import Image, ImageChops, ImageDraw, ImageTk
from appearance import TableTooltip, schedule_windows_title_bar
from searchable_combo import SearchableCombobox
from linked_text import LinkedText
from model import CaptionRecord, load_texture, texture_index
from dynamic_preview import expand_sprite_sets, sprite_set_key, sprite_variants
from selection_preview import build_profile, preview_records, draw_cursor, submenu_values, change_submenu, word


def record_center(record, size):
    """XFF +0x70 selects a 3x3 origin; -1 is the center (cell 4).

    MANAGER func_00026C80: lower factors 0, -.5, -1; upper 1, .5, 0.
    """
    if isinstance(record, CaptionRecord):
        return size[0] / 2, size[1] - record.value('bottom_margin') - 32
    cell = record.word(0x70, True)
    if cell == -1:
        cell = 4
    if not 0 <= cell <= 8:
        raise ValueError(f'Unsupported sprite origin: {cell}')
    dx = record.value('width') * record.value('scale_x') * (0.5 - (cell % 3) * 0.5)
    dy = record.value('height') * record.value('scale_y') * (0.5 - (cell // 3) * 0.5)
    return size[0] / 2 + record.value('position_x') + dx, size[1] / 2 + record.value('position_y') + dy


def shared_quad_bounds(records, textures, enabled, size):
    """Reconcile touching edges within the precision of source float32s.

    Only opposing edges with overlapping spans are shared. Isolated crop boundaries keep their original coverage, regardless of texture name.
    """
    quads = {}
    for r in records:
        sx, sy = r.value('scale_x'), r.value('scale_y')
        w, h = r.value('width'), r.value('height')
        rotation = r.scalar(0x4C)
        if r.index not in enabled or r.texture not in textures or not sx or not sy or w <= 0 or h <= 0 or abs(rotation) > 0.00001:
            continue
        cx, cy = record_center(r, size)
        x0, x1 = sorted((cx - w * sx / 2, cx + w * sx / 2))
        y0, y1 = sorted((cy - h * sy / 2, cy + h * sy / 2))
        quads[id(r)] = [x0, y0, x1, y1]
    corrected = {key: list(quad) for key, quad in quads.items()}
    items = list(quads.items())
    for i, (key_a, a) in enumerate(items):
        for key_b, b in items[i + 1:]:
            magnitude = max(1.0, *(abs(v) for v in a + b))
            tolerance = math.ldexp(1.0, math.frexp(magnitude)[1] - 23)
            for axis, other in ((0, 1), (1, 0)):
                if min(a[other + 2], b[other + 2]) - max(a[other], b[other]) <= tolerance:
                    continue
                for end_a, end_b in ((axis + 2, axis), (axis, axis + 2)):
                    if abs(a[end_a] - b[end_b]) <= tolerance:
                        common = min(corrected[key_a][end_a], corrected[key_b][end_b])
                        corrected[key_a][end_a] = corrected[key_b][end_b] = common
    return corrected


def compose(records, textures, enabled, size, ps2_alpha=True, render_scale=None):
    """Render records in file order; return a transparent screen and diagnostics."""
    coordinate_size = size
    if render_scale is None:
        render_scale = 1
        for record in records:
            source = textures.get(record.texture)
            if record.index not in enabled or source is None or record.document.platform != 'ps3':
                continue
            logical = source.info.get('logical_size', source.size)
            render_scale = max(render_scale, source.width / logical[0], source.height / logical[1])
        render_scale = math.ceil(render_scale)
    screen = Image.new('RGBA', tuple(math.ceil(n * render_scale) for n in size))
    screen.info['coordinate_size'] = coordinate_size
    screen.info['render_scale'] = render_scale
    missing = set()
    rotated = []
    quad_bounds = shared_quad_bounds(records, textures, enabled, size)
    for record in records:
        if record.index not in enabled:
            continue
        sx, sy = record.value('scale_x'), record.value('scale_y')
        u, v, w, h = record.rect
        if not sx or not sy or w <= 0 or h <= 0:
            continue
        source = textures.get(record.texture)
        if source is None:
            missing.add(record.texture)
            continue
        red, green, blue, alpha = (int(record.value(name)) for name in ('red', 'green', 'blue', 'alpha'))
        rotation = record.scalar(0x4C)
        if abs(rotation) > 0.00001:
            rotated.append(record.index)
            continue
        cx, cy = record_center(record, size)
        x0, y0, x1, y1 = (n * render_scale for n in quad_bounds[id(record)])
        cx, cy = cx * render_scale, cy * render_scale
        sx, sy = sx * render_scale, sy * render_scale
        left, top = max(0, math.floor(x0)), max(0, math.floor(y0))
        right, bottom = min(screen.width, math.ceil(x1)), min(screen.height, math.ceil(y1))
        if right <= left or bottom <= top:
            continue
        # Apply the crop and signed scale in one transform; fractional UVs remain fractional.
        logical = source.info.get('logical_size', source.size) if record.document.platform == 'ps3' else source.size
        tx, ty = source.width / logical[0], source.height / logical[1]
        affine = (tx / sx, 0, tx * (u + (left - cx) / sx + w / 2), 0, ty / sy, ty * (v + (top - cy) / sy + h / 2))
        tile = source.transform((right - left, bottom - top), Image.Transform.AFFINE, affine, resample=Image.Resampling.NEAREST)
        channels = list(tile.split())
        for i, value in enumerate((red, green, blue)):
            factor = max(0, value) / 128
            channels[i] = channels[i].point([min(255, round(n * factor)) for n in range(256)])
        factor = max(0, alpha) / 128
        if ps2_alpha and not source.info.get('alpha_normalized') and (source.info.get('ps3_raw_alpha') or source.getchannel('A').getextrema()[1] <= 128):
            factor *= 255 / 128
        channels[3] = channels[3].point([min(255, round(n * factor)) for n in range(256)])
        # Do not let the source transform sample neighbouring atlas fragments.
        clip = Image.new('L', tile.size)
        # Pixel centers, rather than pixel corners, must lie inside the quad.
        bounds = (math.ceil(x0 - left - 0.5), math.ceil(y0 - top - 0.5), math.ceil(x1 - left - 0.5) - 1, math.ceil(y1 - top - 0.5) - 1)
        if bounds[2] >= bounds[0] and bounds[3] >= bounds[1]:
            ImageDraw.Draw(clip).rectangle(bounds, fill=255)
        channels[3] = ImageChops.multiply(channels[3], clip)
        screen.alpha_composite(Image.merge('RGBA', channels), (left, top))
    return screen, sorted(missing), rotated


def compose_record_preview(record, source, ps2_alpha=True, limit=(260, 110)):
    """Use the menu renderer for a centered, fitted view of one live record."""
    if isinstance(record, CaptionRecord):
        logical = source.info.get('logical_size', source.size) if record.document.platform == 'ps3' else source.size
        tx, ty = source.width / logical[0], source.height / logical[1]
        u, v, w, h = record.rect
        piece = source.crop((round(u * tx), round(v * ty), round((u + w) * tx), round((v + h) * ty)))
        if ps2_alpha and not source.info.get('alpha_normalized') and (source.info.get('ps3_raw_alpha') or source.getchannel('A').getextrema()[1] <= 128):
            piece.putalpha(piece.getchannel('A').point([min(255, round(n * 255 / 128)) for n in range(256)]))
        piece.thumbnail(limit, Image.Resampling.LANCZOS)
        return piece
    width = abs(record.value('scale_x')) * record.value('width')
    height = abs(record.value('scale_y')) * record.value('height')
    if width <= 0 or height <= 0:
        return None
    ratio = min(1, (limit[0] - 8) / width, (limit[1] - 8) / height)
    preview = copy(record)
    preview.document = copy(record.document)
    preview.document.edits = record.document.snapshot()
    preview.update({'position_x': 0, 'position_y': 0, 'scale_x': record.value('scale_x') * ratio, 'scale_y': record.value('scale_y') * ratio})
    cx, cy = record_center(preview, (0, 0))
    preview.update({'position_x': -cx, 'position_y': -cy})
    size = (math.ceil(width * ratio) + 8, math.ceil(height * ratio) + 8)
    screen, missing, rotated = compose([preview], {record.texture: source}, {record.index}, size, ps2_alpha)
    if rotated:
        return None
    if screen.width > limit[0] or screen.height > limit[1]:
        screen.thumbnail(limit, Image.Resampling.LANCZOS)
    return screen


class MenuPreview(tk.Frame):
    def __init__(self, owner, initial_table=None, docked=True, state=None):
        state = state or {}
        self.docked = docked
        self.window = None if docked else tk.Toplevel(owner)
        if self.window is not None:
            self.window.withdraw()
        parent = owner.preview_notebook if docked else self.window
        super().__init__(parent, background=owner.palette['background'])
        self.owner = owner
        owner._menu_preview_instance = self
        self.palette = owner.palette
        self.t = owner.t
        self._localized = []
        self._window_geometry = state.get('window_geometry', '1000x700')
        if self.window is not None:
            self.window.palette = owner.palette
            schedule_windows_title_bar(self.window, owner.theme_mode)
            self.window.title(self.t('menu_preview_title'))
            self.window.configure(background=self.palette['background'])
            self.window.geometry(self._window_geometry)
            self.window.minsize(480, 300)
            self.window.protocol('WM_DELETE_WINDOW', self.toggle_dock)
        self.selection_check = tk.BooleanVar(value=state.get('selection_check', True))
        self.highlight_region = tk.BooleanVar(value=state.get('highlight_region', True))
        self.use_texture_editor = tk.BooleanVar(value=state.get('use_texture_editor', False))
        self.highlighted_record = state.get('highlighted_record')
        self.record_values = tk.StringVar()
        self._rendered_records = []
        self._texture_paths = {}
        self.selection_index = state.get('selection_index', 0)
        self.submenu_active = state.get('submenu_active', False)
        self.submenu_state = dict(state.get('submenu_state', {}))
        self.dynamic_values = dict(state.get('dynamic_values', {}))
        self._dynamic_records = []
        self._dynamic_ids = []
        self._dynamic_table = None
        self._selection_table = state.get('table')
        self.table = tk.StringVar()
        self.current_texture_only = tk.BooleanVar(value=False)
        self.width_var = tk.StringVar(value='512')
        self.height_var = tk.StringVar(value='448')
        self.ps2_alpha = tk.BooleanVar(value=owner.alpha_var.get())
        self.folder = owner.image_directory
        self._follow_image_folder = True
        self._source_refresh_job = None
        self._render_job = None
        self._source_trace = None
        self._background_trace = None
        self.png_paths = {}
        self.enabled = {}
        self.records = []
        self.photo = None
        self.screen = None
        self.zoom = 1.0
        self.origin = (0.0, 0.0)
        self._fit_pending = True
        self._pan = None
        self.message = tk.StringVar()
        self._png_links = {}
        self._message_trace = None
        if state:
            self.current_texture_only.set(state['current_texture_only'])
            self.width_var.set(state['width'])
            self.height_var.set(state['height'])
            self.ps2_alpha.set(state['ps2_alpha'])
            self.folder = state['folder']
            self._follow_image_folder = state['follow_image_folder']
            self.enabled = dict(state['enabled'])
            self.zoom = state['zoom']
            self.origin = state['origin']
            self._fit_pending = False
            initial_table = state['table']
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill='x')
        ttk.Label(bar, textvariable=self.localized('menu_preview_table')).pack(side='left')
        self.tables = SearchableCombobox(bar, search_label=self.t('menu_preview_search'), textvariable=self.table, state='readonly', width=52, exportselection=False)
        self.tables.pack(side='left', fill='x', expand=True, padx=4)
        self.tables.bind('<<ComboboxSelected>>', self.table_changed)
        self.tables.bind('<<Copy>>', self.copy_table_name)
        self.tables.bind('<Control-KeyPress>', self.table_name_shortcut)
        ttk.Button(bar, textvariable=self.localized('menu_preview_refresh'), command=self.refresh).pack(side='left', padx=4)
        dock_label = 'menu_preview_undock' if docked else 'menu_preview_dock'
        ttk.Button(bar, textvariable=self.localized(dock_label), command=self.toggle_dock).pack(side='left', padx=4)
        options = ttk.Frame(self, padding=(6, 0, 6, 6))
        options.pack(fill='x')
        ttk.Button(options, textvariable=self.localized('menu_preview_png_folder'), command=self.choose_folder).pack(side='left')
        ttk.Label(options, textvariable=self.localized('menu_preview_screen')).pack(side='left', padx=(10, 4))
        for variable in (self.width_var, self.height_var):
            entry = ttk.Entry(options, textvariable=variable, width=5)
            entry.pack(side='left')
            entry.bind('<Return>', lambda event: self.render())
        ttk.Checkbutton(options, textvariable=self.localized('ps2_alpha'), variable=self.ps2_alpha, command=self.render).pack(side='left', padx=8)
        ttk.Label(options, textvariable=self.localized('png_preview')).pack(side='left', padx=(8, 4))
        self.background_box = ttk.Combobox(options, values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')], textvariable=owner.background_var, state='readonly', width=14)
        self.background_box.pack(side='left', padx=4)
        self.background_box.bind('<<ComboboxSelected>>', owner.background_changed)
        filters = ttk.Frame(self, padding=(6, 0, 6, 6))
        filters.pack(fill='x')
        ttk.Label(filters, textvariable=self.localized('texture_label')).pack(side='left')
        self.texture_box = ttk.Combobox(filters, textvariable=owner.texture_display_var, values=owner.texture_box.cget('values'), state='readonly', width=48)
        self.texture_box.pack(side='left', padx=6)
        self.texture_box.bind('<<ComboboxSelected>>', owner.choose_texture)
        ttk.Checkbutton(filters, textvariable=self.localized('menu_preview_current_texture_only'), variable=self.current_texture_only, command=self.refresh).pack(side='left')
        ttk.Checkbutton(filters, textvariable=owner.localized('menu_preview_texture_editor'), variable=self.use_texture_editor, command=self.texture_editor_source_changed).pack(side='left', padx=8)
        selection_bar = ttk.Frame(self, padding=(6, 0, 6, 6))
        selection_bar.pack(fill='x')
        ttk.Checkbutton(selection_bar, textvariable=self.localized('selection_check'), variable=self.selection_check, command=self.render).pack(side='left')
        ttk.Button(selection_bar, textvariable=self.localized('selection_previous'), command=lambda: self.step_selection(-1)).pack(side='left', padx=4)
        ttk.Button(selection_bar, textvariable=self.localized('selection_next'), command=lambda: self.step_selection(1)).pack(side='left')
        self.selection_box = ttk.Combobox(selection_bar, state='readonly', width=32)
        self.selection_box.bind('<<ComboboxSelected>>', self.choose_selection)
        ttk.Button(selection_bar, textvariable=self.localized('selection_enter'), command=self.enter_submenu).pack(side='left', padx=4)
        ttk.Button(selection_bar, text='←', width=3, command=lambda: self.step_submenu(-1)).pack(side='left')
        ttk.Button(selection_bar, text='→', width=3, command=lambda: self.step_submenu(1)).pack(side='left')
        self.selection_box.pack(side='left', padx=6)
        self.dynamic_bar = ttk.Frame(self, padding=(6, 0, 6, 6))
        ttk.Label(self.dynamic_bar, textvariable=self.localized('linked_parts')).pack(side='left')
        self.dynamic_record_box = ttk.Combobox(self.dynamic_bar, state='readonly', width=58)
        self.dynamic_record_box.pack(side='left', padx=6)
        self.dynamic_record_box.bind('<<ComboboxSelected>>', lambda event: self.update_dynamic_controls())
        ttk.Label(self.dynamic_bar, textvariable=self.localized('linked_variant')).pack(side='left', padx=(6, 0))
        self.dynamic_value_box = ttk.Combobox(self.dynamic_bar, state='readonly', width=32)
        self.dynamic_value_box.pack(side='left', padx=6)
        self.dynamic_value_box.bind('<<ComboboxSelected>>', self.choose_dynamic_value)
        body = self.body = ttk.Panedwindow(self, orient='horizontal')
        body.pack(fill='both', expand=True, padx=6)
        left = ttk.Frame(body, width=220)
        view = ttk.Frame(body)
        body.add(left, weight=0)
        body.add(view, weight=1)
        buttons = ttk.Frame(left)
        buttons.pack(fill='x')
        ttk.Button(buttons, textvariable=self.localized('menu_preview_all'), command=lambda: self.toggle_all(True)).pack(side='left')
        ttk.Button(buttons, textvariable=self.localized('menu_preview_none'), command=lambda: self.toggle_all(False)).pack(side='left')
        self.list = ttk.Treeview(left, columns=('visible',), displaycolumns=('visible',), selectmode='browse')
        self.list.heading('#0', text=self.t('record_name_heading'))
        self.list.heading('visible', text=self.t('menu_preview_visible'))
        self.list.column('#0', width=125, stretch=True)
        self.list.column('visible', width=45, stretch=False, anchor='center')
        scroll = ttk.Scrollbar(left, command=self.list.yview)
        scroll.pack(side='right', fill='y')
        self.list.pack(fill='both', expand=True)
        self.list.configure(yscrollcommand=scroll.set)
        self.list.bind('<Button-1>', self.toggle_record)
        self.list.bind('<space>', self.toggle_selected)
        self.list.bind('<<TreeviewSelect>>', self.record_selected)
        self.list.bind('<Button-3>', self.list_record_editor)
        self.record_tooltip = TableTooltip(self.list)
        navigation = ttk.Frame(view)
        navigation.pack(fill='x')
        ttk.Button(navigation, text='−', width=4, command=lambda: self.set_zoom(self.zoom / 1.25)).pack(side='left')
        ttk.Button(navigation, text='+', width=4, command=lambda: self.set_zoom(self.zoom * 1.25)).pack(side='left')
        ttk.Button(navigation, text='1:1', width=5, command=lambda: self.set_zoom(1)).pack(side='left')
        ttk.Button(navigation, textvariable=self.localized('fit_button'), command=self.fit).pack(side='left')
        self.zoom_label = ttk.Label(navigation, text='100%')
        self.zoom_label.pack(side='left', padx=6)
        ttk.Checkbutton(navigation, textvariable=self.localized('menu_preview_highlight'), variable=self.highlight_region, command=self.draw_record_outline).pack(side='left', padx=6)
        self.preview_dimensions = ttk.Label(navigation)
        self.preview_dimensions.pack(side='left', padx=6)
        ttk.Label(navigation, textvariable=self.record_values, anchor='w', width=1).pack(side='left', fill='x', expand=True, padx=(4, 0))
        self.canvas = tk.Canvas(view, background=owner.palette['canvas'], highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Return>', self.enter_submenu)
        self.canvas.bind('<Left>', lambda event: self.step_submenu(-1, event))
        self.canvas.bind('<Right>', lambda event: self.step_submenu(1, event))
        self.canvas.bind('<Up>', lambda event: self.step_selection(-1, event))
        self.canvas.bind('<Down>', lambda event: self.step_selection(1, event))
        self.canvas.bind('<Button-1>', lambda event: self.canvas.focus_set())
        self.canvas.bind('<Button-3>', self.canvas_record_editor)
        self.canvas.bind('<Configure>', self.schedule_display)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Button-4>', lambda event: self.zoom_at(event, 1.25))
        self.canvas.bind('<Button-5>', lambda event: self.zoom_at(event, 0.8))
        self.canvas.bind('<ButtonPress-2>', self.pan_start)
        self.canvas.bind('<B2-Motion>', self.pan_move)
        self.canvas.bind('<ButtonRelease-2>', self.pan_end)
        self.message_view = LinkedText(self, owner)
        self.message_view.pack(fill='x', padx=6, pady=6)
        self._message_trace = self.message.trace_add('write', self.update_message_links)
        self._display_job = None
        self.refresh(initial_table)
        self._source_trace = owner.texture_var.trace_add('write', self.source_texture_changed)
        self._background_trace = owner.background_var.trace_add('write', lambda *_: self.schedule_display())
        self.bind('<FocusIn>', self.sync_theme, add='+')
        if self.docked:
            owner.preview_notebook.add(self, text=self.t('menu_preview_tab'))
            owner.preview_notebook.select(self)
        else:
            self.pack(fill='both', expand=True)
            self.window.bind('<FocusIn>', self.sync_theme, add='+')
            self.window.deiconify()

    def localized(self, key):
        variable = tk.StringVar(self, value=self.t(key))
        self._localized.append((key, variable))
        return variable

    def relabel(self):
        for key, variable in self._localized:
            variable.set(self.t(key))
        self.tables.search_label = self.t('menu_preview_search')
        self.background_box.configure(values=[self.t('background_' + mode) for mode in ('dark', 'light', 'checker')])
        self.list.heading('#0', text=self.t('record_name_heading'))
        self.list.heading('visible', text=self.t('menu_preview_visible'))
        if self.docked:
            self.owner.preview_notebook.tab(self, text=self.t('menu_preview_tab'))
        else:
            self.window.title(self.t('menu_preview_title'))
        self.render()

    def snapshot_view(self):
        geometry = self.window.geometry() if self.window is not None else self._window_geometry
        state = dict(table=self.table.get(), current_texture_only=self.current_texture_only.get())
        state['use_texture_editor'] = self.use_texture_editor.get()
        state['dynamic_values'] = dict(self.dynamic_values)
        state.update(highlight_region=self.highlight_region.get(), highlighted_record=self.highlighted_record)
        state.update(width=self.width_var.get(), height=self.height_var.get(), ps2_alpha=self.ps2_alpha.get())
        state.update(folder=self.folder, follow_image_folder=self._follow_image_folder, enabled=dict(self.enabled))
        state.update(zoom=self.zoom, origin=self.origin, window_geometry=geometry)
        state.update(selection_check=self.selection_check.get(), selection_index=self.selection_index, submenu_active=self.submenu_active, submenu_state=dict(self.submenu_state))
        return state

    def toggle_dock(self):
        state = self.snapshot_view()
        owner, docked = self.owner, not self.docked
        self.close()
        MenuPreview(owner, docked=docked, state=state)

    def close(self):
        window = self.window
        self.destroy()
        if window is not None:
            window.destroy()

    def source_texture_changed(self, *_):
        # Wait until the main editor has finished loading the corresponding PNG.
        if self._source_refresh_job is None:
            self._source_refresh_job = self.after_idle(self.refresh_from_source)

    def texture_editor_source_changed(self):
        editor = getattr(self.owner, '_texture_editor', None)
        if self.use_texture_editor.get() and editor is not None:
            editor.render()
        self.schedule_render()

    def refresh_from_source(self):
        self._source_refresh_job = None
        project = self.owner.project
        if not project:
            return
        if self._follow_image_folder:
            self.folder = self.owner.image_directory
        texture = self.owner.texture_var.get()
        names = sorted({record.table for record in project.records if record.texture == texture})
        current = self.table.get()
        initial = current if current in names else names[0] if names else None
        self.refresh(initial)

    def update_message_links(self, *_):
        links = [(name, lambda path=path: self.owner.open_png_atlas(path)) for name, path in self._png_links.items()]
        self.message_view.set_content(self.message.get(), links)

    def sync_theme(self, event=None):
        if event is not None and event.widget not in (self, self.window):
            return
        self.palette = self.owner.palette
        self.configure(background=self.palette['background'])
        self.canvas.configure(background=self.palette['canvas'])
        self.message_view.apply_theme()
        if self.window is not None:
            self.window.palette = self.palette
            self.window.configure(background=self.palette['background'])
            schedule_windows_title_bar(self.window, self.owner.theme_mode)
        self.display()

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self, title=self.t('menu_preview_png_folder'))
        if path:
            if self.owner.project and self.owner.project.platform == 'ps3':
                self.owner.set_resource_folder(Path(path))
                return
            self._follow_image_folder = False
            self.folder = Path(path)
            self.refresh()

    def refresh(self, initial_table=None):
        if not self.owner.project:
            self.message.set(self.t('no_folder'))
            return
        self.owner.refresh_texture_labels()
        self.png_paths = texture_index(self.folder, self.owner.project.platform) if self.folder else {}
        records = self.owner.project.records
        if self.current_texture_only.get():
            texture = self.owner.texture_var.get()
            names = sorted({record.table for record in records if record.texture == texture})
        else:
            names = sorted({record.table for record in records})
        self.tables.configure(values=names)
        current = initial_table or self.table.get()
        self.table.set(current if current in names else names[0] if names else '')
        self.table_changed()
        if not names:
            self.message.set(self.t('menu_preview_no_current_texture'))


    def copy_table_name(self, event=None):
        text = self.tables.get()
        if self.tables.selection_present():
            first = self.tables.index('sel.first')
            last = self.tables.index('sel.last')
            text = text[first:last]
        if text:
            self.tables.clipboard_clear()
            self.tables.clipboard_append(text)
        return 'break'

    def table_name_shortcut(self, event):
        key = event.keysym.lower()
        windows = self.tk.call('tk', 'windowingsystem') == 'win32'
        if key == 'c' or (windows and event.keycode == 67):
            return self.copy_table_name(event)
        if key == 'a' or (windows and event.keycode == 65):
            self.tables.selection_range(0, 'end')
            return 'break'

    def table_changed(self, event=None):
        if self._selection_table != self.table.get():
            self.selection_index = 0
            self._selection_table = self.table.get()
            self.submenu_active = False
        project = self.owner.project
        self.records = [r for r in project.records if r.table == self.table.get()] if project else []
        self.record_tooltip.hide()
        self.list.delete(*self.list.get_children())
        for r in self.records:
            key = (r.table, r.index)
            self.enabled.setdefault(key, True)
            self.list.insert('', 'end', iid=str(r.index), text=str(r.index) + (' · ' + r.name if r.name else ''), values=('✓' if self.enabled[key] else '',))
        selected = self.highlighted_record
        if selected and selected[0] == self.table.get() and self.list.exists(str(selected[1])):
            self.list.selection_set(str(selected[1]))
            self.list.focus(str(selected[1]))
        else:
            self.highlighted_record = None
        self.render()

    def list_record_editor(self, event):
        item = self.list.identify_row(event.y)
        if item:
            self.open_record_editor(int(item))
        return 'break'

    def canvas_record_editor(self, event):
        if self.screen is None:
            return 'break'
        x = (event.x - self.origin[0]) / self.zoom
        y = (event.y - self.origin[1]) / self.zoom
        candidates = []
        for record in reversed(self._rendered_records):
            if not self.enabled.get((record.table, record.index), True) or record.texture not in self._texture_paths:
                continue
            bounds = self.record_bounds(record)
            if bounds and bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3] and record.index not in candidates:
                candidates.append(record.index)
        if candidates:
            selected = self.highlighted_record
            index = selected[1] if selected and selected[0] == self.table.get() and selected[1] in candidates else candidates[0]
            self.open_record_editor(index)
        return 'break'

    def open_record_editor(self, index):
        editor = self.owner
        if editor.project is None:
            return
        record = next((record for record in editor.project.records if record.table == self.table.get() and record.index == index), None)
        if record is None:
            return
        self.record_tooltip.hide()
        self.list.selection_set(str(index))
        self.list.focus(str(index))
        self.record_selected()
        editor.finish_field_drag()
        editor.cancel_drag()
        if editor.filter_var.get().casefold() not in record.table.casefold():
            editor.filter_var.set('')
        editor.preview_notebook.select(editor.atlas_page)
        path = self._texture_paths.get(record.texture)
        if path is not None and editor.image_path != path:
            editor.load_image(path)
        editor.texture_var.set(record.texture)
        editor.texture_changed()
        editor.select_record(record)
        editor.deiconify()
        editor.lift()
        editor.focus_force()
        editor.canvas.focus_set()
        editor.update_idletasks()
        editor.draw()
        if editor.image is not None:
            left, top, right, bottom = map(float, editor.canvas.cget('scrollregion').split())
            x0, y0, x1, y1 = editor.canvas_rect(record)
            editor.canvas.xview_moveto(((x0 + x1) / 2 - editor.canvas.winfo_width() / 2 - left) / max(1, right - left))
            editor.canvas.yview_moveto(((y0 + y1) / 2 - editor.canvas.winfo_height() / 2 - top) / max(1, bottom - top))
            editor.draw()

    def record_selected(self, event=None):
        items = self.list.selection()
        self.highlighted_record = (self.table.get(), int(items[0])) if items else None
        if any(isinstance(record, CaptionRecord) for record in self.records):
            self.schedule_render()
        self.draw_record_outline()

    def toggle_record(self, event):
        item = self.list.identify_row(event.y)
        if item:
            self.list.focus_set()
            self.list.selection_set(item)
            self.list.focus(item)
            self.record_selected()
            if self.list.identify_column(event.x) == '#1':
                self.toggle(item)
            return 'break'

    def toggle_selected(self, event=None):
        items = self.list.selection()
        if items:
            self.toggle(items[0])
        return 'break'

    def toggle(self, item):
        key = (self.table.get(), int(item))
        self.enabled[key] = not self.enabled[key]
        self.list.set(item, 'visible', '✓' if self.enabled[key] else '')
        self.render()

    def toggle_all(self, value):
        for r in self.records:
            self.enabled[r.table, r.index] = value
            self.list.set(str(r.index), 'visible', '✓' if value else '')
        self.render()

    def step_selection(self, amount, event=None):
        profile = build_profile(self.records)
        if profile and self.selection_check.get():
            if self.submenu_active:
                return 'break' if event is not None else None
            self.selection_index = (self.selection_index + amount) % len(profile)
            self.render()
            if event is not None:
                return 'break'

    def choose_selection(self, event=None):
        index = self.selection_box.current()
        if not 0 <= index < len(self._selection_entries):
            return
        records, menu_id, sub_id = self._selection_entries[index]
        profile = build_profile(self.records)
        self.selection_index = next(i for i, item in enumerate(profile) if item.menu_id == menu_id)
        self.submenu_active = sub_id >= 0
        if self.submenu_active:
            self.submenu_state[self.table.get(), menu_id] = sub_id
        self.selection_check.set(True)
        self.render()

    def submenu_context(self):
        profile = build_profile(self.records)
        if not profile:
            return None
        item = profile[self.selection_index % len(profile)]
        key = (self.table.get(), item.menu_id)
        choices = submenu_values(self.records, item.menu_id)
        value = self.submenu_state.get(key, choices[0] if choices else 0)
        if choices and value not in choices:
            value = choices[0]
        return item, key, choices, value

    def enter_submenu(self, event=None):
        context = self.submenu_context()
        if self.selection_check.get() and context and context[2]:
            if self.submenu_active:
                self.submenu_active = False
            else:
                self.submenu_state[context[1]] = context[3]
                self.submenu_active = True
            self.render()
            if event is not None:
                return 'break'

    def step_submenu(self, amount, event=None):
        context = self.submenu_context()
        if self.selection_check.get() and self.submenu_active and context:
            item, key, choices, value = context
            self.submenu_state[key] = change_submenu(self.records, item.menu_id, value, amount)
            self.render()
            if event is not None:
                return 'break'

    def update_selection_box(self, profile, context):
        menu_ids = {item.menu_id for item in profile}
        groups = {}
        for record in self.records:
            menu_id = word(record, 0x14, True)
            if word(record, 0x10) & 2 and menu_id in menu_ids:
                key = (menu_id, word(record, 0x18, True))
                groups.setdefault(key, []).append(record.index)
        entries = [(tuple(sorted(records)), menu_id, sub_id)
                   for (menu_id, sub_id), records in sorted(groups.items())]
        self._selection_entries = entries
        if not entries:
            self.selection_box.configure(state='disabled', values=())
            self.selection_box.set(self.t('selection_unavailable'))
            return
        values = [self.t('selection_item', records=', '.join(map(str, records)), menu_id=menu_id, sub_id=sub_id)
                  for records, menu_id, sub_id in entries]
        current_id = profile[self.selection_index].menu_id
        current_sub = context[3] if self.submenu_active and context else -1
        selected = next((i for i, row in enumerate(entries) if row[1:] == (current_id, current_sub)), 0)
        self.selection_box.configure(state='readonly', values=values, width=48)
        self.selection_box.current(selected)

    def update_dynamic_controls(self):
        tables = self.owner.project.tables
        candidates = [record for record in self.records if sprite_set_key(record) is not None]
        if not candidates:
            self.dynamic_bar.pack_forget()
            self._dynamic_records = []
            return
        self.dynamic_bar.pack(fill='x', before=self.body)
        index = self.dynamic_record_box.current() if self._dynamic_table == self.table.get() else 0
        self._dynamic_table = self.table.get()
        self._dynamic_records = candidates
        labels = []
        for record in candidates:
            key = sprite_set_key(record)
            children = tables.get(key, [])
            name = children[0].table if children else f'0x{key:08X}'
            labels.append(f'{self.t("record_text", mark="", index=record.index)}: {name}')
        self.dynamic_record_box.configure(values=labels)
        index = max(0, min(index, len(candidates) - 1))
        self.dynamic_record_box.current(index)
        record = candidates[index]
        self._dynamic_ids = list(sprite_variants(record, tables))
        children = tables.get(sprite_set_key(record), [])
        labels = []
        for value in self._dynamic_ids:
            indices = ', '.join(str(child.index) for child in children if word(child, 8, True) == value)
            labels.append(self.t('linked_variant_records', value=value, records=indices))
        self.dynamic_value_box.configure(values=labels, state='readonly' if labels else 'disabled')
        value = self.dynamic_values.get((record.table, record.index), word(record, 0xC, True))
        if value in self._dynamic_ids:
            self.dynamic_value_box.current(self._dynamic_ids.index(value))
        else:
            self.dynamic_value_box.set(str(value))

    def choose_dynamic_value(self, event=None):
        index = self.dynamic_record_box.current()
        choice = self.dynamic_value_box.current()
        if 0 <= index < len(self._dynamic_records) and 0 <= choice < len(self._dynamic_ids):
            record = self._dynamic_records[index]
            self.dynamic_values[record.table, record.index] = self._dynamic_ids[choice]
            self.render()

    def render(self):
        if not self.owner.project:
            self.message.set(self.t('no_folder'))
            return
        try:
            size = int(self.width_var.get()), int(self.height_var.get())
            if not all(1 <= n <= 2048 for n in size):
                raise ValueError()
        except ValueError:
            self.message.set(self.t('menu_preview_bad_size'))
            return
        self.update_dynamic_controls()
        texture_records, linked_missing = expand_sprite_sets(self.records, self.owner.project.tables, self.dynamic_values)
        textures = {}
        texture_paths = {}
        ambiguous = []
        errors = []
        editor_names = []
        for name in {r.texture for r in texture_records}:
            editor = getattr(self.owner, '_texture_editor', None)
            image = editor.preview_texture(name) if self.use_texture_editor.get() and editor is not None else None
            if image is not None:
                textures[name] = image
                editor_names.append(name)
                continue
            stem = Path(name).stem.casefold()
            if self.owner.image_path and self.owner.image_path.stem.casefold() == stem and self.owner.image:
                textures[name] = self.owner.image
                texture_paths[name] = self.owner.image_path
                continue
            candidates = self.png_paths.get(stem, [])
            # Prefer the directly selected folder over nested copies of the same atlas.
            direct = [p for p in candidates if p.parent == self.folder]
            candidates = direct or candidates
            if len(candidates) > 1:
                ambiguous.append(name)
            elif candidates:
                try:
                    textures[name] = load_texture(candidates[0], logical_path=name, ps3=self.owner.project.platform == 'ps3', resource_folder=self.folder, context=self.owner.project.context, nto_folder=self.owner.nto_folder)
                    texture_paths[name] = candidates[0]
                except (OSError, ValueError) as error:
                    errors.append(f'{candidates[0]}: {error}')
        self._texture_paths = texture_paths
        enabled = {r.index for r in self.records if self.enabled.get((r.table, r.index), True)}
        profile = build_profile(self.records)
        if profile:
            self.selection_index %= len(profile)
        active = bool(profile and self.selection_check.get())
        context = self.submenu_context() if active else None
        if self.submenu_active and (not context or not context[2]):
            self.submenu_active = False
        self.update_selection_box(profile, context)
        mode = 0x200 if self.submenu_active else 0
        sub_id = context[3] if context else 0
        records = preview_records(self.records, profile, self.selection_index, mode, sub_id) if active else self.records
        records, _ = expand_sprite_sets(records, self.owner.project.tables, self.dynamic_values)
        if records and isinstance(records[0], CaptionRecord):
            selected = self.highlighted_record[1] if self.highlighted_record and self.highlighted_record[0] == self.table.get() else None
            record = next((r for r in records if r.index == selected), None)
            if record is None:
                current = self.owner.texture_var.get()
                record = next((r for r in records if r.texture == current), records[0])
            records = [record]
        self.screen, missing, rotated = compose(records, textures, enabled, size, self.ps2_alpha.get())
        self._rendered_records = list(records)
        if active:
            values = {item.menu_id: self.submenu_state.get((self.table.get(), item.menu_id), 0) for item in profile}
            placed_cursors = draw_cursor(self.screen, self.records, enabled, profile, self.selection_index, textures, self.ps2_alpha.get(), mode=mode, submenu_id=sub_id, values=values)
            self._rendered_records.extend(placed_cursors)
        messages = [self.t('menu_preview_count', shown=len(enabled), total=len(self.records))]
        if editor_names:
            messages.append(self.t('menu_preview_texture_editor_used', names=', '.join(sorted(editor_names))))
        used = sorted({
            texture_paths[r.texture].name
            for r in records
            if r.index in enabled and r.texture in texture_paths
            and r.value('scale_x') and r.value('scale_y')
            and r.value('width') > 0 and r.value('height') > 0
            and abs(r.scalar(0x4C)) <= 0.00001
        }, key=str.casefold)
        self._png_links = {path.name: path for path in texture_paths.values() if path.name in used}
        messages.append(self.t('menu_preview_used', names=', '.join(used) or '—'))
        if missing:
            messages.append(self.t('menu_preview_missing', names=', '.join(missing)))
        if linked_missing:
            messages.append(self.t('linked_missing', names=', '.join(linked_missing)))
        if ambiguous:
            messages.append(self.t('menu_preview_ambiguous', names=', '.join(ambiguous)))
        if rotated:
            messages.append(self.t('menu_preview_rotated', names=', '.join(map(str, rotated))))
        messages.extend(errors)
        self.message.set('\n'.join(messages))
        self.display()

    def schedule_render(self):
        if self._render_job is None:
            self._render_job = self.after(40, self.render_live)

    def render_live(self):
        self._render_job = None
        project = self.owner.project
        self.records = [r for r in project.records if r.table == self.table.get()] if project else []
        self.render()

    def schedule_display(self, event=None):
        if self._display_job is None:
            self._display_job = self.after(30, self.display)

    def fit(self):
        if self.screen is None:
            return
        width, height = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        screen_width, screen_height = self.screen.info.get('coordinate_size', self.screen.size)
        self.zoom = max(0.02, min(max(1, width - 32) / screen_width, max(1, height - 32) / screen_height))
        self.origin = ((width - screen_width * self.zoom) / 2, (height - screen_height * self.zoom) / 2)
        self._fit_pending = False
        self.display()

    def set_zoom(self, value, point=None):
        value = max(0.02, min(64.0, value))
        px, py = point or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        ox, oy = self.origin
        factor = value / self.zoom
        self.origin = (px - (px - ox) * factor, py - (py - oy) * factor)
        self.zoom = value
        self._fit_pending = False
        self.display()

    def zoom_at(self, event, factor):
        self.set_zoom(self.zoom * factor, (event.x, event.y))
        return 'break'

    def wheel(self, event):
        if event.delta:
            self.zoom_at(event, 1.25 if event.delta > 0 else 0.8)
        return 'break'

    def pan_start(self, event):
        self._pan = (event.x, event.y, self.origin)
        self.canvas.configure(cursor='fleur')
        return 'break'

    def pan_move(self, event):
        if self._pan:
            x, y, (ox, oy) = self._pan
            self.origin = (ox + event.x - x, oy + event.y - y)
            self._fit_pending = False
            self.display()
        return 'break'

    def pan_end(self, event):
        self._pan = None
        self.canvas.configure(cursor='')
        return 'break'

    def display(self):
        self._display_job = None
        self.preview_dimensions.configure(text=f'{self.screen.width}×{self.screen.height}' if self.screen is not None else '')
        if self.screen is None:
            return
        width, height = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        if self._fit_pending and min(width, height) > 2:
            self.fit()
            return
        from ui import background
        color = '#ffffff' if self.owner.background_mode == 'light' else '#181d25'
        frame = background(self.screen.size, self.owner.background_mode)
        frame.alpha_composite(self.screen)
        ox, oy = self.origin
        # Allocate only the viewport, even at very large zoom levels.
        scale = self.screen.info.get('render_scale', 1) / self.zoom
        affine = (scale, 0, -ox * scale, 0, scale, -oy * scale)
        view = frame.transform((width, height), Image.Transform.AFFINE, affine, resample=Image.Resampling.NEAREST, fillcolor=color)
        self.photo = ImageTk.PhotoImage(view, master=self)
        self.canvas.delete('all')
        self.canvas.create_image(0, 0, anchor='nw', image=self.photo)
        self.draw_record_outline()
        self.zoom_label.configure(text=f'{self.zoom * 100:.0f}%')

    def record_bounds(self, record):
        width = abs(record.value('width') * record.value('scale_x'))
        height = abs(record.value('height') * record.value('scale_y'))
        if width <= 0 or height <= 0:
            return None
        cx, cy = record_center(record, self.screen.info.get('coordinate_size', self.screen.size))
        return cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2

    def draw_record_outline(self):
        self.canvas.delete('record_outline')
        self.record_values.set('')
        if not self.highlighted_record:
            return
        table, index = self.highlighted_record
        if table != self.table.get():
            return
        selected = next((record for record in self.records if record.index == index), None)
        if selected is not None:
            from ui import format_field
            fields = [('u', 'crop_x_heading'), ('v', 'crop_y_heading'), ('width', 'crop_w_heading'), ('height', 'crop_h_heading'), ('position_x', 'screen_x_heading'), ('position_y', 'screen_y_heading'), ('scale_x', 'scale_x_heading'), ('scale_y', 'scale_y_heading')]
            values = '  '.join(f'{self.t(key)}: {format_field(selected.value(name))}' for name, key in fields)
            rgba = ', '.join(format_field(selected.value(name)) for name in ('red', 'green', 'blue', 'alpha'))
            self.record_values.set(values + '  RGBA: ' + rgba)
        if not self.highlight_region.get() or self.screen is None:
            return
        records = [record for record in self._rendered_records if record.index == index]
        if not records:
            records = [record for record in self.records if record.index == index]
        bounds = [bounds for record in records if (bounds := self.record_bounds(record)) is not None]
        if not bounds:
            return
        left = min(box[0] for box in bounds)
        top = min(box[1] for box in bounds)
        right = max(box[2] for box in bounds)
        bottom = max(box[3] for box in bounds)
        ox, oy = self.origin
        self.canvas.create_rectangle(ox + left * self.zoom, oy + top * self.zoom, ox + right * self.zoom, oy + bottom * self.zoom, outline='#ffd34d', width=2, tags=('record_outline',))

    def destroy(self):
        self.record_tooltip.hide()
        if self._message_trace is not None:
            self.message.trace_remove('write', self._message_trace)
            self._message_trace = None
        if self._render_job is not None:
            self.after_cancel(self._render_job)
            self._render_job = None
        if getattr(self.owner, '_menu_preview_instance', None) is self:
            self.owner._menu_preview_instance = None
        if self._background_trace is not None:
            self.owner.background_var.trace_remove('write', self._background_trace)
            self._background_trace = None
        if self._source_trace is not None:
            self.owner.texture_var.trace_remove('write', self._source_trace)
            self._source_trace = None
        if self._source_refresh_job is not None:
            self.after_cancel(self._source_refresh_job)
            self._source_refresh_job = None
        if self._display_job is not None:
            self.after_cancel(self._display_job)
            self._display_job = None
        super().destroy()
