"""Create menu sprites using registered textures and a unique fragment hash."""
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from searchable_combo import edit_shortcut


class RecordDialog(simpledialog.Dialog):
    def __init__(self, owner, document, texture, duplicate=False):
        self.owner = owner
        self.document = document
        self.texture = texture
        self.result = None
        super().__init__(owner, owner.t('duplicate_record_title' if duplicate else 'create_record_title'))

    def body(self, master):
        from appearance import schedule_windows_title_bar
        self.palette = self.owner.palette
        self.configure(background=self.palette['background'])
        master.configure(background=self.palette['background'])
        schedule_windows_title_bar(self, self.owner.theme_mode)
        ttk.Label(master, text=self.document.path.stem, wraplength=480).grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 10))
        ttk.Label(master, text=self.owner.t('texture_label')).grid(row=1, column=0, sticky='w', padx=(0, 8))
        self.texture_var = tk.StringVar(value=self.texture)
        textures = sorted(self.owner.project.texture_names.values(), key=str.casefold)
        ttk.Combobox(master, textvariable=self.texture_var, values=textures, state='readonly', width=48).grid(row=1, column=1, sticky='ew')
        ttk.Label(master, text=self.owner.t('new_fragment_hash')).grid(row=2, column=0, sticky='w', padx=(0, 8), pady=8)
        self.hash_entry = ttk.Entry(master, exportselection=False)
        self.hash_entry.grid(row=2, column=1, sticky='ew', pady=8)
        self.hash_entry.insert(0, f'0x{self.owner.project.next_fragment_hash(self.document):08X}')
        self.hash_entry.bind('<Control-KeyPress>', lambda event: edit_shortcut(self.hash_entry, event))
        self.hash_entry.selection_range(0, 'end')
        master.columnconfigure(1, weight=1)
        return self.hash_entry

    def buttonbox(self):
        bar = ttk.Frame(self)
        ttk.Button(bar, text=self.owner.t('create_record_confirm'), command=self.ok).pack(side='left', padx=5)
        ttk.Button(bar, text=self.owner.t('cancel_record'), command=self.cancel).pack(side='left', padx=5)
        bar.pack(pady=(0, 10))
        self.bind('<Return>', self.ok)
        self.bind('<Escape>', self.cancel)

    def validate(self):
        try:
            text = self.hash_entry.get().strip()
            value = int(text, 16) if text.lower().startswith('0x') else int(text, 10)
            if not 1 <= value <= 0xFFFFFFFF:
                raise ValueError(self.owner.t('error_fragment_hash'))
            if any(record.document is self.document and record.fragment_hash == value for record in self.owner.project.records):
                raise ValueError(self.owner.t('error_fragment_duplicate'))
        except ValueError as error:
            messagebox.showerror(self.owner.t('error_title'), str(error), parent=self)
            return False
        self.result = self.texture_var.get(), value
        return True
