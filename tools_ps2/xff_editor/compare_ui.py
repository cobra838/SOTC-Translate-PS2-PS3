"""Read-only XFF comparison tab with synchronized menu previews."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
from PIL import Image, ImageDraw, ImageTk
from compare_model import compare_project, compare_sources, texture_names, load_menu, compare_data, display_value
from menu_preview import compose, record_center
from searchable_combo import TextEntry
from model import load_texture, texture_index


class CompareTab(ttk.Frame):
    def __init__(self, owner):
        super().__init__(owner.preview_notebook)
        self.owner = owner
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='xff-compare')
        self.future = None
        self.poll_job = None
        self._live_job = None
        self._disk_paths = None
        self.source_entries = []
        self.editor_mode = tk.BooleanVar(value=False)
        self.pairs = []
        self.rows = []
        self.records = [[], []]
        self.png_folders = [None, None]
        self.path_vars = [tk.StringVar(), tk.StringVar()]
        self.png_vars = [tk.StringVar(), tk.StringVar()]
        self.show_same = tk.BooleanVar(value=False)
        self.alpha = tk.BooleanVar(value=True)
        self.width_var = tk.StringVar(value='512')
        self.height_var = tk.StringVar(value='448')
        self.status = tk.StringVar()
        self.side_status = [tk.StringVar(), tk.StringVar()]
        self.screens = [None, None]
        self.photos = [None, None]
        self.zoom = 1
        self.origin = [12, 12]
        self.pan_start = None
        self.selected_record = None
        self._localized = []
        self._headings = []
        self.canvases = []
        self.build()
        self.relabel()
        owner.preview_notebook.add(self, text=self.t('compare_tab'))

    def t(self, key, **values):
        return self.owner.t(key, **values)

    def label(self, parent, key, **kwargs):
        variable = tk.StringVar(value=self.t(key))
        self._localized.append((key, variable))
        return ttk.Label(parent, textvariable=variable, **kwargs)

    def button(self, parent, key, command):
        variable = tk.StringVar(value=self.t(key))
        self._localized.append((key, variable))
        return ttk.Button(parent, textvariable=variable, command=command)

    def build(self):
        for side in range(2):
            bar = ttk.Frame(self, padding=(4, 3))
            bar.pack(fill='x')
            self.label(bar, 'compare_left' if side == 0 else 'compare_right', width=8).pack(side='left')
            entry = TextEntry(bar, textvariable=self.path_vars[side])
            self.source_entries.append(entry)
            entry.pack(side='left', fill='x', expand=True, padx=4)
            entry.bind('<Return>', lambda event: self.scan())
            self.button(bar, 'compare_file', lambda side=side: self.choose_source(side, False)).pack(side='left', padx=2)
            self.button(bar, 'compare_folder', lambda side=side: self.choose_source(side, True)).pack(side='left', padx=2)
            self.button(bar, 'compare_png', lambda side=side: self.choose_png(side)).pack(side='left', padx=2)
            ttk.Entry(bar, textvariable=self.png_vars[side], width=28, state='readonly').pack(side='left', padx=4)
        options = ttk.Frame(self, padding=4)
        options.pack(fill='x')
        self.button(options, 'compare_run', self.scan).pack(side='left')
        self.editor_check = ttk.Checkbutton(options, variable=self.editor_mode, command=self.change_mode)
        self.editor_check.pack(side='left', padx=6)
        check = ttk.Checkbutton(options, variable=self.show_same, command=self.populate_files)
        check.pack(side='left', padx=8)
        self.same_check = check
        self.label(options, 'menu_preview_screen').pack(side='left', padx=6)
        for variable in (self.width_var, self.height_var):
            entry = ttk.Entry(options, textvariable=variable, width=5)
            entry.pack(side='left', padx=2)
            entry.bind('<Return>', lambda event: self.render())
        self.alpha_check = ttk.Checkbutton(options, variable=self.alpha, command=self.render)
        self.alpha_check.pack(side='left', padx=8)
        for text, command in [('-', lambda: self.change_zoom(.8)), ('+', lambda: self.change_zoom(1.25)), ('1:1', self.actual_size)]:
            ttk.Button(options, text=text, command=command, width=5).pack(side='left', padx=1)
        self.button(options, 'fit_button', self.fit).pack(side='left', padx=2)
        panes = ttk.Panedwindow(self, orient='horizontal')
        panes.pack(fill='both', expand=True, padx=4)
        files_frame = ttk.Frame(panes)
        panes.add(files_frame, weight=1)
        self.files = self.tree(files_frame, [('name', 'compare_filename', 250), ('status', 'compare_status', 105)])
        self.files.bind('<<TreeviewSelect>>', self.select_file)
        right = ttk.Panedwindow(panes, orient='vertical')
        panes.add(right, weight=4)
        diff_frame = ttk.Frame(right)
        right.add(diff_frame, weight=2)
        self.differences = self.tree(diff_frame, [('record', 'record_heading', 65), ('field', 'compare_field', 135), ('left', 'compare_left', 150), ('right', 'compare_right', 150), ('offset', 'compare_offsets', 155)])
        self.differences.bind('<<TreeviewSelect>>', self.select_difference)
        preview = ttk.Frame(right)
        right.add(preview, weight=3)
        preview.columnconfigure(0, weight=1, uniform='compare')
        preview.columnconfigure(1, weight=1, uniform='compare')
        preview.rowconfigure(1, weight=1)
        for side in range(2):
            self.label(preview, 'compare_left' if side == 0 else 'compare_right').grid(row=0, column=side, sticky='w', padx=4)
            canvas = tk.Canvas(preview, background=self.owner.palette['canvas'], highlightthickness=0, width=300, height=230)
            canvas.grid(row=1, column=side, sticky='nsew', padx=2)
            canvas.bind('<MouseWheel>', self.wheel)
            canvas.bind('<ButtonPress-2>', self.begin_pan)
            canvas.bind('<B2-Motion>', self.pan)
            canvas.bind('<Configure>', lambda event: self.draw())
            self.canvases.append(canvas)
            ttk.Label(preview, textvariable=self.side_status[side], wraplength=420).grid(row=2, column=side, sticky='w', padx=4)
        self.detail = tk.Text(right, width=1, height=4, wrap='word', state='disabled', borderwidth=0)
        right.add(self.detail, weight=0)
        ttk.Label(self, textvariable=self.status, padding=4).pack(fill='x')

    def tree(self, parent, columns):
        frame = ttk.Frame(parent)
        frame.pack(fill='both', expand=True)
        tree = ttk.Treeview(frame, columns=[name for name, key, width in columns], show='headings', selectmode='browse')
        for name, key, width in columns:
            tree.column(name, width=width, minwidth=40)
            self._headings.append((tree, name, key))
        tree.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(frame, orient='vertical', command=tree.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=tree.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return tree

    def relabel(self):
        for key, variable in self._localized:
            variable.set(self.t(key))
        for tree, column, key in self._headings:
            tree.heading(column, text=self.t(key))
        self.same_check.configure(text=self.t('compare_show_same'))
        self.editor_check.configure(text=self.t('compare_editor_changes'))
        if self.editor_mode.get():
            self.path_vars[0].set(self.t('compare_editor_before'))
            self.path_vars[1].set(self.t('compare_editor_current'))
        self.alpha_check.configure(text=self.t('ps2_alpha'))
        self.owner.preview_notebook.tab(self, text=self.t('compare_tab')) if str(self) in self.owner.preview_notebook.tabs() else None
        self.populate_files()
        self.apply_theme()

    def apply_theme(self):
        for canvas in self.canvases:
            canvas.configure(background=self.owner.palette['canvas'])
        self.detail.configure(background=self.owner.palette['field'], foreground=self.owner.palette['text'], insertbackground=self.owner.palette['text'])
        self.draw()

    def change_mode(self, scan=True):
        if self.editor_mode.get():
            if self._disk_paths is None:
                self._disk_paths = [variable.get() for variable in self.path_vars]
            for entry in self.source_entries:
                entry.configure(state='readonly')
            self.path_vars[0].set(self.t('compare_editor_before'))
            self.path_vars[1].set(self.t('compare_editor_current'))
            self.compare_editor()
        else:
            if self._live_job is not None:
                self.after_cancel(self._live_job)
                self._live_job = None
            if self._disk_paths is not None:
                for variable, value in zip(self.path_vars, self._disk_paths):
                    variable.set(value)
            self._disk_paths = None
            for entry in self.source_entries:
                entry.configure(state='normal')
            self.pairs = []
            self.clear_selection()
            self.populate_files()
            if scan and all(variable.get() for variable in self.path_vars):
                self.scan()

    def schedule_editor_refresh(self):
        if self.editor_mode.get() and self._live_job is None:
            self._live_job = self.after(60, self.compare_editor)

    def compare_editor(self):
        if self._live_job is not None:
            self.after_cancel(self._live_job)
            self._live_job = None
        if not self.editor_mode.get():
            return
        selected = self.files.selection()
        previous = self.pairs[int(selected[0])].name if selected else None
        selected_diff = self.differences.selection()
        previous_diff = None
        if selected_diff:
            row = self.rows[int(selected_diff[0])]
            previous_diff = row.record, row.field
        had_preview = any(image is not None for image in self.screens)
        project = self.owner.project
        self.pairs = compare_project(project) if project else []
        self.clear_selection()
        self.populate_files()
        if project is None:
            self.status.set(self.t('no_folder'))
            return
        candidates = [i for i, pair in enumerate(self.pairs) if pair.status != 'same' or self.show_same.get()]
        if not candidates:
            return
        index = next((i for i in candidates if self.pairs[i].name == previous), None)
        if index is None and self.owner.selected:
            index = next((i for i in candidates if self.pairs[i].right == self.owner.selected.document.path), None)
        if index is None:
            index = candidates[0]
        self.files.selection_set(str(index))
        self.files.see(str(index))
        self.select_file(fit=False)
        if previous_diff:
            index = next((i for i, row in enumerate(self.rows) if (row.record, row.field) == previous_diff), None)
            if index is not None:
                self.differences.selection_set(str(index))
                self.select_difference()
        if not had_preview:
            self.after_idle(self.fit)

    def choose_source(self, side, folder):
        path = filedialog.askdirectory(parent=self) if folder else filedialog.askopenfilename(parent=self, filetypes=[('XFF', '*.xff'), ('All', '*')])
        if path:
            if self.editor_mode.get():
                self.editor_mode.set(False)
                self.change_mode(scan=False)
            self.path_vars[side].set(path)
            if all(variable.get() for variable in self.path_vars):
                self.scan()

    def choose_png(self, side):
        path = filedialog.askdirectory(parent=self)
        if path:
            self.png_folders[side] = Path(path)
            self.png_vars[side].set(path)
            self.render()

    def scan(self):
        if self.editor_mode.get():
            self.compare_editor()
            return
        if self.future is not None:
            return
        if not all(variable.get().strip() for variable in self.path_vars):
            self.status.set(self.t('compare_choose_both'))
            return
        paths = [variable.get().strip() for variable in self.path_vars]
        self.status.set(self.t('compare_scanning'))
        self.future = self.executor.submit(compare_sources, *paths)
        self.poll_job = self.after(50, self.poll)

    def poll(self):
        self.poll_job = None
        if not self.future.done():
            self.poll_job = self.after(50, self.poll)
            return
        future, self.future = self.future, None
        if self.editor_mode.get():
            self.compare_editor()
            return
        try:
            self.pairs = future.result()
        except Exception as error:
            reason = self.t(str(error)) if str(error) == 'compare_same_kind' else str(error)
            self.status.set(reason)
            return
        self.clear_selection()
        self.populate_files()

    def clear_selection(self):
        self.records = [[], []]
        self.rows = []
        self.selected_record = None
        self.differences.delete(*self.differences.get_children())
        self.set_detail('')
        self.screens = [None, None]
        for variable in self.side_status:
            variable.set('')
        self.draw()

    def populate_files(self):
        self.files.delete(*self.files.get_children())
        counts = {key: sum(pair.status == key for pair in self.pairs) for key in ('changed', 'added', 'removed', 'same')}
        for index, pair in enumerate(self.pairs):
            if pair.status != 'same' or self.show_same.get():
                self.files.insert('', 'end', iid=str(index), values=(pair.name, self.t('compare_' + pair.status)))
        self.status.set(self.t('compare_summary', **counts))

    def select_file(self, event=None, fit=None):
        if fit is None:
            fit = not self.editor_mode.get()
        items = self.files.selection()
        if not items:
            return
        pair = self.pairs[int(items[0])]
        self.clear_selection()
        try:
            fallback = {record.texture_hash: record.texture for record in self.owner.project.records} if self.owner.project else {}
            maps = [fallback, fallback] if self.editor_mode.get() else [texture_names(path, fallback) if path else fallback for path in (pair.left, pair.right)]
            # A copied type_106 folder can borrow names from the other side.
            combined = maps[0] | maps[1]
            data = []
            for side, path in enumerate((pair.left, pair.right)):
                snapshot = pair.left_data if side == 0 else pair.right_data
                raw, self.records[side] = load_menu(path, combined | maps[side], snapshot, self.owner.project.context if self.owner.project else None)
                data.append(raw)
            self.rows = compare_data(data[0], data[1], *self.records)
        except Exception as error:
            # Even unsupported/malformed XFFs retain a complete byte comparison.
            self.records = [[], []]
            left = pair.left_data if pair.left_data is not None else pair.left.read_bytes() if pair.left else None
            right = pair.right_data if pair.right_data is not None else pair.right.read_bytes() if pair.right else None
            self.rows = compare_data(left, right)
            self.status.set(str(error))
        for index, row in enumerate(self.rows):
            key = 'field_' + row.field if row.field in ('u', 'v', 'width', 'height', 'position_x', 'position_y', 'scale_x', 'scale_y') else 'compare_' + row.field
            offsets = ' / '.join('-' if value is None else f'0x{value:X}' for value in (row.offset_left, row.offset_right))
            self.differences.insert('', 'end', iid=str(index), values=(row.record or '-', self.t(key), display_value(row.left), display_value(row.right), offsets))
        self.render()
        if fit:
            self.after_idle(self.fit)

    def set_detail(self, text):
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')

    def select_difference(self, event=None):
        items = self.differences.selection()
        if not items:
            return
        row = self.rows[int(items[0])]
        self.selected_record = row.record
        values = [value.hex(' ').upper() if isinstance(value, bytes) else display_value(value) for value in (row.left, row.right)]
        self.set_detail(self.t('compare_left') + ': ' + values[0] + '\n' + self.t('compare_right') + ': ' + values[1])
        self.render()

    def render(self):
        try:
            size = int(self.width_var.get()), int(self.height_var.get())
            if not all(1 <= n <= 2048 for n in size):
                raise ValueError()
        except ValueError:
            self.status.set(self.t('menu_preview_bad_size'))
            return
        for side, records in enumerate(self.records):
            textures = {}
            missing_names = []
            folder = self.png_folders[side]
            if folder is None and self.owner.image_path:
                folder = self.owner.image_directory
            platform = self.owner.project.platform if self.owner.project else 'ps2'
            paths = texture_index(folder, platform) if folder else {}
            for name in {record.texture for record in records}:
                candidates = paths.get(Path(name).stem.casefold(), [])
                if len(candidates) == 1:
                    try:
                        textures[name] = load_texture(candidates[0], logical_path=name, ps3=platform == 'ps3', resource_folder=folder, context=self.owner.project.context if self.owner.project else None, nto_folder=self.owner.nto_folder)
                    except (OSError, ValueError):
                        missing_names.append(name)
                elif folder is None and self.owner.image is not None and self.owner.texture_var.get() == name:
                    textures[name] = self.owner.image
            try:
                screen, missing, rotated = compose(records, textures, {record.index for record in records}, size, self.alpha.get())
                missing_names.extend(missing)
                if self.selected_record:
                    for record in records:
                        if record.index == self.selected_record:
                            cx, cy = record_center(record, size)
                            w, h = abs(record.value('width') * record.value('scale_x')), abs(record.value('height') * record.value('scale_y'))
                            density = screen.info.get('render_scale', 1)
                            bounds = tuple(n * density for n in (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
                            ImageDraw.Draw(screen).rectangle(bounds, outline='#ffd34d')
                self.screens[side] = screen
                messages = []
                if not records:
                    messages.append(self.t('compare_no_menu'))
                if missing_names:
                    messages.append(self.t('menu_preview_missing', names=', '.join(sorted(set(missing_names)))))
                if rotated:
                    messages.append(self.t('menu_preview_rotated', names=', '.join(map(str, rotated))))
                self.side_status[side].set(' '.join(messages))
            except Exception as error:
                self.screens[side] = None
                self.side_status[side].set(str(error))
        self.draw()

    def draw(self):
        from ui import background
        for side, canvas in enumerate(self.canvases):
            canvas.delete('all')
            image = self.screens[side]
            if image is None:
                continue
            width, height = canvas.winfo_width(), canvas.winfo_height()
            if width < 2 or height < 2:
                continue
            # Render only the viewport, keeping zoom allocations bounded.
            left, top = self.origin
            scale = image.info.get('render_scale', 1) / self.zoom
            affine = (scale, 0, -left * scale, 0, scale, -top * scale)
            tile = image.transform((width, height), Image.Transform.AFFINE, affine, resample=Image.Resampling.NEAREST)
            frame = background((width, height), self.owner.background_mode)
            frame.alpha_composite(tile)
            self.photos[side] = ImageTk.PhotoImage(frame)
            canvas.create_image(0, 0, image=self.photos[side], anchor='nw')

    def fit(self):
        if not any(self.screens):
            return
        screen = next(image for image in self.screens if image is not None)
        screen_width, screen_height = screen.info.get('coordinate_size', screen.size)
        self.zoom = max(.05, min(min(max(1, c.winfo_width() - 24) / screen_width, max(1, c.winfo_height() - 24) / screen_height) for c in self.canvases))
        self.origin = [12, 12]
        self.draw()

    def change_zoom(self, factor, point=None):
        point = point or (self.canvases[0].winfo_width() / 2, self.canvases[0].winfo_height() / 2)
        old = self.zoom
        self.zoom = max(.05, min(32, old * factor))
        self.origin = [point[i] - (point[i] - self.origin[i]) * self.zoom / old for i in range(2)]
        self.draw()

    def actual_size(self):
        self.change_zoom(1 / self.zoom)

    def wheel(self, event):
        self.change_zoom(1.25 if event.delta > 0 else .8, (event.x, event.y))
        return 'break'

    def begin_pan(self, event):
        self.pan_start = event.x_root, event.y_root, self.origin[:]
        return 'break'

    def pan(self, event):
        if self.pan_start:
            x, y, origin = self.pan_start
            self.origin = [origin[0] + event.x_root - x, origin[1] + event.y_root - y]
            self.draw()
        return 'break'

    def destroy(self):
        if self._live_job is not None:
            self.after_cancel(self._live_job)
            self._live_job = None
        if self.poll_job:
            self.after_cancel(self.poll_job)
        self.executor.shutdown(wait=False, cancel_futures=True)
        super().destroy()
