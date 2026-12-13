"""Layered TXT authoring using the existing SOTC menu renderer."""
import copy
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import math
from dataclasses import fields
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser, font as tkfont

from PIL import Image, ImageDraw, ImageTk
from appearance import ScrollPanel
from searchable_combo import TextEntry
from number_field import DragNumber
from model import load_texture, ps3_module, LayoutError


def renderer():
    name = '_sotc_texture_renderer'
    if name not in sys.modules:
        path = Path(__file__).resolve().parents[1] / 'sotc_menu.py'
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        discover_fonts = module.system_fonts
        module.system_fonts = lru_cache(maxsize=1)(lambda: tuple(discover_fonts()))
    return sys.modules[name]


def setting(value):
    return str(value).lower() if isinstance(value, bool) else str(value)


class TextureDocument:
    def __init__(self, width=512, height=256, name='texture', ps3=False):
        self.globals = {'texture': name, 'canvas_width': str(width), 'canvas_height': str(height), 'alpha': '255' if ps3 else '128', 'color_mode': 'rgba' if ps3 else 'indexed', 'colors': '16'}
        self.globals['strip_width'] = '0'
        if ps3:
            self.globals['mipmaps'] = str(max(width, height).bit_length())
        for field in fields(renderer().Settings):
            if field.name in renderer().STYLE_KEYS and field.name not in self.globals:
                self.globals[field.name] = setting(getattr(renderer().Settings(), field.name))
        self.globals.update(font='Palatino Linotype' if ps3 else 'Lucida Sans Unicode', font_size='28' if ps3 else '13.5', align='center', vertical_align='center', margin_x='0', margin_y='0', outline_width='0', glow_radius='0')
        self.layers = [{'name': 'Layer 1', 'visible': True, 'blocks': []}]

    def snapshot(self):
        return copy.deepcopy({'globals': self.globals, 'layers': self.layers})

    def scale_canvas(self, width, height, parameters):
        core = renderer()
        source = int(self.globals['canvas_width']), int(self.globals['canvas_height'])
        names, sx, sy = core.scale_parameters(source, (width, height), parameters, ('rect', 'points', 'repeat_step', 'stroke_width', 'strip_width'))
        state = self.snapshot()
        targets = [state['globals']] + [block['settings'] for layer in state['layers'] for block in layer['blocks']]
        for target in targets:
            style = core.Settings()
            for key in names & core.SCALE_STYLE_KEYS & target.keys():
                setattr(style, key, core.value_for(key, target[key], style))
            scaled = core.scale_style(style, names, sx, sy)
            style_keys = names & core.SCALE_STYLE_KEYS
            if target is not state['globals']:
                style_keys &= target.keys()
            for key in style_keys:
                target[key] = setting(getattr(scaled, key))
            if 'rect' in names and 'rect' in target:
                x, y, w, h = map(int, target['rect'].split(','))
                left, top = round(x*sx), round(y*sy)
                w, h = round((x+w)*sx)-left, round((y+h)*sy)-top
                if min(w, h) <= 0:
                    raise LayoutError('texture_editor_transfer_empty')
                target['rect'] = f'{left}, {top}, {w}, {h}'
            if 'points' in names and target.get('points'):
                points = [tuple(map(float, pair.split(','))) for pair in target['points'].split(';')]
                target['points'] = '; '.join(f'{x*sx:g}, {y*sy:g}' for x, y in points)
            if 'repeat_step' in names and target.get('repeat_step'):
                dx, dy = map(int, target['repeat_step'].split(','))
                target['repeat_step'] = f'{round(dx*sx)}, {round(dy*sy)}'
            if 'stroke_width' in names and ('stroke_width' in target or target.get('shape') == 'polyline'):
                target['stroke_width'] = str(float(target.get('stroke_width', '1'))*min(sx, sy))
            if 'strip_width' in names and 'strip_width' in target:
                target['strip_width'] = str(round(int(target['strip_width'])*sx))
        state['globals'].update(canvas_width=str(width), canvas_height=str(height))
        self.restore(state)

    def restore(self, state):
        self.globals = copy.deepcopy(state['globals'])
        self.globals.setdefault('strip_width', '0')
        self.globals.pop('background', None)
        self.layers = copy.deepcopy(state['layers'])

    def blocks(self):
        # Layers are stored from bottom to top. A higher visible variant wins.
        result = {}
        for layer in self.layers:
            if layer['visible']:
                for block in layer['blocks']:
                    key = block['name'].casefold()
                    result.pop(key, None)
                    result[key] = block
        return list(result.values())

    def txt(self):
        lines = []
        groups = {'font', 'antialias', 'color', 'vertical_align', 'line_spacing', 'outline_width', 'wrap'}
        for key, value in self.globals.items():
            if key in groups:
                lines.append('')
            lines.append(f'{key} = {value}')
        for block in self.blocks():
            lines.extend(('', '[' + block['name'] + ']'))
            lines.extend(f'{key} = {value}' for key, value in block['settings'].items())
            shape = block['settings'].get('shape', '')
            if not shape or shape == 'bitmap':
                lines.extend(('pixels =' if shape == 'bitmap' else 'text =', block['text']))
        return '\n'.join(lines) + '\n'

    def image(self, base, preview=False):
        if not self.blocks():
            return Image.new('RGBA', (int(self.globals['canvas_width']), int(self.globals['canvas_height'])))
        contents = re.sub(r'^mipmaps = .*$', '', self.txt(), flags=re.M)
        menu = renderer().read_text(base / 'texture.txt', contents=contents)
        if preview:
            menu.strip_width = 0
        image = renderer().render_menu(menu, base, True)
        alpha = int(self.globals['alpha'])
        if preview:
            image = image.convert('RGBA')
        if preview and alpha != 255:
            image.putalpha(image.getchannel('A').point([min(255, round(value * 255 / alpha)) if alpha else 0 for value in range(256)]))
        return image

    @classmethod
    def from_txt(cls, contents):
        renderer().read_text(Path('texture.txt'), contents=re.sub(r'^mipmaps = .*$', '', contents, flags=re.M))
        result = cls()
        result.globals = {}
        blocks = result.layers[0]['blocks']
        current = None
        text = False
        for line in contents.splitlines():
            match = re.fullmatch(r'\[([^\]]+)\].*', line.strip())
            if match:
                current = {'name': match[1], 'settings': {}, 'text': ''}
                blocks.append(current)
                text = False
            elif text:
                current['text'] += line + '\n'
            elif line.strip() and not line.lstrip().startswith(('#', ';')):
                key, sep, value = line.partition('=')
                if not sep:
                    raise LayoutError('texture_editor_invalid_assignment')
                key, value = key.strip(), value.strip()
                if current is not None and key in ('text', 'pixels'):
                    text = True
                else:
                    (result.globals if current is None else current['settings'])[key] = value
        for block in blocks:
            block['text'] = block['text'].strip('\n')
        result.globals.setdefault('strip_width', '0')
        # Use the shared parser as the format authority, including shape validation.
        return result


OPTIONS = {
    'packing': ('none', 'split'),
    'align': ('left', 'center', 'right'), 'vertical_align': ('top', 'center', 'bottom'),
    'antialias': ('smooth', 'sharp', 'crisp', 'strong', 'none'), 'glow_mode': ('distance', 'gaussian', 'contour'),
    'line_spacing_mode': ('bounds', 'baseline'), 'overflow': ('error', 'shrink'),
    'color_mode': ('rgba', 'indexed'), 'shape': ('', 'rectangle', 'polyline', 'polygon', 'bitmap'),
}
SHAPE_KEYS = ['shape', 'points', 'stroke_width', 'repeat', 'repeat_step', 'pixel_palette']


