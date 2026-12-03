"""File drops through TkDND's Tkinter integration."""
from tkinterdnd2 import COPY, DND_FILES, TkinterDnD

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
