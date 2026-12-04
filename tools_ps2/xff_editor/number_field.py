"""Numeric entry with horizontal mouse dragging and ordinary text input."""
import math
from tkinter import ttk
from searchable_combo import edit_shortcut


class DragNumber(ttk.Entry):
    def __init__(self, parent, *, step, begin, change, finish, cancel, undo, redo, **options):
        super().__init__(parent, justify='center', cursor='sb_h_double_arrow', exportselection=False, **options)
        self.step = step
        self.begin = begin
        self.change = change
        self.finish = finish
        self.cancel = cancel
        self.undo_model = undo
        self.redo_model = redo
        self._text_history = []
        self._text_future = []
        self._text_job = None
        self._text_before = None
        self._press = None
        self._scrubbing = False
        self.bind('<ButtonPress-1>', self.press)
        self.bind('<B1-Motion>', self.motion)
        self.bind('<ButtonRelease-1>', self.release)
        self.bind('<Double-Button-1>', self.edit_text)
        self.bind('<Escape>', self.escape)
        self.bind('<Control-KeyPress>', self.shortcut)
        self.bind('<KeyPress>', self.track_input)
        self.bind('<Destroy>', self.cleanup, add='+')

    def set_value(self, text):
        if self._text_job is not None:
            self.after_cancel(self._text_job)
        self._text_job = None
        self._text_before = None
        self._text_history.clear()
        self._text_future.clear()
        self.delete(0, 'end')
        self.insert(0, text)

    def track_input(self, event=None):
        self.flush_input()
        self._text_before = (self.get(), self.index('insert'))
        self._text_job = self.after_idle(self.flush_input)

    def flush_input(self):
        if self._text_job is not None:
            self.after_cancel(self._text_job)
        self._text_job = None
        before, self._text_before = self._text_before, None
        if before is not None and before[0] != self.get():
            self._text_history.append(before)
            self._text_future.clear()

    def restore_text(self, state):
        text, cursor = state
        self.delete(0, 'end')
        self.insert(0, text)
        self.icursor(cursor)
        self.selection_clear()

    def shortcut(self, event):
        key = event.keysym.lower()
        if self.tk.call('tk', 'windowingsystem') == 'win32':
            key = {65: 'a', 67: 'c', 86: 'v', 88: 'x', 89: 'y', 90: 'z'}.get(event.keycode, key)
        if key in ('z', 'y'):
            self.flush_input()
            redo = key == 'y' or bool(event.state & 1)
            source, target = (self._text_future, self._text_history) if redo else (self._text_history, self._text_future)
            if source:
                target.append((self.get(), self.index('insert')))
                self.restore_text(source.pop())
            elif not redo or not self._text_history:
                self.redo_model() if redo else self.undo_model()
            return 'break'
        if key in ('v', 'x'):
            self.track_input()
            result = edit_shortcut(self, event)
            self.flush_input()
            return result
        return edit_shortcut(self, event)

    def cleanup(self, event):
        if event.widget is self and self._text_job is not None:
            self.after_cancel(self._text_job)
            self._text_job = None

    def press(self, event):
        self._press = None
        self.configure(cursor='xterm')
        try:
            value = float(self.get())
        except ValueError:
            return
        if math.isfinite(value):
            self._press = event.x_root, value

    def motion(self, event):
        if self._press is None:
            return
        start, value = self._press
        dx = event.x_root - start
        if not self._scrubbing:
            if abs(dx) < 4:
                return 'break'
            if not self.begin():
                self._press = None
                return 'break'
            self._scrubbing = True
            self.selection_clear()
            self.configure(cursor='sb_h_double_arrow')
            self.grab_set()
        multiplier = 10 if event.state & 1 else 0.1 if event.state & 4 else 1
        value += math.trunc(dx / 4) * self.step * multiplier
        if not self.change(value):
            self.cancel_scrub()
        return 'break'

    def release(self, event):
        self._press = None
        if self._scrubbing:
            self._scrubbing = False
            if self.grab_current() is self:
                self.grab_release()
            self.configure(cursor='sb_h_double_arrow')
            self.finish()
            return 'break'

    def edit_text(self, event):
        self._press = None
        self.configure(cursor='xterm')
        self.selection_range(0, 'end')
        self.icursor('end')
        return 'break'

    def cancel_scrub(self):
        active = self._scrubbing
        self._press = None
        self._scrubbing = False
        if self.grab_current() is self:
            self.grab_release()
        self.configure(cursor='sb_h_double_arrow')
        if active:
            self.cancel()

    def escape(self, event):
        self.cancel_scrub()
        # The editor's Escape binding also clears the current record selection.
