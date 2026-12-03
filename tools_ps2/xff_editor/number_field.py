"""Numeric entry with horizontal mouse dragging and ordinary text input."""
import math
from tkinter import ttk


class DragNumber(ttk.Entry):
    def __init__(self, parent, *, step, begin, change, finish, cancel, **options):
        super().__init__(parent, justify='center', cursor='sb_h_double_arrow', **options)
        self.step = step
        self.begin = begin
        self.change = change
        self.finish = finish
        self.cancel = cancel
        self._press = None
        self._scrubbing = False
        self.bind('<ButtonPress-1>', self.press)
        self.bind('<B1-Motion>', self.motion)
        self.bind('<ButtonRelease-1>', self.release)
        self.bind('<Double-Button-1>', self.edit_text)
        self.bind('<Escape>', self.escape)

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
