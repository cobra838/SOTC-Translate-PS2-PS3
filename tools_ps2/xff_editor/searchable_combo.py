"""Readonly table combobox with a searchable popup and layout-independent editing."""
import tkinter as tk
from tkinter import font as tkfont, ttk


def edit_shortcut(entry, event):
    key = event.keysym.lower()
    if entry.tk.call('tk', 'windowingsystem') == 'win32':
        key = {65: 'a', 67: 'c', 86: 'v', 88: 'x', 89: 'y', 90: 'z'}.get(event.keycode, key)
    if key in ('z', 'y'):
        redo = key == 'y' or bool(getattr(event, 'state', 0) & 1)
        command = getattr(entry, 'edit_redo' if redo else 'edit_undo', None)
        if command is not None:
            command()
            return 'break'
        return None
    if key == 'a':
        entry.selection_range(0, 'end')
        entry.icursor('end')
        return 'break'
    if key not in ('c', 'x', 'v'):
        return None
    if key in ('c', 'x'):
        if entry.selection_present():
            first, last = entry.index('sel.first'), entry.index('sel.last')
            entry.clipboard_clear()
            entry.clipboard_append(entry.get()[first:last])
            if key == 'x':
                entry.delete(first, last)
        return 'break'
    try:
        text = entry.clipboard_get()
    except tk.TclError:
        return 'break'
    if entry.selection_present():
        first, last = entry.index('sel.first'), entry.index('sel.last')
        entry.delete(first, last)
        entry.icursor(first)
    entry.insert('insert', text.replace('\r', '').replace('\n', ''))
    return 'break'


class TextEntry(ttk.Entry):
    """Text shortcuts and local undo history for editable single-line fields."""
    def __init__(self, master, **options):
        options.setdefault('exportselection', False)
        variable = options.get('textvariable')
        if variable is None:
            variable = options['textvariable'] = tk.StringVar(master=master)
        super().__init__(master, **options)
        self._text_variable = variable
        self._text_history = [self.get()]
        self._history_index = 0
        self._history_job = None
        self._restoring_text = False
        self._history_trace = variable.trace_add('write', self.queue_history)
        self.bind('<Control-KeyPress>', lambda event: edit_shortcut(self, event))
        self.bind('<<SelectAll>>', self.select_all)
        self.bind('<<Undo>>', lambda event: self.edit_undo())
        self.bind('<<Redo>>', lambda event: self.edit_redo())
        self.bind('<Destroy>', self.cleanup_history, add='+')

    def select_all(self, event=None):
        self.selection_range(0, 'end')
        self.icursor('end')
        return 'break'

    def queue_history(self, *_):
        if self._restoring_text:
            return
        if self.instate(('readonly',)) or self.instate(('disabled',)):
            if self._history_job is not None:
                self.after_cancel(self._history_job)
                self._history_job = None
            self._text_history = [self.get()]
            self._history_index = 0
        elif self._history_job is None:
            self._history_job = self.after_idle(self.save_history)

    def save_history(self):
        if self._history_job is not None:
            self.after_cancel(self._history_job)
            self._history_job = None
        value = self.get()
        if value != self._text_history[self._history_index]:
            del self._text_history[self._history_index + 1:]
            self._text_history.append(value)
            self._history_index += 1

    def restore_text(self):
        self._restoring_text = True
        try:
            self._text_variable.set(self._text_history[self._history_index])
            self.selection_clear()
            self.icursor('end')
        finally:
            self._restoring_text = False

    def edit_undo(self):
        if not self.instate(('readonly',)) and not self.instate(('disabled',)):
            self.save_history()
            if self._history_index > 0:
                self._history_index -= 1
                self.restore_text()
        return 'break'

    def edit_redo(self):
        if not self.instate(('readonly',)) and not self.instate(('disabled',)):
            self.save_history()
            if self._history_index + 1 < len(self._text_history):
                self._history_index += 1
                self.restore_text()
        return 'break'

    def cleanup_history(self, event):
        if event.widget is self:
            if self._history_job is not None:
                self.after_cancel(self._history_job)
                self._history_job = None
            self._text_variable.trace_remove('write', self._history_trace)


