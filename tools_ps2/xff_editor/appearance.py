"""Dark ttk styling and a scrollable properties panel."""
import sys
import tkinter as tk
from tkinter import ttk

BACKGROUND = '#20242b'
SURFACE = '#292e37'
FIELD = '#181c22'
TEXT = '#e5e9f0'
MUTED = '#919aaa'
BORDER = '#414957'
ACCENT = '#365d86'


def set_initial_window_geometry(root):
    # Size only the outer window; fonts, UI scaling and atlas coordinates stay
    # in the existing Tk coordinate system.
    left, top = 0, 0
    work_width, work_height = root.winfo_screenwidth(), root.winfo_screenheight()
    frame_width, frame_height = 16, 40
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT), ('work', wintypes.RECT), ('flags', wintypes.DWORD)]

        try:
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.MonitorFromWindow.restype = wintypes.HANDLE
            user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
            user32.GetMonitorInfoW.restype = wintypes.BOOL
            user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.GetWindowRect.restype = wintypes.BOOL
            user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.GetClientRect.restype = wintypes.BOOL
            hwnd = int(str(root.wm_frame()), 0)
            monitor = user32.MonitorFromWindow(hwnd, 2)
            info = MonitorInfo()
            info.size = ctypes.sizeof(info)
            if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                left, top = info.work.left, info.work.top
                work_width = info.work.right - left
                work_height = info.work.bottom - top
            outer, client = wintypes.RECT(), wintypes.RECT()
            if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(outer)) and user32.GetClientRect(hwnd, ctypes.byref(client)):
                frame_width = max(0, (outer.right - outer.left) - (client.right - client.left))
                frame_height = max(0, (outer.bottom - outer.top) - (client.bottom - client.top))
        except (OSError, tk.TclError):
            pass
    width = max(1, min(1420, int(work_width * 0.9) - frame_width))
    height = max(1, min(900, int(work_height * 0.9) - frame_height))
    geometry = f'{width}x{height}'
    # Negative Tk geometry offsets mean distance from the opposite screen edge,
    # so retain the window manager's placement on monitors with negative origins.
    if left >= 0 and top >= 0:
        x = left + max(0, (work_width - width - frame_width) // 2)
        y = top + max(0, (work_height - height - frame_height) // 2)
        geometry += f'+{x}+{y}'
    root.geometry(geometry)


def apply_windows_title_bar(root):
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes
    try:
        # wm frame returns the native top-level wrapper, including its caption.
        hwnd = int(str(root.wm_frame()), 0)
        if not hwnd:
            return
        set_attribute = ctypes.WinDLL('dwmapi').DwmSetWindowAttribute
        set_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        set_attribute.restype = ctypes.c_long
        dark = wintypes.BOOL(root._title_bar_mode == 'dark')
        set_attribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        # Explicit caption/text colors also follow the app theme when the
        # Windows system theme differs. Available on Windows 11.
        for attribute, key in ((35, 'background'), (36, 'text')):
            color = root.palette[key].lstrip('#')
            red, green, blue = (int(color[index:index + 2], 16) for index in (0, 2, 4))
            value = wintypes.DWORD(red | (green << 8) | (blue << 16))
            set_attribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except (OSError, tk.TclError):
        # Older Windows versions keep their system caption.
        return


def schedule_windows_title_bar(root, mode):
    if sys.platform != 'win32':
        return
    root._title_bar_mode = mode
    if not getattr(root, '_title_bar_bound', False):
        def mapped(event):
            if event.widget is root:
                root.after_idle(apply_windows_title_bar, root)
        root.bind('<Map>', mapped, add='+')
        root._title_bar_bound = True
    root.after_idle(apply_windows_title_bar, root)


def apply_theme(root, mode='dark'):
    if mode == 'dark':
        colors = dict(background='#20242b', surface='#292e37', field='#181c22', text='#e5e9f0', muted='#919aaa', border='#414957', accent='#365d86', selection='#e5e9f0', hover='#394352', canvas='#282c34')
    elif mode == 'light':
        colors = dict(background='#f0f2f5', surface='#e0e5ec', field='#ffffff', text='#20242b', muted='#727b87', border='#b4bdc9', accent='#b9d6f5', selection='#142b42', hover='#d1dce9', canvas='#dfe4eb')
    else:
        raise ValueError(f'Unsupported interface theme: {mode}')
    root.palette = colors
    BACKGROUND, SURFACE, FIELD, TEXT, MUTED, BORDER, ACCENT = [colors[key] for key in ('background', 'surface', 'field', 'text', 'muted', 'border', 'accent')]
    root.configure(background=BACKGROUND)
    root.option_add('*Font', ('Segoe UI', 10))
    for name, value in {'background': FIELD, 'foreground': TEXT, 'selectBackground': ACCENT, 'selectForeground': colors['selection'], 'highlightBackground': BORDER}.items():
        root.option_add('*TCombobox*Listbox.' + name, value)
    for name, value in {'background': SURFACE, 'foreground': TEXT, 'activeBackground': ACCENT, 'activeForeground': colors['selection'], 'disabledForeground': MUTED, 'borderWidth': 0, 'activeBorderWidth': 0}.items():
        root.option_add('*Menu.' + name, value)
    style = ttk.Style(root)
    if style.theme_use() != 'clam':
        style.theme_use('clam')
    style.configure('.', background=BACKGROUND, foreground=TEXT, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, troughcolor=FIELD, font=('Segoe UI', 10))
    style.configure('TFrame', background=BACKGROUND)
    style.configure('TNotebook', background=BACKGROUND, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, borderwidth=1, tabmargins=(0, 0, 0, 0))
    style.configure('TNotebook.Tab', background=SURFACE, foreground=TEXT, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=(12, 6), focuscolor=ACCENT)
    style.map('TNotebook.Tab', expand=[('selected', (0, 0, 0, 0))], background=[('selected', BACKGROUND), ('active', colors['hover'])], foreground=[('disabled', MUTED), ('selected', TEXT), ('active', TEXT)], lightcolor=[('selected', BORDER), ('active', BORDER)], darkcolor=[('selected', BORDER), ('active', BORDER)])
    style.configure('TLabel', background=BACKGROUND, foreground=TEXT)
    style.configure('TButton', background=SURFACE, foreground=TEXT, padding=(8, 5), focuscolor=ACCENT)
    style.map('TButton', background=[('pressed', ACCENT), ('active', colors['hover'])], foreground=[('disabled', MUTED)])
    style.configure('TEntry', fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, selectbackground=ACCENT, selectforeground=colors['selection'], padding=4)
    style.map('TEntry', fieldbackground=[('disabled', BACKGROUND)], foreground=[('disabled', MUTED)])
    style.configure('TCombobox', fieldbackground=FIELD, background=SURFACE, foreground=TEXT, arrowcolor=TEXT, insertcolor=TEXT, padding=3)
    style.map('TCombobox', fieldbackground=[('disabled', BACKGROUND), ('readonly', FIELD)], foreground=[('disabled', MUTED), ('readonly', TEXT)], selectbackground=[('readonly', ACCENT)], selectforeground=[('readonly', colors['selection'])], background=[('active', colors['hover'])])
    style.configure('TCheckbutton', background=BACKGROUND, foreground=TEXT, indicatorbackground=FIELD, indicatorforeground=TEXT, focuscolor=ACCENT)
    style.map('TCheckbutton', background=[('active', BACKGROUND)], foreground=[('disabled', MUTED)], indicatorbackground=[('selected', ACCENT), ('active', SURFACE)])
    style.configure('Treeview', background=FIELD, fieldbackground=FIELD, foreground=TEXT, rowheight=26, borderwidth=0)
    style.map('Treeview', background=[('selected', ACCENT)], foreground=[('selected', colors['selection'])])
    style.configure('Treeview.Heading', background=SURFACE, foreground=TEXT, padding=(5, 6), relief='flat')
    style.map('Treeview.Heading', background=[('active', colors['hover'])])
    style.configure('TScrollbar', background=SURFACE, troughcolor=FIELD, arrowcolor=TEXT, borderwidth=0)
    style.map('TScrollbar', background=[('pressed', ACCENT), ('active', colors['hover'])])
    style.configure('TSeparator', background=BORDER)
    style.configure('Link.Toolbutton', background=SURFACE, foreground=TEXT, padding=(8, 5))
    style.map('Link.Toolbutton', background=[('selected', ACCENT), ('active', colors['hover'])], foreground=[('selected', colors['selection'])])
    # Existing combobox popups are Tcl widgets, separate from ttk styles.
    def update_popups(widget):
        if isinstance(widget, ttk.Combobox):
            popdown = str(widget) + '.popdown.f.l'
            if root.tk.call('winfo', 'exists', popdown):
                root.tk.call(popdown, 'configure', '-background', FIELD, '-foreground', TEXT, '-selectbackground', ACCENT, '-selectforeground', colors['selection'])
        for child in list(widget.children.values()):
            update_popups(child)
    update_popups(root)
    schedule_windows_title_bar(root, mode)
    return style


class ScrollPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.viewport = tk.Frame(self, width=320, height=1, borderwidth=0, highlightthickness=0, background=self.winfo_toplevel().palette['background'])
        self.scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.scroll)
        self.viewport.grid(row=0, column=0, sticky='nsew')
        self.scrollbar.grid(row=0, column=1, sticky='ns')
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.offset = 0
        self._placed_offset = 0
        self.body = ttk.Frame(self.viewport, padding=(10, 6))
        # A regular child frame follows the viewport width directly. There is
        # no embedded Canvas window being moved/repainted during sash drags.
        self.body.place(x=0, y=0, relwidth=1, anchor='nw')
        self.body.bind('<Configure>', self.content_changed)
        self.viewport.bind('<Configure>', self.width_changed)
        self.wheel_tag = 'XffPropertiesWheel' + str(id(self))
        self.bind_class(self.wheel_tag, '<MouseWheel>', self.wheel)
        self.bind_class(self.wheel_tag, '<Button-4>', self.wheel)
        self.bind_class(self.wheel_tag, '<Button-5>', self.wheel)
        self.viewport.bind('<MouseWheel>', self.wheel)
        self.viewport.bind('<Button-4>', self.wheel)
        self.viewport.bind('<Button-5>', self.wheel)

    def content_changed(self, event=None):
        if getattr(self, '_region_job', None) is None:
            self._region_job = self.after_idle(self.update_region)

    def update_region(self):
        self._region_job = None
        height = max(1, self.viewport.winfo_height())
        content = max(1, self.body.winfo_reqheight())
        self.offset = max(0, min(self.offset, max(0, content - height)))
        if self.offset != self._placed_offset:
            self.body.place_configure(y=-self.offset)
            self._placed_offset = self.offset
        if content <= height:
            self.scrollbar.set(0, 1)
        else:
            self.scrollbar.set(self.offset / content, min(1, (self.offset + height) / content))

    def scroll(self, action, value, units=None):
        if action == 'moveto':
            self.offset = round(float(value) * max(1, self.body.winfo_reqheight()))
        elif action == 'scroll':
            step = max(1, round(self.viewport.winfo_height() * 0.9)) if units == 'pages' else 24
            self.offset += int(value) * step
        self.update_region()

    def width_changed(self, event):
        self._target_width = max(1, event.width)
        if getattr(self, '_width_job', None) is None:
            self._width_job = self.after_idle(self.update_width)
        self.content_changed()

    def update_width(self):
        self._width_job = None
        width = self._target_width
        if width == getattr(self, '_body_width', None):
            return
        self._body_width = width
        wrap = max(120, width - 24)
        for child in list(self.body.children.values()):
            if not isinstance(child, ttk.Label):
                continue
            current_wrap = str(child.cget('wraplength')).strip()
            if current_wrap:
                pixels = child.winfo_pixels(current_wrap)
                if pixels > 0 and pixels != wrap:
                    child.configure(wraplength=wrap)
        self.content_changed()

    def destroy(self):
        for name in ('_width_job', '_region_job'):
            job = getattr(self, name, None)
            if job is not None:
                self.after_cancel(job)
                setattr(self, name, None)
        super().destroy()

    def bind_wheel(self):
        def visit(widget):
            # Closed settings use the wheel to select a value; popups keep
            # their native list bindings and never receive the panel's tag.
            if isinstance(widget, ttk.Combobox):
                for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                    widget.bind(sequence, self.setting_wheel)
                return
            tags = widget.bindtags()
            if self.wheel_tag not in tags:
                widget.bindtags((self.wheel_tag,) + tags)
            for child in list(widget.children.values()):
                visit(child)
        visit(self.body)

    def setting_wheel(self, event):
        widget = event.widget
        if widget.instate(('disabled',)) or self.popup_open():
            return 'break'
        values = widget.cget('values')
        if isinstance(values, str):
            values = widget.tk.splitlist(values)
        if not values:
            return 'break'
        if getattr(event, 'num', None) in (4, 5):
            step = -1 if event.num == 4 else 1
        elif event.delta:
            step = -max(1, round(abs(event.delta) / 120)) * (1 if event.delta > 0 else -1)
        else:
            return 'break'
        current = widget.current()
        index = 0 if current < 0 else max(0, min(len(values) - 1, current + step))
        if index != current:
            widget.current(index)
            widget.event_generate('<<ComboboxSelected>>')
        return 'break'

    def popup_open(self):
        def visit(widget):
            if isinstance(widget, ttk.Combobox):
                popup = str(widget) + '.popdown'
                if widget.tk.call('winfo', 'exists', popup) and widget.tk.call('winfo', 'ismapped', popup):
                    return True
            return any(visit(child) for child in list(widget.children.values()))
        return visit(self.body)

    def wheel(self, event):
        if isinstance(event.widget, ttk.Combobox):
            return
        # A posted list scrolls independently; never move its parent panel.
        if self.popup_open():
            return 'break'
        if getattr(event, 'num', None) == 4:
            amount = -3
        elif getattr(event, 'num', None) == 5:
            amount = 3
        else:
            delta = event.delta
            if not delta:
                return 'break'
            amount = -max(1, round(abs(delta) / 120)) * (1 if delta > 0 else -1) * 3
        self.scroll('scroll', amount, 'units')
        return 'break'


class TableTooltip:
    def __init__(self, tree):
        self.tree = tree
        self.pending = None
        self.window = None
        self.row = None
        self.text = ''
        self.position = (0, 0)
        tree.bind('<Motion>', self.motion, add='+')
        for sequence in ('<Leave>', '<ButtonPress>', '<MouseWheel>', '<Configure>', '<<TreeviewSelect>>'):
            tree.bind(sequence, self.hide, add='+')

    def motion(self, event):
        row = self.tree.identify_row(event.y)
        if not row or self.tree.identify_region(event.x, event.y) not in ('cell', 'tree'):
            self.hide()
            return
        parent = self.tree.parent(row)
        text = self.tree.item(parent or row, 'text')
        if parent:
            text += '\n' + self.tree.item(row, 'text')
            name = self.tree.set(row, 'name')
            if name and name not in self.tree.item(row, 'text'):
                text += '\n' + name
        self.position = (event.x_root + 14, event.y_root + 20)
        if row == self.row and text == self.text:
            return
        self.hide()
        self.row, self.text = row, text
        self.pending = self.tree.after(400, self.show)

    def show(self):
        self.pending = None
        if not self.row or not self.tree.exists(self.row):
            return
        owner = self.tree.winfo_toplevel()
        colors = owner.palette
        self.window = tk.Toplevel(owner)
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        label = tk.Label(self.window, text=self.text, background=colors['surface'], foreground=colors['text'], relief='solid', borderwidth=1, padx=8, pady=5, justify='left', wraplength=min(900, owner.winfo_screenwidth() - 40))
        label.pack()
        self.window.update_idletasks()
        x, y = self.position
        x = max(0, min(x, owner.winfo_screenwidth() - self.window.winfo_reqwidth() - 8))
        y = max(0, min(y, owner.winfo_screenheight() - self.window.winfo_reqheight() - 8))
        self.window.geometry(f'+{x}+{y}')

    def hide(self, event=None):
        if self.pending is not None:
            self.tree.after_cancel(self.pending)
            self.pending = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
        self.row = None
        self.text = ''