class TextureEditor(ttk.Frame):
    def __init__(self, owner):
        super().__init__(owner.preview_notebook)
        self.owner = owner
        self.doc = TextureDocument()
        self.global_baseline = dict(self.doc.globals)
        self.source = None
        self.source_path = None
        self.source_logical_size = None
        self.frame_records = []
        self.layer_index = 0
        self.block_index = None
        self.base = Path.cwd()
        self.txt_path = None
        self.dirty = False
        self.history, self.future = [], []
        self.saved = self.doc.snapshot()
        self.pending = None
        self._render_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='SotcTextureRender')
        self._render_future = None
        self._render_poll = None
        self._render_revision = 0
        self._closed = False
        self.inline = None
        self.zoom = 2.0
        self.origin = 48
        self.drag = None
        self.drawing_points = []
        self.source_raw_alpha = False
        self.font_names = sorted(tkfont.families(owner), key=str.casefold)
        self.refreshing = False
        self.photo = None
        self.result = None
        self.view_values = [self.t(key) for key in ('result', 'original', 'overlay')]
        self.scope_values = [self.t(key) for key in ('entry', 'globals')]
        self.tool_ids = ('select', 'text', 'rectangle', 'polyline', 'polygon', 'bitmap')
        self.tool_values = [self.t(key) for key in self.tool_ids]
        self.mode = tk.StringVar(value=self.t('overlay'))
        self.opacity = tk.DoubleVar(value=0.35)
        self.frames = tk.BooleanVar(value=True)
        self.tool = tk.StringVar(value=self.t('select'))
        self.scope = tk.StringVar(value=self.t('entry'))
        self.message = tk.StringVar()
        self.name = tk.StringVar()
        self._build()
        self.doc.layers[0]['name'] = self.t('default_layer')
        owner.preview_notebook.add(self, text=self.t('tab'))
        owner.preview_notebook.bind('<<NotebookTabChanged>>', self.tab_changed, add='+')
        owner.bind('<<ThemeChanged>>', lambda event: self.draw(), add='+')
        self.refresh()

    def t(self, key, **values):
        return self.owner.t('texture_editor_' + key, **values)

    def tool_kind(self):
        return self.tool_ids[self.tool_values.index(self.tool.get())]

    def relabel(self):
        mode = self.view_values.index(self.mode.get())
        scope = self.scope_values.index(self.scope.get())
        tool = self.tool_values.index(self.tool.get())
        self.view_values = [self.t(key) for key in ('result', 'original', 'overlay')]
        self.scope_values = [self.t(key) for key in ('entry', 'globals')]
        self.tool_values = [self.t(key) for key in self.tool_ids]
        for box, variable, values, index in ((self.view_box, self.mode, self.view_values, mode), (self.scope_box, self.scope, self.scope_values, scope), (self.tool_box, self.tool, self.tool_values, tool)):
            box.configure(values=values)
            variable.set(values[index])
        self.owner.preview_notebook.tab(self, text=self.t('tab'))
        self.layers.heading('#0', text=self.t('layer'))
        self.layers.heading('visible', text=self.t('visible'))
        self.text.configure(background=self.owner.palette['field'], foreground=self.owner.palette['text'], insertbackground=self.owner.palette['text'])
        self.canvas.configure(background=self.owner.palette['canvas'])
        self.show_properties()
        self.schedule_render()

    def active(self):
        return self.owner.preview_notebook.select() == str(self)

    def _build(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill='x', pady=4)
        buttons = []
        actions = [('new', self.new), ('open', self.open), ('save_txt', self.save_txt), ('save_project', self.save_project), ('export_image', self.export_image), ('auto_scale', self.auto_scale)]
        for label, action in actions:
            buttons.append(ttk.Button(toolbar, textvariable=self.owner.localized('texture_editor_' + label), command=action))
        toolbar.bind('<Configure>', lambda event: self.wrap_toolbar(toolbar, buttons, event.width))
        panes = tk.PanedWindow(self, orient='horizontal', opaqueresize=True, sashwidth=7, sashrelief='flat', background=self.owner.palette['background'], borderwidth=0)
        panes.pack(fill='both', expand=True)
        left, middle = ttk.Frame(panes), ttk.Frame(panes)
        self.properties = ScrollPanel(panes)
        left.pack_propagate(False)
        panes.add(left, width=240, minsize=0, stretch='never')
        panes.add(middle, minsize=0, stretch='always')
        panes.add(self.properties, width=330, minsize=0, stretch='never')
        self.view_box = ttk.Combobox(left, textvariable=self.mode, state='readonly', values=self.view_values)
        self.view_box.pack(fill='x')
        self.mode.trace_add('write', lambda *_: self.draw())
        ttk.Label(left, textvariable=self.owner.localized('texture_editor_opacity')).pack(anchor='w')
        ttk.Scale(left, variable=self.opacity, from_=0, to=1, command=lambda value: self.draw()).pack(fill='x')
        flags = ttk.Frame(left)
        flags.pack(fill='x')
        ttk.Checkbutton(flags, textvariable=self.owner.localized('texture_editor_frames'), variable=self.frames, command=self.draw).pack(side='left')
        self.canvas_dimensions = ttk.Label(flags)
        self.canvas_dimensions.pack(side='left', padx=6)
        ttk.Label(left, textvariable=self.owner.localized('texture_editor_layers')).pack(anchor='w', pady=(8, 2))
        self.layers = ttk.Treeview(left, columns=('visible',), show='tree headings', height=5, selectmode='browse')
        self.layers.heading('#0', text=self.t('layer'))
        self.layers.heading('visible', text=self.t('visible'))
        self.layers.column('#0', width=150, minwidth=80)
        self.layers.column('visible', width=44, stretch=False)
        self.layers.pack(fill='x')
        self.layers.bind('<<TreeviewSelect>>', self.select_layer)
        self.layers.bind('<Button-1>', self.toggle_layer)
        self.layers.bind('<Double-1>', lambda event: self.rename_layer())
        bar = ttk.Frame(left)
        bar.pack(fill='x')
        for label, action in [('+', self.add_layer), ('−', self.delete_layer), ('↑', lambda: self.move_layer(1)), ('↓', lambda: self.move_layer(-1))]:
            ttk.Button(bar, text=label, width=3, command=action).pack(side='left')
        ttk.Label(left, textvariable=self.owner.localized('texture_editor_blocks')).pack(anchor='w', pady=(8, 2))
        self.blocks = ttk.Treeview(left, show='tree', selectmode='browse')
        self.blocks.column('#0', width=180, minwidth=80)
        scroll = ttk.Scrollbar(left, command=self.blocks.yview)
        self.blocks.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.blocks.pack(fill='both', expand=True)
        self.blocks.bind('<<TreeviewSelect>>', self.select_block)
        self.blocks.bind('<Delete>', lambda event: self.delete_block())
        self.blocks.bind('<Button-3>', self.block_popup)
        bar = ttk.Frame(left)
        bar.pack(fill='x')
        for label, action in [('+', self.add_block), ('copy', self.copy_block), ('delete', self.delete_block)]:
            options = {'text': '+'} if label == '+' else {'textvariable': self.owner.localized('texture_editor_' + label)}
            ttk.Button(bar, command=action, **options).pack(side='left')
        bar = ttk.Frame(middle)
        bar.pack(fill='x')
        self.tool_box = ttk.Combobox(bar, textvariable=self.tool, state='readonly', width=16, values=self.tool_values)
        self.tool_box.pack(side='left')
        self.tool_box.bind('<<ComboboxSelected>>', lambda event: self.cancel_drawing())
        for label, action in [('−', lambda: self.change_zoom(0.8)), ('+', lambda: self.change_zoom(1.25)), ('1:1', lambda: self.change_zoom(1 / self.zoom)), (self.t('fit'), self.fit), ('↶', self.undo), ('↷', self.redo)]:
            options = {'textvariable': self.owner.localized('texture_editor_fit')} if label == self.t('fit') else {'text': label}
            ttk.Button(bar, width=7, command=action, **options).pack(side='left')
        transfer = ttk.Button(bar, textvariable=self.owner.localized('texture_editor_table_to_txt'), command=self.table_to_txt)
        transfer.pack(side='left', padx=4)
        self.canvas = tk.Canvas(middle, background=self.owner.palette['canvas'], highlightthickness=0, confine=False)
        xs = ttk.Scrollbar(middle, orient='horizontal', command=lambda *args: self.scroll('x', *args))
        ys = ttk.Scrollbar(middle, orient='vertical', command=lambda *args: self.scroll('y', *args))
        self.canvas.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        xs.pack(side='bottom', fill='x')
        ys.pack(side='right', fill='y')
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Button-1>', self.pointer_down)
        self.canvas.bind('<Button-3>', self.block_popup)
        self.canvas.bind('<B1-Motion>', self.pointer_move)
        self.canvas.bind('<ButtonRelease-1>', self.pointer_up)
        self.canvas.bind('<Double-1>', self.inline_edit)
        self.canvas.bind('<ButtonPress-2>', lambda event: self.canvas.scan_mark(event.x, event.y))
        self.canvas.bind('<B2-Motion>', self.pan_move)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Configure>', lambda event: self.draw())
        self.canvas.bind('<Delete>', lambda event: self.delete_block())
        self.canvas.bind('<Escape>', lambda event: self.cancel_drawing())
        self.canvas.bind('<KeyPress-b>', lambda event: self.original_on())
        self.canvas.bind('<KeyRelease-b>', lambda event: self.original_off())
        right = self.properties.body
        self.scope_box = ttk.Combobox(right, textvariable=self.scope, state='readonly', values=self.scope_values)
        self.scope_box.pack(fill='x')
        self.scope.trace_add('write', lambda *_: self.show_properties())
        ttk.Label(right, textvariable=self.owner.localized('texture_editor_name')).pack(anchor='w')
        self.name_entry = TextEntry(right, textvariable=self.name)
        self.name_entry.pack(fill='x')
        self.name_entry.bind('<Return>', self.rename_block)
        self.name_entry.bind('<FocusOut>', self.rename_block)
        ttk.Label(right, textvariable=self.owner.localized('texture_editor_text_pixels')).pack(anchor='w')
        self.text = tk.Text(right, height=5, wrap='word', undo=False, exportselection=False, background=self.owner.palette['field'], foreground=self.owner.palette['text'], insertbackground=self.owner.palette['text'])
        self.text.pack(fill='x')
        self.text.bind('<<Modified>>', self.text_changed)
        self.text.bind('<Control-KeyPress>', self.text_shortcut)
        self.parameter_rows = ttk.Frame(right)
        self.parameter_rows.pack(fill='x', pady=6)
        self.properties.bind_wheel()

        problems = ttk.Frame(self)
        problems.pack(fill='x')
        ttk.Label(problems, textvariable=self.owner.localized('texture_editor_problems')).pack(side='left', padx=(4, 8))
        ttk.Label(problems, textvariable=self.message, anchor='w').pack(fill='x', expand=True)

    def text_shortcut(self, event):
        key = {65: 'a', 67: 'c', 86: 'v', 88: 'x', 89: 'y', 90: 'z'}.get(event.keycode, event.keysym.lower())
        widget = event.widget
        if key == 'a':
            widget.tag_add('sel', '1.0', 'end-1c')
        elif key in ('z', 'y'):
            return self.redo() if key == 'y' or event.state & 1 else self.undo()
        elif key in ('c', 'x', 'v'):
            widget.event_generate({'c': '<<Copy>>', 'x': '<<Cut>>', 'v': '<<Paste>>'}[key])
        else:
            return
        return 'break'

    def auto_scale(self):
        self.finish_inline()
        window = tk.Toplevel(self)
        window.title(self.t('auto_scale'))
        window.transient(self.owner)
        window.resizable(False, False)
        panel = ttk.Frame(window, padding=12)
        panel.pack(fill='both', expand=True)
        width = tk.StringVar(value=self.doc.globals['canvas_width'])
        height = tk.StringVar(value=self.doc.globals['canvas_height'])
        for row, (key, variable) in enumerate((('canvas_width', width), ('canvas_height', height))):
            ttk.Label(panel, text=key).grid(row=row, column=0, sticky='w', pady=3)
            TextEntry(panel, textvariable=variable, width=12).grid(row=row, column=1, sticky='ew', pady=3)
        ttk.Label(panel, text=self.t('scale_parameters')).grid(row=2, column=0, columnspan=2, sticky='w', pady=(8, 4))
        keys = ['rect', 'points', 'repeat_step', *sorted(renderer().SCALE_STYLE_KEYS), 'stroke_width', 'strip_width']
        chosen = {key: tk.BooleanVar(value=True) for key in keys}
        choices = ttk.Frame(panel)
        choices.grid(row=3, column=0, columnspan=2, sticky='ew')
        for index, key in enumerate(keys):
            ttk.Checkbutton(choices, text=key, variable=chosen[key]).grid(row=index//2, column=index%2, sticky='w', padx=(0, 12))
        problem = tk.StringVar()
        ttk.Label(panel, textvariable=problem, wraplength=360).grid(row=4, column=0, columnspan=2, sticky='ew', pady=5)
        def apply():
            try:
                before = self.doc.snapshot()
                parameters = ','.join(key for key, variable in chosen.items() if variable.get())
                self.doc.scale_canvas(int(width.get()), int(height.get()), parameters)
            except (ValueError, KeyError, OverflowError) as error:
                problem.set(self.owner.error_text(error))
                return
            self.changed(before)
            self.refresh()
            window.destroy()
        buttons = ttk.Frame(panel)
        buttons.grid(row=5, column=0, columnspan=2, sticky='e')
        ttk.Button(buttons, text=self.t('scale_apply'), command=apply).pack(side='left', padx=4)
        ttk.Button(buttons, text=self.t('scale_cancel'), command=window.destroy).pack(side='left')
        window.bind('<Return>', lambda event: apply())
        window.bind('<Escape>', lambda event: window.destroy())
        window.grab_set()

    def wrap_toolbar(self, toolbar, buttons, width):
        columns = max(1, width // max(button.winfo_reqwidth()+4 for button in buttons))
        for i, button in enumerate(buttons):
            button.grid(row=i//columns, column=i%columns, padx=2, pady=2, sticky='ew')

    def tab_changed(self, event=None):
        if self.active() and self.source is None and self.owner.image is not None and not self.dirty:
            self.new()
        elif self.active():
            self.sync_frames()

    def confirm_discard(self):
        return not self.dirty or messagebox.askyesno(self.t('tab'), self.t('discard'), parent=self)

    def new(self):
        if self.owner.image is None:
            self.message.set(self.t('need_texture'))
            return
        if not self.confirm_discard():
            return
        self.finish_inline()
        self.cancel_drawing()
        image = self.owner.image.copy().convert('RGBA')
        native = self.owner.project is not None and self.owner.project.platform == 'ps3'
        raw = self.owner.image.info.get('ps3_raw_alpha', False) if native else self.owner.alpha_var.get()
        self.source_raw_alpha = raw
        if raw:
            image.putalpha(image.getchannel('A').point([min(255, round(a * 255 / 128)) for a in range(256)]))
        logical = self.owner.image.info.get('logical_size', image.size)
        self.source_logical_size = logical
        self.source, self.source_path = image, self.owner.image_path
        self.frame_records = []
        for record in self.owner.project.for_texture(self.owner.texture_var.get()) if self.owner.project else []:
            u, v, w, h = record.rect
            rect = tuple(round(value * ratio) for value, ratio in zip((u, v, w, h),
                        (image.width / logical[0], image.height / logical[1]) * 2))
            self.frame_records.append((rect, f'{record.table}_{record.index}'))
        self.doc = TextureDocument(*image.size, self.source_path.stem if self.source_path else 'texture', native)
        self.global_baseline = dict(self.doc.globals)
        self.doc.layers[0]['name'] = self.t('default_layer')
        self.base = self.source_path.parent if self.source_path else Path.cwd()
        self.txt_path = None
        self.layer_index, self.block_index = 0, None
        self.history.clear()
        self.future.clear()
        self.saved = self.doc.snapshot()
        self.dirty = False
        self.refresh()
        self.after_idle(self.fit)

    def changed(self, before):
        if before == self.doc.snapshot():
            return
        self.history.append(before)
        del self.history[:-100]
        self.future.clear()
        self.dirty = self.doc.snapshot() != self.saved
        self.schedule_render()

    def undo(self, event=None):
        self.finish_inline()
        if self.history and isinstance(self.history[-1], tuple):
            marker = self.history[-1]
            if self.owner.history and self.owner.history[-1] is marker[1]:
                self.history.pop()
                self.future.append(marker)
                self.owner.future.append(self.owner.history.pop())
                self.owner.restore_history(marker[1])
            elif any(change is marker[1] for change in self.owner.future):
                self.future.append(self.history.pop())
                return self.undo()
            else:
                self.transfer_error(LayoutError('texture_editor_transfer_history'))
            return 'break'
        if self.history:
            self.future.append(self.doc.snapshot())
            self.doc.restore(self.history.pop())
            self.after_restore()
        return 'break'

    def redo(self, event=None):
        self.finish_inline()
        if self.future and isinstance(self.future[-1], tuple):
            marker = self.future[-1]
            if self.owner.future and self.owner.future[-1] is marker[1]:
                self.future.pop()
                self.history.append(marker)
                self.owner.history.append(self.owner.future.pop())
                self.owner.restore_history(marker[1], after=True)
            elif any(change is marker[1] for change in self.owner.history):
                self.history.append(self.future.pop())
                return self.redo()
            else:
                self.transfer_error(LayoutError('texture_editor_transfer_history'))
            return 'break'
        if self.future:
            self.history.append(self.doc.snapshot())
            self.doc.restore(self.future.pop())
            self.after_restore()
        return 'break'

    def after_restore(self):
        self.layer_index = min(self.layer_index, len(self.doc.layers) - 1)
        if self.block_index is not None and self.block_index >= len(self.doc.layers[self.layer_index]['blocks']):
            self.block_index = None
        self.dirty = self.doc.snapshot() != self.saved
        self.refresh()

    def refresh(self, rerender=True):
        self.refreshing = True
        self.layers.delete(*self.layers.get_children())
        for i in reversed(range(len(self.doc.layers))):
            layer = self.doc.layers[i]
            self.layers.insert('', 'end', iid=str(i), text=layer['name'], values=('✓' if layer['visible'] else '',))
        self.layers.selection_set(str(self.layer_index))
        self.refresh_blocks()
        self.refreshing = False
        self.show_properties()
        if rerender:
            self.schedule_render()
        else:
            self.draw()

    def refresh_blocks(self):
        self.blocks.delete(*self.blocks.get_children())
        for i, block in enumerate(self.doc.layers[self.layer_index]['blocks']):
            self.blocks.insert('', 'end', iid=str(i), text=block['name'])
        if self.block_index is not None and self.blocks.exists(str(self.block_index)):
            self.blocks.selection_set(str(self.block_index))

    def block(self):
        blocks = self.doc.layers[self.layer_index]['blocks']
        return blocks[self.block_index] if self.block_index is not None and self.block_index < len(blocks) else None

    def select_layer(self, event=None):
        if self.refreshing or not self.layers.selection():
            return
        index = int(self.layers.selection()[0])
        if index != self.layer_index:
            self.finish_inline()
            self.layer_index, self.block_index = index, None
            self.refreshing = True
            self.refresh_blocks()
            self.refreshing = False
            self.show_properties()
            self.draw()

    def select_block(self, event=None):
        if self.refreshing or not self.blocks.selection():
            return
        if self.block_index == int(self.blocks.selection()[0]):
            return
        self.finish_inline()
        self.block_index = int(self.blocks.selection()[0])
        self.scope.set(self.t('entry'))
        self.draw()

    def toggle_layer(self, event):
        if self.layers.identify_column(event.x) != '#1':
            return
        row = self.layers.identify_row(event.y)
        if row:
            before = self.doc.snapshot()
            self.doc.layers[int(row)]['visible'] = not self.doc.layers[int(row)]['visible']
            self.changed(before)
            self.refresh()
        return 'break'

    def add_layer(self):
        name = simpledialog.askstring(self.t('layer'), self.t('layer_name'), parent=self)
        if name:
            before = self.doc.snapshot()
            self.doc.layers.append({'name': name, 'visible': True, 'blocks': []})
            self.layer_index, self.block_index = len(self.doc.layers) - 1, None
            self.changed(before)
            self.refresh()

    def rename_layer(self):
        name = simpledialog.askstring(self.t('layer'), self.t('layer_name'), initialvalue=self.doc.layers[self.layer_index]['name'], parent=self)
        if name:
            before = self.doc.snapshot()
            self.doc.layers[self.layer_index]['name'] = name
            self.changed(before)
            self.refresh()

    def delete_layer(self):
        before = self.doc.snapshot()
        self.doc.layers.pop(self.layer_index)
        if not self.doc.layers:
            self.doc.layers.append({'name': self.t('default_layer'), 'visible': True, 'blocks': []})
        self.layer_index, self.block_index = 0, None
        self.changed(before)
        self.refresh()

    def move_layer(self, direction):
        target = self.layer_index + direction
        if 0 <= target < len(self.doc.layers):
            before = self.doc.snapshot()
            self.doc.layers[self.layer_index], self.doc.layers[target] = self.doc.layers[target], self.doc.layers[self.layer_index]
            self.layer_index = target
            self.changed(before)
            self.refresh()

    def add_block(self, rect=None, name=None, points=None):
        if rect is None:
            width, height = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
            rect = (0, 0, min(160, width), min(48, height))
        cw, ch = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
        x, y, w, h = rect
        x, y = max(0, min(round(x), cw-1)), max(0, min(round(y), ch-1))
        rect = (x, y, max(1, min(round(w), cw-x)), max(1, min(round(h), ch-y)))
        blocks = self.doc.layers[self.layer_index]['blocks']
        if name is None:
            index = 1
            names = {b['name'].casefold() for layer in self.doc.layers for b in layer['blocks']}
            while f'text_{index}' in names:
                index += 1
            name = f'text_{index}'
        existing = next((i for i, b in enumerate(blocks) if b['name'].casefold() == name.casefold()), None)
        if existing is not None:
            self.block_index = existing
            self.refresh()
            return
        before = self.doc.snapshot()
        block = {'name': name, 'settings': {'rect': ', '.join(map(str, rect))}, 'text': ''}
        kind = self.tool_kind()
        if kind in ('rectangle', 'polyline', 'polygon', 'bitmap'):
            block['settings']['shape'] = kind
            if kind in ('polyline', 'polygon'):
                w, h = rect[2:]
                block['settings']['points'] = points or f'0,0; {max(1, w - 1)},0; {max(1, w - 1)},{max(1, h - 1)}'
                if kind == 'polyline':
                    block['settings']['stroke_width'] = '1'
            elif kind == 'bitmap':
                block['settings']['pixel_palette'] = '#00000000; #FFFFFFFF'
                block['text'] = '1111\n1..1\n1..1\n1111'
        blocks.append(block)
        self.block_index = len(blocks) - 1
        self.changed(before)
        self.refresh()

    def copy_block(self):
        block = self.block()
        if block:
            name = simpledialog.askstring(self.t('copy_entry'), self.t('copy_name'), initialvalue=block['name'] + '_copy', parent=self)
            if name and self.valid_name(name, exclude_current=False):
                before = self.doc.snapshot()
                self.doc.layers[self.layer_index]['blocks'].append(copy.deepcopy(block))
                self.block_index = len(self.doc.layers[self.layer_index]['blocks']) - 1
                self.block()['name'] = name
                self.changed(before)
                self.refresh()

    def delete_block(self):
        if self.block() is not None:
            before = self.doc.snapshot()
            self.doc.layers[self.layer_index]['blocks'].pop(self.block_index)
            self.block_index = None
            self.changed(before)
            self.refresh()

    def valid_name(self, name, exclude_current=True):
        if not name.strip() or any(char in name for char in '[]\r\n'):
            self.message.set(self.t('invalid_name'))
            return False
        for i, block in enumerate(self.doc.layers[self.layer_index]['blocks']):
            if (not exclude_current or i != self.block_index) and block['name'].casefold() == name.casefold():
                self.message.set(self.t('duplicate_name'))
                return False
        return True

    def rename_block(self, event=None):
        block = self.block()
        if block and self.valid_name(self.name.get()):
            before = self.doc.snapshot()
            block['name'] = self.name.get()
            self.changed(before)
            self.refresh_blocks()

    def show_properties(self):
        self.refreshing = True
        block = self.block()
        self.name.set(block['name'] if block else '')
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', block['text'] if block else '')
        self.text.edit_modified(False)
        self.text.configure(state='normal' if block else 'disabled')
        self.name_entry.configure(state='normal' if block else 'disabled')
        common = self.scope.get() == self.scope_values[1]
        target = self.doc.globals if common else block['settings'] if block else {}
        keys = list(self.doc.globals) if common else ['rect', *[f.name for f in fields(renderer().Settings) if f.name not in ('canvas_width', 'canvas_height', 'alpha', 'color_mode', 'background')], *SHAPE_KEYS]
        continuations = ('', *[b['name'] for b in self.doc.blocks() if block and b['name'].casefold() != block['name'].casefold() and not b['settings'].get('shape')])
        signature = (common, tuple(keys), bool(block or common), continuations)
        if signature == getattr(self, '_property_signature', None):
            for key, (variable, entry, label) in self.property_fields.items():
                value = target.get(key, self.doc.globals.get(key, ''))
                if variable.get() != value:
                    if isinstance(entry, DragNumber):
                        entry.set_value(value)
                    else:
                        variable.set(value)
                inherited = key not in target
                label.configure(foreground=self.owner.palette['muted'] if inherited else self.owner.palette['text'])
                if key in self.parameter_views:
                    unchanged = value == self.global_baseline.get(key) if common else inherited
                    self.parameter_views[key][1].configure(text='·' if unchanged else '↩')
            self.refreshing = False
            return
        self._property_signature = signature
        self.parameter_views = {}
        self.property_fields = {}
        for child in self.parameter_rows.winfo_children():
            child.destroy()
        if not common and not block:
            ttk.Label(self.parameter_rows, text=self.t('select_entry')).pack(anchor='w')
        else:
            for key in dict.fromkeys(keys):
                row = ttk.Frame(self.parameter_rows)
                row.pack(fill='x', pady=2)
                inherited = key not in target
                label = ttk.Label(row, text=key, width=4 if key == 'rect' else 18, foreground=self.owner.palette['muted'] if inherited else self.owner.palette['text'])
                label.pack(side='left')
                value = target.get(key, self.doc.globals.get(key, ''))
                variable = tk.StringVar(value=value)
                options = continuations if key == 'continue_to' else OPTIONS.get(key)
                if key in ('font', 'button_font'):
                    options = self.font_names
                if value in ('true', 'false'):
                    options = ('true', 'false')
                if key == 'rect':
                    entry = self.make_rect(row, variable)
                elif options:
                    entry = ttk.Combobox(row, textvariable=variable, values=options, width=12)
                elif self.numeric_key(key):
                    entry = self.make_number(row, key, variable, common)
                else:
                    entry = TextEntry(row, textvariable=variable, width=14)
                self.property_fields[key] = variable, entry, label
                entry.pack(side='left', fill='x', expand=True)
                entry.bind('<KeyRelease>', lambda event, k=key, v=variable, c=common: self.parameter_changed(k, v.get(), c))
                entry.bind('<FocusOut>', lambda event, k=key, v=variable, c=common: self.parameter_changed(k, v.get(), c))
                entry.bind('<<ComboboxSelected>>', lambda event, k=key, v=variable, c=common: self.parameter_changed(k, v.get(), c))
                if key == 'font' or key == 'button_font':
                    ttk.Button(row, text='…', width=2, command=lambda k=key, c=common: self.font_file(k, c)).pack(side='left')
                if key in ('color', 'outline_color', 'glow_color'):
                    ttk.Button(row, text='…', width=2, command=lambda k=key, c=common: self.choose_color(k, c)).pack(side='left')
                if common or key != 'rect':
                    unchanged = value == self.global_baseline.get(key) if common else inherited
                    reset = ttk.Button(row, text='·' if unchanged else '↩', width=2, command=lambda k=key, c=common: self.reset_parameter(k, c))
                    reset.pack(side='left')
                    self.parameter_views[key] = label, reset
        self.refreshing = False
        self.properties.bind_wheel()

    def parameter_changed(self, key, value, common):
        if self.refreshing:
            return
        block = self.block()
        if not common and block is None:
            return
        before = self.doc.snapshot()
        (self.doc.globals if common else block['settings'])[key] = value
        if key in self.parameter_views:
            label, reset = self.parameter_views[key]
            label.configure(foreground=self.owner.palette['text'])
            reset.configure(text='↩')
        if getattr(self, '_number_before', None) is None:
            self.changed(before)
        else:
            self.dirty = self.doc.snapshot() != self.saved
            self.schedule_render()

    def numeric_key(self, key):
        value = getattr(renderer().Settings(), key, None)
        return type(value) in (int, float) or key in ('mipmaps', 'strip_width', 'repeat', 'stroke_width')

    def make_number(self, parent, key, variable, common, part=None, display=None):
        integer = part is not None or type(getattr(renderer().Settings(), key, None)) is int or key in ('mipmaps', 'strip_width', 'repeat')
        def begin():
            self._number_before = self.doc.snapshot()
            return True
        def change(value):
            if part is not None:
                values = [int(value.strip()) for value in variable.get().split(',')]
                values[part] = max(1 if part > 1 else 0, round(value))
                text = ', '.join(map(str, values))
                variable.set(text)
                self.parameter_changed(key, text, common)
                return True
            if key == 'alpha':
                value = max(0, min(255, value))
            elif key in ('canvas_width', 'canvas_height', 'mipmaps', 'repeat'):
                value = max(1, value)
            elif key in ('font_size', 'min_font_size', 'font_scale_x', 'stroke_width'):
                value = max(0.1, value)
            elif key not in ('margin_x', 'margin_y', 'line_spacing', 'letter_spacing', 'button_offset_y'):
                value = max(0, value)
            text = str(round(value)) if integer else format(value, '.6g')
            variable.set(text)
            self.parameter_changed(key, text, common)
            return True
        def finish():
            before, self._number_before = self._number_before, None
            self.changed(before)
        def cancel():
            before, self._number_before = self._number_before, None
            self.doc.restore(before)
            self.dirty = self.doc.snapshot() != self.saved
            self.show_properties()
            self.schedule_render()
        return DragNumber(parent, textvariable=display if display is not None else variable, width=4 if part is not None else 14, step=1 if integer else 0.1, begin=begin, change=change, finish=finish, cancel=cancel, undo=self.undo, redo=self.redo)

    def make_rect(self, parent, variable):
        frame = ttk.Frame(parent)
        parts = [tk.StringVar() for _ in range(4)]
        def sync(*args):
            values = variable.get().split(',')
            for value, item in zip(values, parts):
                item.set(value.strip())
        def commit(index):
            try:
                values = [int(value.strip()) for value in variable.get().split(',')]
                values[index] = max(1 if index > 1 else 0, int(parts[index].get()))
            except ValueError:
                return
            variable.set(', '.join(map(str, values)))
            self.parameter_changed('rect', variable.get(), False)
        sync()
        trace = variable.trace_add('write', sync)
        frame.bind('<Destroy>', lambda event: variable.trace_remove('write', trace) if event.widget is frame else None)
        for i, label in enumerate(('X', 'Y', 'W', 'H')):
            column = ttk.Frame(frame)
            column.pack(side='left', fill='x', expand=True)
            ttk.Label(column, text=label).pack()
            entry = self.make_number(column, 'rect', variable, False, part=i, display=parts[i])
            entry.pack(fill='x')
            entry.bind('<KeyRelease>', lambda event, index=i: commit(index))
            entry.bind('<FocusOut>', lambda event, index=i: commit(index))
        return frame

    def transfer_context(self):
        record = self.owner.selected
        block = self.block()
        if record is None or block is None:
            raise LayoutError('texture_editor_transfer_selection')
        stem = Path(record.texture).stem.casefold()
        if Path(self.doc.globals.get('texture', '')).stem.casefold() != stem:
            raise LayoutError('texture_editor_transfer_texture')
        canvas = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
        logical = None
        if self.owner.image is not None and self.owner.image_path and self.owner.image_path.stem.casefold() == stem:
            logical = self.owner.image.info.get('logical_size', self.owner.image.size)
        elif self.source_path and self.source_path.stem.casefold() == stem:
            logical = self.source_logical_size
        if logical is None or min(*canvas, *logical) <= 0:
            raise LayoutError('texture_editor_transfer_dimensions')
        return record, block, canvas, logical

    def transfer_error(self, error):
        self.message.set(self.owner.error_text(error))
        self.owner.status.set(self.owner.error_text(error))

    def transfer_strip_rect(self, rect, unpack=False):
        strip = int(self.doc.globals.get('strip_width', '0'))
        if not strip:
            return rect
        width, height = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
        if strip < 1 or strip > width:
            raise LayoutError('texture_editor_transfer_dimensions')
        x, y, w, h = rect
        if not all(math.isfinite(value) for value in rect) or min(w, h) <= 0:
            raise LayoutError('texture_editor_transfer_empty')
        pieces = []
        source_area = 0
        for i, left in enumerate(range(0, width, strip)):
            span = min(strip, width - left)
            bx, by = (0, i * height) if unpack else (left, 0)
            x0, y0 = max(x, bx), max(y, by)
            x1, y1 = min(x + w, bx + span), min(y + h, by + height)
            if x1 <= x0 or y1 <= y0:
                continue
            source_area += (x1 - x0) * (y1 - y0)
            dx, dy = (left, -i * height) if unpack else (-left, i * height)
            pieces.append((x0 + dx, y0 + dy, x1 + dx, y1 + dy))
        if not pieces or not math.isclose(source_area, w * h, rel_tol=1e-7, abs_tol=1e-7):
            raise LayoutError('texture_editor_transfer_strip_bounds')
        left = min(piece[0] for piece in pieces)
        top = min(piece[1] for piece in pieces)
        right = max(piece[2] for piece in pieces)
        bottom = max(piece[3] for piece in pieces)
        if not math.isclose((right - left) * (bottom - top), source_area, rel_tol=1e-7, abs_tol=1e-7):
            raise LayoutError('texture_editor_transfer_strip_split')
        return left, top, right - left, bottom - top

    def table_to_txt(self):
        self.finish_inline()
        try:
            record, block, (cw, ch), (lw, lh) = self.transfer_context()
            x, y, w, h = record.rect
            strip = int(self.doc.globals.get('strip_width', '0'))
            pw, ph = (strip, math.ceil(cw / strip) * ch) if strip else (cw, ch)
            x, y, w, h = self.transfer_strip_rect((x*pw/lw, y*ph/lh, w*pw/lw, h*ph/lh), unpack=True)
            left, top = round(x), round(y)
            width, height = round(x+w)-left, round(y+h)-top
            if width <= 0 or height <= 0:
                raise LayoutError('texture_editor_transfer_empty')
            before = self.doc.snapshot()
            block['settings']['rect'] = f'{left}, {top}, {width}, {height}'
            self.changed(before)
            self.show_properties()
            self.draw()
        except (ValueError, KeyError, OverflowError) as error:
            self.transfer_error(error)

    def txt_to_table(self):
        self.finish_inline()
        self.owner.finish_field_drag()
        self.owner.pointer_up()
        try:
            record, block, (cw, ch), (lw, lh) = self.transfer_context()
            x, y, w, h = self.rect(block)
            if not all(math.isfinite(value) for value in (x,y,w,h)) or min(w,h) <= 0:
                raise LayoutError('texture_editor_transfer_empty')
            x, y, w, h = self.transfer_strip_rect((x, y, w, h))
            strip = int(self.doc.globals.get('strip_width', '0'))
            pw, ph = (strip, math.ceil(cw / strip) * ch) if strip else (cw, ch)
            values = dict(zip(('u', 'v', 'width', 'height'), (x*lw/pw, y*lh/ph, w*lw/pw, h*lh/ph)))
            if all(record.value(key) == value for key, value in values.items()):
                return
            group = self.owner.create_edit(record)
            group.update(values)
            previous = self.owner.history[-1] if self.owner.history else None
            self.owner.remember_changes(group.before)
            if self.owner.history and self.owner.history[-1] is not previous:
                self.history.append(('table', self.owner.history[-1]))
            self.future.clear()
            self.owner.changed()
        except (ValueError, KeyError, OverflowError) as error:
            self.transfer_error(error)

    def block_popup(self, event):
        self.finish_inline()
        candidates = []
        if event.widget is self.blocks:
            row = self.blocks.identify_row(event.y)
            if not row:
                return 'break'
            candidates.append((self.layer_index, int(row)))
        else:
            x, y = self.point(event)
            for li in reversed(range(len(self.doc.layers))):
                layer = self.doc.layers[li]
                if not layer['visible']:
                    continue
                for bi in reversed(range(len(layer['blocks']))):
                    try:
                        u, v, w, h = self.rect(layer['blocks'][bi])
                    except (ValueError, KeyError):
                        continue
                    if u <= x <= u+w and v <= y <= v+h:
                        candidates.append((li, bi))
        if not candidates:
            return 'break'
        current = self.layer_index, self.block_index
        self.choose_popup_block(*(current if current in candidates else candidates[0]))
        previous = getattr(self, '_block_menu', None)
        if previous is not None:
            previous.destroy()
        copied = getattr(self, '_block_clipboard', None) is not None
        items = []
        for li, bi in candidates:
            block = self.doc.layers[li]['blocks'][bi]
            label = ('✓  ' if (li, bi) == (self.layer_index, self.block_index) else '    ') + block['name']
            items.append((label, lambda li=li, bi=bi: self.choose_popup_block(li, bi), True))
        items.extend([(self.t('reset_entry'), self.reset_block_settings, True), (self.t('copy_entry'), self.copy_block_settings, True), (self.t('paste_entry'), lambda: self.paste_block_settings(True), copied), (self.t('paste_without_text'), lambda: self.paste_block_settings(False), copied)])
        self.show_block_popup(event, items, len(candidates))
        return 'break'

    def show_block_popup(self, event, items, count):
        popup = self._block_menu = tk.Toplevel(self, borderwidth=0, highlightthickness=0, relief='flat')
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.owner)
        menu_font = tkfont.nametofont('TkMenuFont')
        row_height = menu_font.metrics('linespace') + 10
        header_height = row_height + 4
        title = self.owner.t('overlap_choices', count=count)
        labels = [item[0] for item in items]
        width = min(popup.winfo_screenwidth() - 48, max(260, max(menu_font.measure(label) for label in labels + [title]) + 24))
        height = header_height + min(16, len(items)) * row_height
        listing = tk.Canvas(popup, width=width, height=height, background=self.owner.palette['surface'], borderwidth=0, highlightthickness=1, highlightbackground=self.owner.palette['border'], highlightcolor=self.owner.palette['border'], takefocus=True)
        listing.pack(fill='both', expand=True)
        listing.configure(scrollregion=(0, 0, width, header_height + len(items) * row_height))
        listing.create_text(12, header_height / 2, anchor='w', text=title, font='TkMenuFont', fill=self.owner.palette['muted'])
        active = [next((index for index, label in enumerate(labels[:count]) if label.startswith('✓')), 0)]
        for index, label in enumerate(labels):
            top = header_height + index * row_height
            listing.create_rectangle(3, top, width - 3, top + row_height, fill=self.owner.palette['surface'], outline='', tags=(f'row{index}',))
            if index == count:
                listing.create_line(5, top, width - 5, top, fill=self.owner.palette['border'])
            listing.create_text(10, top + row_height / 2, anchor='w', text=label, font='TkMenuFont', fill=self.owner.palette['text'] if items[index][2] else self.owner.palette['muted'], tags=(f'text{index}',))

        def highlight(index):
            previous = active[0]
            listing.itemconfigure(f'row{previous}', fill=self.owner.palette['surface'])
            listing.itemconfigure(f'text{previous}', fill=self.owner.palette['text'] if items[previous][2] else self.owner.palette['muted'])
            active[0] = index
            listing.itemconfigure(f'row{index}', fill=self.owner.palette['accent'])
            listing.itemconfigure(f'text{index}', fill=self.owner.palette['selection'] if items[index][2] else self.owner.palette['muted'])

        def hover(event):
            index = int((listing.canvasy(event.y) - header_height) // row_height)
            if 0 <= index < len(items):
                highlight(index)

        def step(offset):
            highlight((active[0] + offset) % len(items))
            top = header_height + active[0] * row_height
            visible_top = listing.canvasy(0)
            visible_bottom = listing.canvasy(listing.winfo_height())
            if top < visible_top:
                listing.yview_moveto(top / (header_height + len(items) * row_height))
            elif top + row_height > visible_bottom:
                listing.yview_moveto((top + row_height - height) / (header_height + len(items) * row_height))
            return 'break'

        highlight(active[0])
        listing.bind('<Motion>', hover)
        listing.bind('<Up>', lambda event: step(-1))
        listing.bind('<Down>', lambda event: step(1))
        if len(items) > 16:
            listing.bind('<MouseWheel>', lambda event: listing.yview_scroll(-1 if event.delta > 0 else 1, 'units') or 'break')

        def close(event=None):
            if popup.winfo_exists():
                popup.destroy()

        def choose(event=None):
            if event is not None and event.num == 1:
                index = int((listing.canvasy(event.y) - header_height) // row_height)
                if not 0 <= index < len(items):
                    return 'break'
                active[0] = index
            _, command, enabled = items[active[0]]
            if not enabled:
                return 'break'
            close()
            command()
            return 'break'

        listing.bind('<ButtonRelease-1>', choose)
        listing.bind('<Return>', choose)
        popup.bind('<Escape>', lambda event: close() or 'break')
        outside_binding = self.owner.bind('<ButtonPress-1>', close, add='+')
        pan_binding = self.owner.bind('<ButtonPress-2>', close, add='+')

        def cleanup(event):
            if event.widget is popup:
                self.owner.unbind('<ButtonPress-1>', outside_binding)
                self.owner.unbind('<ButtonPress-2>', pan_binding)
                if self._block_menu is popup:
                    self._block_menu = None

        popup.bind('<Destroy>', cleanup)
        popup.update_idletasks()
        x = max(0, min(event.x_root, popup.winfo_screenwidth() - popup.winfo_reqwidth()))
        y = max(0, min(event.y_root, popup.winfo_screenheight() - popup.winfo_reqheight()))
        popup.geometry(f'+{x}+{y}')
        popup.deiconify()
        listing.focus_set()

    def choose_popup_block(self, layer_index, block_index):
        self.layer_index, self.block_index = layer_index, block_index
        self.scope.set(self.t('entry'))
        self.refresh(rerender=False)

    def reset_block_settings(self):
        block = self.block()
        if block is None:
            return
        before = self.doc.snapshot()
        block['settings'] = {key: value for key, value in block['settings'].items() if key == 'rect'}
        self.changed(before)
        self.show_properties()

    def copy_block_settings(self):
        block = self.block()
        if block is not None:
            settings = {key: value for key, value in block['settings'].items() if key != 'rect'}
            self._block_clipboard = copy.deepcopy({'settings': settings, 'text': block['text']})

    def paste_block_settings(self, include_text):
        block = self.block()
        copied = getattr(self, '_block_clipboard', None)
        if block is None or copied is None:
            return
        before = self.doc.snapshot()
        settings = copy.deepcopy(copied['settings'])
        if 'rect' in block['settings']:
            settings['rect'] = block['settings']['rect']
        block['settings'] = settings
        if include_text:
            block['text'] = copied['text']
        self.changed(before)
        self.show_properties()

    def reset_parameter(self, key, common=False):
        if common or self.block():
            before = self.doc.snapshot()
            if common:
                self.doc.globals[key] = self.global_baseline[key]
            else:
                self.block()['settings'].pop(key, None)
            self.changed(before)
            self.show_properties()

    def font_file(self, key, common):
        path = filedialog.askopenfilename(parent=self, filetypes=[(self.t('fonts'), '*.ttf *.otf *.ttc'), (self.t('all_files'), '*')])
        if path:
            self.parameter_changed(key, path, common)
            self.show_properties()

    def choose_color(self, key, common):
        block = self.block()
        target = self.doc.globals if common else block['settings'] if block else {}
        value = target.get(key, self.doc.globals.get(key, '#FFFFFFFF'))
        initial = value[:7] if re.fullmatch(r'#[0-9a-fA-F]{8}', value) else '#FFFFFF'
        _, selected = colorchooser.askcolor(initial, parent=self)
        if selected:
            self.parameter_changed(key, selected.upper() + (value[7:9] if len(value) == 9 else 'FF'), common)
            self.show_properties()

    def text_changed(self, event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if not self.refreshing and self.block():
            before = self.doc.snapshot()
            self.block()['text'] = self.text.get('1.0', 'end-1c')
            self.changed(before)

    def schedule_render(self):
        self._render_revision += 1
        if self._render_future is not None:
            return
        if self.drag and self.drag[0] == 'margins':
            if self.pending is None:
                self.pending = self.after(30, self.begin_render)
            return
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = self.after(180, self.begin_render)

    def begin_render(self):
        self.pending = None
        self.render()

    def render(self):
        if self._closed:
            return
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        if self._render_future is not None:
            return
        state = self.doc.snapshot()
        base = self.base
        self._active_render_revision = self._render_revision
        def build():
            document = TextureDocument()
            document.restore(state)
            return document.image(base, preview=True)
        self._render_future = self._render_executor.submit(build)
        self._render_poll = self.after(30, self.finish_render)

    def finish_render(self):
        self._render_poll = None
        if self._closed:
            return
        future = self._render_future
        if not future.done():
            self._render_poll = self.after(30, self.finish_render)
            return
        self._render_future = None
        if self._active_render_revision != self._render_revision:
            self.render()
            return
        try:
            self.result = future.result()
            self.show_problems(self.result)
            if self.owner.creator_atlas_var.get():
                self.owner.prepare_image()
            preview = getattr(self.owner, '_menu_preview_instance', None)
            if preview is not None and preview.winfo_exists() and preview.use_texture_editor.get():
                preview.schedule_render()
        except Exception as error:
            self.message.set(self.owner.error_text(error))
        self.draw()

    def rect(self, block):
        return tuple(float(value.strip()) for value in block['settings']['rect'].split(','))

    def show_problems(self, image):
        messages = []
        for kind, message in (('text_overflow', 'overflow'), ('glow_overflow', 'glow_warning')):
            for problem in image.info.get(kind, []) if image is not None else []:
                edges = ', '.join(self.t('overflow_edge', edge=self.t('edge_' + edge), pixels=pixels) for edge, pixels in problem['outside'].items())
                messages.append(self.t(message, name=problem['block'], edges=edges))
        self.message.set(' | '.join(messages))

    def draw(self):
        if not hasattr(self, 'canvas'):
            return
        self.canvas_dimensions.configure(text=f"{self.doc.globals.get('canvas_width', '')}×{self.doc.globals.get('canvas_height', '')}")
        try:
            width, height = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
            if not (0 < width <= 8192 and 0 < height <= 8192):
                return
            strip_width = int(self.doc.globals.get('strip_width', '0'))
            key = (width, height, strip_width, id(self.source), id(self.result), self.mode.get(), self.opacity.get())
            if key != getattr(self, '_composite_key', None):
                bg = Image.new('RGBA', (width, height), '#666666')
                original = self.source
                if original is not None and strip_width:
                    packed_size = (strip_width, math.ceil(width / strip_width) * height)
                    if original.size != packed_size:
                        original = original.resize(packed_size, Image.Resampling.BILINEAR)
                    unpacked = Image.new('RGBA', (width, height))
                    for i, left in enumerate(range(0, width, strip_width)):
                        right = min(left + strip_width, width)
                        unpacked.paste(original.crop((0, i * height, right - left, (i + 1) * height)), (left, 0))
                    original = unpacked
                elif original is not None and original.size != bg.size:
                    original = original.resize(bg.size, Image.Resampling.BILINEAR)
                if self.mode.get() != self.view_values[0] and original is not None:
                    original = original.copy()
                    factor = self.opacity.get() if self.mode.get() == self.view_values[2] else 1
                    original.putalpha(original.getchannel('A').point([round(a * factor) for a in range(256)]))
                    bg.alpha_composite(original)
                if self.mode.get() != self.view_values[1] and self.result is not None and self.result.size == bg.size:
                    bg.alpha_composite(self.result)
                self._composite = bg
                self._composite_key = key
            self.canvas.configure(scrollregion=(0, 0, width*self.zoom+2*self.origin, height*self.zoom+2*self.origin))
            self.draw_picture(self._composite)
            frame_key = (id(self.frame_records), width, height, strip_width, self.zoom, self.frames.get())
            if frame_key != getattr(self, '_frame_key', None):
                self.canvas.delete('table_frames')
                if self.frames.get():
                    for (x,y,w,h), name in self.frames_for_canvas():
                        self.canvas.create_rectangle(self.origin+x*self.zoom, self.origin+y*self.zoom, self.origin+(x+w)*self.zoom, self.origin+(y+h)*self.zoom, outline='#599acb', tags='table_frames')
                self._frame_key = frame_key
            self.canvas.delete('selected_bounds')
            if self.block():
                x,y,w,h = self.rect(self.block())
                coords = (self.origin+x*self.zoom, self.origin+y*self.zoom, self.origin+(x+w)*self.zoom, self.origin+(y+h)*self.zoom)
                self.canvas.create_rectangle(*coords, outline='#ffcd4c', width=2, tags='selected_bounds')
                self.canvas.create_rectangle(coords[2]-4, coords[3]-4, coords[2]+4, coords[3]+4, fill='#ffcd4c', tags='selected_bounds')
        except (ValueError, KeyError, tk.TclError):
            pass

    def draw_picture(self, image):
        o, z = self.origin, self.zoom
        scaled_width = max(1, round(image.width * z))
        scaled_height = max(1, round(image.height * z))
        if scaled_width * scaled_height <= 4_000_000:
            # Keep a reusable image for ordinary atlas sizes. Resizing the application then needs no Pillow resize or PhotoImage upload.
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

    def fit(self):
        width, height = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
        self.update_idletasks()
        self.zoom = max(0.05, min((self.canvas.winfo_width()-96)/width, (self.canvas.winfo_height()-96)/height))
        self.draw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.draw()

    def change_zoom(self, factor, point=None):
        self.finish_inline()
        old = self.zoom
        value = max(0.05, min(32, old * factor))
        px, py = point or (self.canvas.winfo_width()/2, self.canvas.winfo_height()/2)
        u = (self.canvas.canvasx(px)-self.origin)/old
        v = (self.canvas.canvasy(py)-self.origin)/old
        self.zoom = value
        self.draw()
        x0,y0,x1,y1 = map(float, self.canvas.cget('scrollregion').split())
        self.canvas.xview_moveto((self.origin+u*value-px-x0)/max(1,x1-x0))
        self.canvas.yview_moveto((self.origin+v*value-py-y0)/max(1,y1-y0))
        self.draw()
        return 'break'

    def wheel(self, event):
        return self.change_zoom(1.25 if event.delta > 0 else 0.8, (event.x,event.y))

    def scroll(self, axis, *args):
        (self.canvas.xview if axis == 'x' else self.canvas.yview)(*args)
        self.draw()

    def pan_move(self, event):
        self.canvas.scan_dragto(event.x,event.y,gain=1)
        self.draw()

    def point(self, event):
        return ((self.canvas.canvasx(event.x)-self.origin)/self.zoom, (self.canvas.canvasy(event.y)-self.origin)/self.zoom)

    def frames_for_canvas(self):
        if self.source is None:
            return self.frame_records
        width, height = int(self.doc.globals['canvas_width']), int(self.doc.globals['canvas_height'])
        strip_width = int(self.doc.globals.get('strip_width', '0'))
        if not strip_width:
            sx, sy = width / self.source.width, height / self.source.height
            return [((round(x*sx), round(y*sy), round((x+w)*sx)-round(x*sx), round((y+h)*sy)-round(y*sy)), name) for (x,y,w,h),name in self.frame_records]
        sx = strip_width / self.source.width
        sy = math.ceil(width / strip_width) * height / self.source.height
        frames = []
        for (x, y, w, h), name in self.frame_records:
            for i, left in enumerate(range(0, width, strip_width)):
                x0, x1 = max(0, x * sx), min(strip_width, width - left, (x + w) * sx)
                y0, y1 = max(i * height, y * sy), min((i + 1) * height, (y + h) * sy)
                if x1 > x0 and y1 > y0:
                    rect = (round(left + x0), round(y0 - i * height), round(x1) - round(x0), round(y1) - round(y0))
                    frames.append((rect, name))
        return frames

    def sync_frames(self):
        project = self.owner.project
        if project is None or self.source is None or self.source_path is None:
            return
        stem = self.source_path.stem.casefold()
        names = [name for name in project.textures if Path(name).stem.casefold() == stem]
        if len(names) != 1:
            return
        logical = self.source_logical_size or self.source.size
        sx, sy = self.source.width/logical[0], self.source.height/logical[1]
        frames = []
        for record in project.for_texture(names[0]):
            x,y,w,h = record.rect
            rect = (round(x*sx), round(y*sy), round((x+w)*sx)-round(x*sx), round((y+h)*sy)-round(y*sy))
            frames.append((rect, f'{record.table}_{record.index}'))
        if frames != self.frame_records:
            self.frame_records = frames
            self.draw()

    def preview_texture(self, name):
        if self.result is None or Path(self.doc.globals.get('texture', '')).stem.casefold() != Path(name).stem.casefold():
            return None
        image = self.result.copy()
        image = renderer().pack_strips(image, int(self.doc.globals.get('strip_width', '0')))
        image.info['logical_size'] = self.source_logical_size or image.size
        image.info['alpha_normalized'] = True
        return image

    def pointer_down(self, event):
        self.finish_inline()
        self.canvas.focus_set()
        x, y = self.point(event)
        if event.state & 4:
            if self.margin_at(x, y):
                self.canvas.grab_set()
            return 'break'
        if self.tool_kind() in ('polygon', 'polyline'):
            point = (max(0, min(round(x), int(self.doc.globals['canvas_width'])-1)), max(0, min(round(y), int(self.doc.globals['canvas_height'])-1)))
            if not self.drawing_points or self.drawing_points[-1] != point:
                self.drawing_points.append(point)
            self.show_points()
            return
        before = self.doc.snapshot()
        if self.tool_kind() == 'select':
            block = self.block()
            if block:
                u, v, w, h = self.rect(block)
                if abs(x-u-w)*self.zoom < 8 and abs(y-v-h)*self.zoom < 8:
                    self.drag = ('resize', x, y, (u,v,w,h), before)
                    return
            for li in reversed(range(len(self.doc.layers))):
                layer = self.doc.layers[li]
                if not layer['visible']:
                    continue
                for bi in reversed(range(len(layer['blocks']))):
                    b = layer['blocks'][bi]
                    try:
                        u,v,w,h = self.rect(b)
                    except (ValueError, KeyError):
                        continue
                    if u <= x <= u+w and v <= y <= v+h:
                        self.layer_index, self.block_index = li, bi
                        self.refresh(rerender=False)
                        self.drag = ('move', x, y, (u,v,w,h), before)
                        return
            for rect, name in reversed(self.frames_for_canvas()):
                u,v,w,h = rect
                if u <= x <= u+w and v <= y <= v+h:
                    self.add_block(rect, name)
                    return
            self.block_index = None
            self.show_properties()
            self.draw()
            return
        self.drag = ('new', x, y, None, before)

    def margin_at(self, x, y):
        candidates = []
        if self.block() and self.doc.layers[self.layer_index]['visible']:
            candidates.append((self.layer_index, self.block_index))
        candidates.extend((li, bi) for li in reversed(range(len(self.doc.layers))) if self.doc.layers[li]['visible'] for bi in reversed(range(len(self.doc.layers[li]['blocks']))))
        for li, bi in candidates:
            block = self.doc.layers[li]['blocks'][bi]
            try:
                u, v, w, h = self.rect(block)
            except (ValueError, KeyError):
                continue
            if not (u <= x <= u+w and v <= y <= v+h) or block['settings'].get('shape'):
                continue
            before = self.doc.snapshot()
            if self.start_margin_drag(block, x, y, before):
                self.layer_index, self.block_index = li, bi
                self.refresh(rerender=False)
                return True
        return False

    def inline_margin_down(self, event):
        mapped = copy.copy(event)
        mapped.x, mapped.y = event.x_root-self.canvas.winfo_rootx(), event.y_root-self.canvas.winfo_rooty()
        mapped.widget = self.canvas
        self.pointer_down(mapped)
        return 'break'

    def start_margin_drag(self, block, x, y, before):
        if block['settings'].get('shape'):
            return False
        values = {**self.doc.globals, **block['settings']}
        try:
            mx, my = float(values.get('margin_x', 0)), float(values.get('margin_y', 0))
        except ValueError:
            return False
        sx = -1 if values.get('align') == 'right' else 1
        sy = -1 if values.get('vertical_align') == 'bottom' else 1
        self.drag = ('margins', x, y, (mx, my, sx, sy), before)
        return True

    def pointer_move(self, event):
        if not self.drag:
            return
        kind, x, y, rect, before = self.drag
        px, py = self.point(event)
        if kind == 'new':
            self.canvas.delete('dragbox')
            self.canvas.create_rectangle(self.origin+x*self.zoom,self.origin+y*self.zoom,self.origin+px*self.zoom,self.origin+py*self.zoom,outline='#ffcd4c',tags='dragbox')
        elif kind == 'margins' and self.block():
            mx, my, sx, sy = rect
            self.block()['settings']['margin_x'] = str(round(mx+(px-x)*sx))
            self.block()['settings']['margin_y'] = str(round(my+(py-y)*sy))
            self.schedule_render()
        elif self.block():
            u,v,w,h = rect
            value = (round(u+px-x),round(v+py-y),round(w),round(h)) if kind == 'move' else (round(u),round(v),max(1,round(w+px-x)),max(1,round(h+py-y)))
            u,v,w,h = value
            cw,ch = int(self.doc.globals['canvas_width']),int(self.doc.globals['canvas_height'])
            u,v = max(0,min(u,cw-1)),max(0,min(v,ch-1))
            value = (u,v,max(1,min(w,cw-u)),max(1,min(h,ch-v)))
            self.block()['settings']['rect'] = ', '.join(map(str,value))
            self.schedule_render()
            self.draw()

    def pointer_up(self, event):
        if self.canvas.grab_current() is self.canvas:
            self.canvas.grab_release()
        if not self.drag:
            return
        kind,x,y,rect,before = self.drag
        self.drag = None
        self.canvas.delete('dragbox')
        if kind == 'new':
            px,py = self.point(event)
            w,h = abs(round(px-x)),abs(round(py-y))
            if w < 3 or h < 3:
                w,h = 160,48
            self.add_block((max(0,round(min(x,px))),max(0,round(min(y,py))),w,h))
        else:
            self.changed(before)
            self.show_properties()

    def inline_edit(self, event=None):
        if self.tool_kind() in ('polygon', 'polyline') and self.drawing_points:
            minimum = 3 if self.tool_kind() == 'polygon' else 2
            if len(self.drawing_points) >= minimum:
                left = min(x for x, y in self.drawing_points)
                top = min(y for x, y in self.drawing_points)
                width = max(x for x, y in self.drawing_points) - left + 1
                height = max(y for x, y in self.drawing_points) - top + 1
                points = '; '.join(f'{x-left},{y-top}' for x, y in self.drawing_points)
                self.add_block((left, top, width, height), points=points)
                self.cancel_drawing()
            return 'break'
        if self.block() is None and event is not None:
            x, y = self.point(event)
            self.add_block((round(x), round(y), 160, 48))
        if not self.block() or self.block()['settings'].get('shape'):
            return 'break'
        self.finish_inline()
        x,y,w,h = self.rect(self.block())
        self.inline = tk.Text(self.canvas, wrap='word', undo=False, exportselection=False, background=self.owner.palette['field'], foreground=self.owner.palette['text'], insertbackground=self.owner.palette['text'])
        self.inline.insert('1.0',self.block()['text'])
        self.inline.edit_modified(False)
        self.inline_window = self.canvas.create_window(self.origin+x*self.zoom,self.origin+y*self.zoom,anchor='nw',window=self.inline,  width=max(100,w*self.zoom),height=max(50,h*self.zoom))
        self.inline.bind('<<Modified>>',self.inline_changed)
        self.inline.bind('<Control-KeyPress>',self.text_shortcut)
        self.inline.bind('<Control-ButtonPress-1>', self.inline_margin_down)
        self.inline.bind('<Escape>',lambda event:self.finish_inline())
        self.inline.focus_set()
        return 'break'

    def inline_changed(self, event=None):
        if self.inline and self.inline.edit_modified():
            self.inline.edit_modified(False)
            before = self.doc.snapshot()
            self.block()['text'] = self.inline.get('1.0','end-1c')
            self.refreshing = True
            self.text.delete('1.0','end')
            self.text.insert('1.0',self.block()['text'])
            self.text.edit_modified(False)
            self.refreshing = False
            self.changed(before)

    def finish_inline(self):
        if self.inline is not None:
            self.inline.destroy()
            self.inline = None
            self.canvas.delete(self.inline_window)
        return 'break'

    def show_points(self):
        self.canvas.delete('points')
        coords = [coordinate for x, y in self.drawing_points for coordinate in (self.origin+x*self.zoom, self.origin+y*self.zoom)]
        if len(coords) >= 4:
            self.canvas.create_line(*coords, fill='#ffcd4c', tags='points')
        for x, y in self.drawing_points:
            self.canvas.create_oval(self.origin-3+x*self.zoom, self.origin-3+y*self.zoom, self.origin+3+x*self.zoom, self.origin+3+y*self.zoom, fill='#ffcd4c', tags='points')

    def cancel_drawing(self):
        self.drawing_points.clear()
        self.canvas.delete('points')
        self.finish_inline()
        return 'break'

    def original_on(self):
        if not hasattr(self,'previous_mode'):
            self.previous_mode = self.mode.get()
            self.mode.set(self.t('original'))

    def original_off(self):
        if hasattr(self,'previous_mode'):
            self.mode.set(self.previous_mode)
            del self.previous_mode

    def open(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[(self.t('txt_project'),'*.txt *.json'),(self.t('all_files'),'*')])
        if not path or not self.confirm_discard():
            return
        try:
            path = Path(path)
            if path.suffix.casefold() == '.json':
                state = json.loads(path.read_text(encoding='utf-8'))
                if state.get('format') != 'sotc-texture-project-1':
                    raise ValueError(self.t('invalid_project'))
                document = TextureDocument()
                document.restore(state['document'])
                origin = state.get('source')
                image = Image.open(origin).convert('RGBA') if origin and Path(origin).suffix.lower() == '.png' else None
                if origin and image is None:
                    image = load_texture(Path(origin))
                self.source_raw_alpha = state.get('raw_alpha', False)
                if image is not None and self.source_raw_alpha:
                    image.putalpha(image.getchannel('A').point([min(255,round(a*255/128)) for a in range(256)]))
                self.source = image
                self.source_path = Path(origin) if origin else None
                self.source_logical_size = state.get('logical_size')
                if self.source_logical_size is None and self.owner.image is not None and self.owner.image_path and self.source_path and self.owner.image_path.stem.casefold() == self.source_path.stem.casefold():
                    self.source_logical_size = self.owner.image.info.get('logical_size', self.owner.image.size)
                self.frame_records = [(tuple(rect),name) for rect,name in state.get('frames',[])]
                self.base = Path(state.get('base',str(path.parent)))
                self.txt_path = None
            else:
                document = TextureDocument.from_txt(path.read_text(encoding='utf-8-sig'))
                document.layers[0]['name'] = self.t('default_layer')
                self.base, self.txt_path = path.parent, path
                if self.source_path and self.source_path.stem.casefold() != Path(document.globals.get('texture', '')).stem.casefold():
                    self.source = self.source_path = self.source_logical_size = None
                    self.frame_records = []
            self.finish_inline()
            self.cancel_drawing()
            self.result = None
            self.doc = document
            self.global_baseline = dict(self.doc.globals)
            self.layer_index, self.block_index = 0, None
            self.history.clear()
            self.future.clear()
            self.saved = self.doc.snapshot()
            self.dirty = False
            self.refresh()
            self.after_idle(self.fit)
        except (OSError,ValueError,KeyError,TypeError) as error:
            self.message.set(self.owner.error_text(error))

    def save_txt(self):
        self.finish_inline()
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.txt', initialfile=(self.txt_path.name if self.txt_path else self.doc.globals.get('texture','texture')+'.txt'), filetypes=[('SOTC TXT','*.txt')])
        if not path:
            return
        try:
            contents = self.doc.txt()
            renderer().read_text(Path(path), contents=re.sub(r'^mipmaps = .*$', '', contents,flags=re.M))
            # Resolve relative fonts against the original TXT, then rebase for Save As.
            for key in ('font','button_font'):
                pattern = re.compile(r'^'+key+r' = (.+)$',re.M)
                def rebase(match):
                    candidate = self.base / match[1]
                    if not candidate.is_file():
                        return match[0]
                    try:
                        value = Path(os.path.relpath(candidate.resolve(), Path(path).parent)).as_posix()
                    except ValueError:
                        value = candidate.resolve().as_posix()
                    return f'{key} = {value}'
                contents = pattern.sub(rebase,contents)
            Path(path).write_text(contents,encoding='utf-8',newline='\n')
            self.txt_path = Path(path)
            if len(self.doc.blocks()) == sum(len(layer['blocks']) for layer in self.doc.layers):
                self.saved = self.doc.snapshot()
                self.dirty = False
            self.show_problems(self.result)
        except (OSError,ValueError) as error:
            self.message.set(self.owner.error_text(error))

    def save_project(self):
        path = filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile=self.doc.globals.get('texture','texture')+'.texture.json',filetypes=[(self.t('project'),'*.json')])
        if path:
            try:
                state = {'format':'sotc-texture-project-1','document':self.doc.snapshot(),'source':str(self.source_path) if self.source_path else None, 'raw_alpha': self.source_raw_alpha,
                         'base':str(self.base),'frames':self.frame_records,'logical_size':self.source_logical_size}
                Path(path).write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
                self.saved = self.doc.snapshot()
                self.dirty = False
                self.show_problems(self.result)
            except OSError as error:
                self.message.set(self.owner.error_text(error))

    def export_image(self):
        path = filedialog.asksaveasfilename(parent=self,defaultextension='.png',initialfile=self.doc.globals.get('texture','texture')+'.png', filetypes=[('PNG','*.png'),('DDS PS3','*.dds'),('CTXR PS3','*.ctxr')])
        if not path:
            return
        try:
            path = Path(path)
            # DDS conversion expects ordinary PNG opacity, independent of TXT alpha.
            image = self.doc.image(self.base,preview=path.suffix.lower() != '.png')
            if path.suffix.lower() == '.png':
                image.save(path)
            else:
                generator = ps3_module('sotc_menu')
                count = int(self.doc.globals.get('mipmaps',max(image.size).bit_length()))
                data = generator.encode_menu_dds(image,count)
                if path.suffix.lower() == '.ctxr':
                    codec = ps3_module('ico_ctxr')
                    data = codec.encode_ctxr(codec.decode_dds(data))
                path.write_bytes(data)
            self.show_problems(image)
        except (OSError,ValueError) as error:
            self.message.set(self.owner.error_text(error))

    def destroy(self):
        self._closed = True
        if self._render_poll is not None:
            self.after_cancel(self._render_poll)
            self._render_poll = None
        self._render_executor.shutdown(wait=False, cancel_futures=True)
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.finish_inline()
        super().destroy()
