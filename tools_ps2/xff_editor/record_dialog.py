"""Create named menu records and duplicate existing sprites."""
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from searchable_combo import SearchableCombobox, edit_shortcut
from record_names import hash_name


class RecordDialog(simpledialog.Dialog):
    def __init__(self, owner, document, texture, duplicate=False, name=''):
        self.owner = owner
        self.document = document
        self.texture = texture
        self.duplicate = duplicate
        self.initial_name = name
        self.result = None
        super().__init__(owner, owner.t('duplicate_record_title' if duplicate else 'create_record_title'))

    def body(self, master):
        from appearance import schedule_windows_title_bar
        self.palette = self.owner.palette
        self.configure(background=self.palette['background'])
        master.configure(background=self.palette['background'])
        schedule_windows_title_bar(self, self.owner.theme_mode)
        self.documents = {document.path.stem: document for document in self.owner.project.documents}
        self.table_var = tk.StringVar(value=self.document.path.stem if self.document else '')
        ttk.Label(master, text=self.owner.t('menu_preview_table')).grid(row=0, column=0, sticky='w', padx=(0, 8), pady=(0, 10))
        self.table_box = SearchableCombobox(master, textvariable=self.table_var, values=sorted(self.documents), state='disabled' if self.duplicate else 'readonly', width=48, search_label=self.owner.t('menu_preview_search'))
        self.table_box.grid(row=0, column=1, sticky='ew', pady=(0, 10))
        ttk.Label(master, text=self.owner.t('new_fragment_name')).grid(row=1, column=0, sticky='w', padx=(0, 8))
        self.name_var = tk.StringVar(value=self.initial_name)
        self.name_entry = ttk.Entry(master, textvariable=self.name_var, exportselection=False, width=48)
        self.name_entry.grid(row=1, column=1, sticky='ew')
        self.name_entry.bind('<Control-KeyPress>', lambda event: edit_shortcut(self.name_entry, event))
        self.name_entry.selection_range(0, 'end')
        self.symbol_var = tk.StringVar()
        self.hash_var = tk.StringVar()
        ttk.Label(master, textvariable=self.hash_var).grid(row=2, column=1, sticky='w', pady=4)
        ttk.Label(master, textvariable=self.symbol_var, wraplength=480).grid(row=3, column=0, columnspan=2, sticky='w', pady=(0, 10))
        ttk.Label(master, text=self.owner.t('texture_label')).grid(row=4, column=0, sticky='w', padx=(0, 8))
        self.texture_var = tk.StringVar(value=self.texture or self.owner.project.textures[0])
        textures = sorted(self.owner.project.texture_names.values(), key=str.casefold)
        ttk.Combobox(master, textvariable=self.texture_var, values=textures, state='readonly', width=48).grid(row=4, column=1, sticky='ew')
        self.name_var.trace_add('write', self.update_name)
        self.table_var.trace_add('write', self.update_name)
        self.update_name()
        master.columnconfigure(1, weight=1)
        return self.name_entry

    def update_name(self, *_):
        name = self.name_var.get()
        self.document = self.documents.get(self.table_var.get())
        self.symbol_var.set('SpriteMenuPartsDef_' + self.document.path.stem + '_' + name if name and self.document else '')
        try:
            self.hash_var.set(f'0x{hash_name(name):08X}' if name else '')
        except UnicodeEncodeError:
            self.hash_var.set('')

    def buttonbox(self):
        bar = ttk.Frame(self)
        key = 'duplicate_record_confirm' if self.duplicate else 'create_record_confirm'
        ttk.Button(bar, text=self.owner.t(key), command=self.ok).pack(side='left', padx=5)
        ttk.Button(bar, text=self.owner.t('cancel_record'), command=self.cancel).pack(side='left', padx=5)
        bar.pack(pady=(0, 10))
        self.bind('<Return>', self.ok)
        self.bind('<Escape>', self.cancel)

    def validate(self):
        try:
            if self.document is None:
                messagebox.showerror(self.owner.t('error_title'), self.owner.t('select_record_table'), parent=self)
                return False
            self.owner.project.validate_record_name(self.document, self.name_var.get())
        except ValueError as error:
            messagebox.showerror(self.owner.t('error_title'), self.owner.error_text(error), parent=self)
            return False
        self.result = self.document, self.texture_var.get(), self.name_var.get()
        return True
