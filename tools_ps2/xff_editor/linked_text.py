"""Selectable, read-only text with links that do not activate during text selection."""
import tkinter as tk
from tkinter import ttk


class LinkedText(tk.Text):
    def __init__(self, master, owner, **kwargs):
        kwargs.setdefault('height', 1)
        kwargs.setdefault('width', 1)
        super().__init__(master, wrap='word', borderwidth=0, highlightthickness=0, padx=0, pady=0, cursor='xterm', exportselection=False, state='disabled', **kwargs)
        self.owner = owner
        self._callbacks = {}
        self._link_bindings = []
        self._press = None
        self._size_job = None
        self.bind('<ButtonPress-1>', self.press, add='+')
        self.bind('<Control-KeyPress>', self.shortcut)
        self.bind('<<Copy>>', self.copy)
        self.bind('<Configure>', self.schedule_size)
        self.bind('<Destroy>', self.cleanup, add='+')
        self.apply_theme()

    def apply_theme(self):
        palette = self.owner.palette
        self.configure(background=palette['background'], foreground=palette['text'], selectbackground=palette['accent'], selectforeground=palette['selection'], font=ttk.Style(self).lookup('.', 'font') or 'TkDefaultFont')
        color = '#70b7ff' if self.owner.theme_mode == 'dark' else '#0759b8'
        for tag in self._callbacks:
            self.tag_configure(tag, foreground=color, underline=True)

    def set_content(self, text, links=()):
        resolved = []
        for label, callback in links:
            start = text.find(label)
            if start >= 0:
                resolved.append((label, start, callback))
        signature = text, tuple((label, start) for label, start, _ in resolved)
        if signature == getattr(self, '_content_signature', None):
            self._callbacks = {f'link{index}': callback for index, (_, _, callback) in enumerate(resolved)}
            return
        self._content_signature = signature
        for command in self._link_bindings:
            self.deletecommand(command)
        self._link_bindings.clear()
        for tag in self._callbacks:
            self.tag_delete(tag)
        self._callbacks = {}
        self.configure(state='normal')
        self.delete('1.0', 'end')
        self.insert('1.0', text)
        for label, start, callback in resolved:
            tag = f'link{len(self._callbacks)}'
            self._callbacks[tag] = callback
            self.tag_add(tag, f'1.0+{start}c', f'1.0+{start + len(label)}c')
            self._link_bindings.append(self.tag_bind(tag, '<Enter>', lambda event: self.configure(cursor='hand2')))
            self._link_bindings.append(self.tag_bind(tag, '<Leave>', lambda event: self.configure(cursor='xterm')))
            self._link_bindings.append(self.tag_bind(tag, '<ButtonRelease-1>', lambda event, tag=tag: self.follow(tag, event)))
        self.configure(state='disabled', height=max(1, text.count('\n') + 1))
        self.apply_theme()
        self.schedule_size()

    def press(self, event):
        self._press = event.x, event.y
        self.focus_set()

    def follow(self, tag, event):
        if self._press is None or sum(abs(a - b) for a, b in zip(self._press, (event.x, event.y))) > 4:
            return
        if self.tag_ranges('sel'):
            return
        callback = self._callbacks.get(tag)
        if callback:
            callback()
            return 'break'

    def copy(self, event=None):
        if self.tag_ranges('sel'):
            self.clipboard_clear()
            self.clipboard_append(self.get('sel.first', 'sel.last'))
        return 'break'

    def shortcut(self, event):
        key = event.keysym.lower()
        if self.tk.call('tk', 'windowingsystem') == 'win32':
            key = {65: 'a', 67: 'c'}.get(event.keycode, key)
        if key == 'a':
            self.tag_add('sel', '1.0', 'end-1c')
            return 'break'
        if key == 'c':
            return self.copy(event)

    def schedule_size(self, event=None):
        if self._size_job is None:
            self._size_job = self.after_idle(self.fit_height)

    def fit_height(self):
        self._size_job = None
        if self.winfo_width() < 30:
            return
        count = self.count('1.0', 'end', 'displaylines')
        height = max(1, count[0] if count else 1)
        if int(self.cget('height')) != height:
            self.configure(height=height)

    def cleanup(self, event):
        if event.widget is self and self._size_job is not None:
            self.after_cancel(self._size_job)
            self._size_job = None