class SearchableCombobox(ttk.Combobox):
    def __init__(self, master, search_label='Search:', **kwargs):
        super().__init__(master, **kwargs)
        self.search_label = search_label
        self.popup = None
        self.query = None
        self._query_trace = None
        self._outside_binding = None
        self._configure_binding = None
        self._focus_job = None
        self._matches = []
        # Entry class bindings allow ordinary mouse selection in the closed field.
        self.bindtags(tuple('TEntry' if tag == 'TCombobox' else tag for tag in self.bindtags()))
        self.bind('<ButtonPress-1>', self.press)
        self.bind('<MouseWheel>', self.scroll_choice)
        self.bind('<Button-4>', lambda event: self.scroll_choice(event, -1))
        self.bind('<Button-5>', lambda event: self.scroll_choice(event, 1))
        self.bind('<Down>', self.open)
        self.bind('<Alt-Down>', self.open)
        self.bind('<Return>', self.open)
        self.bind('<Escape>', lambda event: self.close() or 'break')
        self.bind('<Destroy>', self.destroyed, add='+')

    def press(self, event):
        if self.instate(['disabled']):
            return 'break'
        self.focus_set()
        self.selection_range(0, 'end')
        if self.popup is None:
            self.open()
        else:
            self.close()
        return 'break'

    def open(self, event=None):
        if self.instate(['disabled']):
            return 'break'
        if self.popup is not None:
            self.search.focus_set()
            return 'break'
        self.popup = popup = tk.Toplevel(self, borderwidth=0, highlightthickness=0)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.winfo_toplevel())
        style = ttk.Style(self)
        border = style.lookup('TEntry', 'bordercolor') or '#414957'
        frame = tk.Frame(popup, borderwidth=0, highlightthickness=1, highlightbackground=border)
        frame.pack(fill='both', expand=True)
        bar = ttk.Frame(frame, padding=5)
        bar.pack(fill='x')
        ttk.Label(bar, text=self.search_label).pack(side='left', padx=(0, 5))
        self.query = tk.StringVar(master=popup)
        self.search = TextEntry(bar, textvariable=self.query, exportselection=False)
        self.search.pack(side='left', fill='x', expand=True)
        self.search.bind('<Control-KeyPress>', self.search_shortcut)
        for virtual, keycode in [('<<Copy>>', 67), ('<<Paste>>', 86), ('<<Cut>>', 88), ('<<SelectAll>>', 65)]:
            self.search.bind(virtual, lambda event, keycode=keycode: self.search_shortcut(type('Key', (), {'keysym': {65: 'a', 67: 'c', 86: 'v', 88: 'x'}[keycode], 'keycode': keycode})()))
        self.search.bind('<Down>', self.focus_results)
        self.search.bind('<Return>', self.choose)
        ttk.Button(bar, text='\u00d7', width=3, command=lambda: self.query.set('')).pack(side='left', padx=(4, 0))
        body = ttk.Frame(frame)
        body.pack(fill='both', expand=True, padx=4, pady=(0, 4))
        font = style.lookup('TCombobox', 'font') or 'TkDefaultFont'
        self.results = tk.Listbox(body, height=12, font=font, exportselection=False, activestyle='none', borderwidth=0, highlightthickness=0, selectborderwidth=0, background=style.lookup('TEntry', 'fieldbackground'), foreground=style.lookup('TEntry', 'foreground'), selectbackground=style.lookup('Treeview', 'background', ('selected',)), selectforeground=style.lookup('Treeview', 'foreground', ('selected',)))
        metrics = tkfont.Font(self, font=font)
        self._content_width = max([0] + [metrics.measure(name) for name in self.cget('values')])
        self.results.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(body, orient='vertical', command=self.results.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal = self.horizontal_scrollbar = ttk.Scrollbar(body, orient='horizontal', command=self.results.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.results.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.results.bind('<ButtonRelease-1>', self.choose)
        self.results.bind('<Return>', self.choose)
        self.results.bind('<Control-KeyPress>', self.result_shortcut)
        self.results.bind('<<Copy>>', self.copy_result)
        self.results.bind('<MouseWheel>', self.scroll_popup)
        self.search.bind('<MouseWheel>', self.scroll_popup)
        popup.bind('<Escape>', lambda event: self.close() or 'break')
        popup.bind('<FocusOut>', self.focus_out)
        self._query_trace = self.query.trace_add('write', self.filter_results)
        self.filter_results()
        popup.deiconify()
        popup.focus_force()
        self.search.focus_set()
        owner = self.winfo_toplevel()
        self._outside_binding = owner.bind('<ButtonPress-1>', self.outside_press, add='+')
        self._configure_binding = owner.bind('<Configure>', self.owner_configure, add='+')
        return 'break'

    def filter_results(self, *_):
        words = self.query.get().casefold().split()
        self._matches = [name for name in self.cget('values') if all(word in name.casefold() for word in words)]
        self.results.delete(0, 'end')
        if self._matches:
            self.results.insert('end', *self._matches)
            index = self._matches.index(self.get()) if self.get() in self._matches else 0
            self.results.selection_set(index)
            self.results.activate(index)
            self.results.see(index)
        self.results.configure(height=max(1, min(16, len(self._matches))))
        width = min(max(self.winfo_width(), 380), self.winfo_screenwidth() - 20)
        if self._content_width + 28 > width:
            self.horizontal_scrollbar.grid()
        else:
            self.horizontal_scrollbar.grid_remove()
        self.position_popup()

    def position_popup(self):
        popup = self.popup
        popup.update_idletasks()
        width = min(max(self.winfo_width(), 380), popup.winfo_screenwidth() - 20)
        height = popup.winfo_reqheight()
        x = max(0, min(self.winfo_rootx(), popup.winfo_screenwidth() - width))
        y = self.winfo_rooty() + self.winfo_height()
        if y + height > popup.winfo_screenheight():
            y = max(0, self.winfo_rooty() - height)
        popup.geometry(f'{width}x{height}+{x}+{y}')

    def outside_press(self, event):
        # This handler also receives the arrow click that just opened the popup.
        if event.widget is not self:
            self.close(False)
            self.winfo_toplevel().focus_force()
            event.widget.focus_set()

    def scroll_popup(self, event):
        steps = int(-event.delta / 120) if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
        self.results.yview_scroll(steps * 4, 'units')
        return 'break'

    def scroll_choice(self, event, direction=None):
        if self.instate(['disabled']):
            return 'break'
        if self.popup is not None:
            return self.scroll_popup(event)
        values = self.cget('values')
        if not values:
            return 'break'
        if direction is None:
            direction = -1 if event.delta > 0 else 1
        current = self.current()
        index = 0 if current < 0 else max(0, min(len(values) - 1, current + direction))
        if current != index:
            self.current(index)
            self.selection_range(0, 'end')
            self.focus_set()
            self.event_generate('<<ComboboxSelected>>')
        return 'break'

    def search_shortcut(self, event):
        key = event.keysym.lower()
        windows = self.tk.call('tk', 'windowingsystem') == 'win32'
        if (key == 'c' or (windows and event.keycode == 67)) and not self.search.get() and not self.search.selection_present():
            return self.copy_result(event)
        return edit_shortcut(self.search, event)

    def copy_result(self, event=None):
        selected = self.results.curselection()
        value = self._matches[int(selected[0])] if selected else self.get()
        if value:
            self.clipboard_clear()
            self.clipboard_append(value)
        return 'break'

    def result_shortcut(self, event):
        key = event.keysym.lower()
        windows = self.tk.call('tk', 'windowingsystem') == 'win32'
        if key == 'c' or (windows and event.keycode == 67):
            return self.copy_result(event)

    def focus_results(self, event=None):
        self.results.focus_set()
        return 'break'

    def choose(self, event=None):
        if event is not None and getattr(event, 'num', None) == 1:
            row = self.results.nearest(event.y)
            bounds = self.results.bbox(row)
            if not bounds or not bounds[1] <= event.y < bounds[1] + bounds[3]:
                return 'break'
            self.results.selection_clear(0, 'end')
            self.results.selection_set(row)
        selection = self.results.curselection()
        if selection:
            value = self._matches[int(selection[0])]
            self.set(value)
            self.close()
            self.event_generate('<<ComboboxSelected>>')
        return 'break'

    def owner_configure(self, event):
        if event.widget is self.winfo_toplevel():
            self.close(False)

    def focus_out(self, event=None):
        if self._focus_job is None:
            self._focus_job = self.after_idle(self.check_focus)

    def check_focus(self):
        self._focus_job = None
        if self.popup is None:
            return
        focus = self.focus_get()
        if focus is None or focus.winfo_toplevel() is not self.popup:
            self.close(False)

    def close(self, focus=True):
        if self.popup is None:
            return
        popup, self.popup = self.popup, None
        if self._focus_job is not None:
            self.after_cancel(self._focus_job)
            self._focus_job = None
        if self._query_trace is not None:
            self.query.trace_remove('write', self._query_trace)
            self._query_trace = None
        owner = self.winfo_toplevel()
        if self._outside_binding:
            owner.unbind('<ButtonPress-1>', self._outside_binding)
            self._outside_binding = None
        if self._configure_binding:
            owner.unbind('<Configure>', self._configure_binding)
            self._configure_binding = None
        popup.destroy()
        self.query = None
        if focus:
            # Destroying an active override-redirect window can leave Windows
            # keyboard focus unset, particularly inside a modal dialog.
            owner.focus_force()
            self.focus_set()

    def destroyed(self, event):
        if event.widget is self:
            self.close(False)
