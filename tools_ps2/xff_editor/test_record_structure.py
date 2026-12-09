"""Structural editing checks on real EU/US XFFs. Writes use temporary copies."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from model import Document, FIELDS, Project, read_definition, texture_reference
from record_names import add_export, hash_name, names_by_offset, symbols
from record_structure import REFERENCE_FIELDS, blank_record, resize_records, word

ROOT = Path(__file__).resolve().parents[2]
GUI = '--gui' in sys.argv
if GUI:
    sys.argv.remove('--gui')


def validate_container(test, data):
    _, sections, section, base, header = read_definition('<test>', data)
    test.assertEqual(word(data, 20), len(data))
    test.assertEqual(word(data, 76), header[4] + header[3] * 128)
    test.assertEqual(header[0], word(data, 76) + 40)
    for i in range(header[3]):
        offset = header[4] + i * 128
        for field in REFERENCE_FIELDS:
            encoded = word(data, base + offset + field)
            if encoded:
                cell = offset + field - (encoded & 0x3FFFF)
                test.assertGreaterEqual(cell, header[7])
                test.assertLess(cell, header[7] + header[6] * 12)
    symbols = [struct.unpack_from('<IIIBBH', data, word(data, 84) + i * 16) for i in range(word(data, 36))]
    for i, symbol in enumerate(symbols):
        test.assertEqual(word(data, word(data, 96) + i * 4), symbol[1])
    for n in range(word(data, 56)):
        kind, count, target, relptr, savedptr, rels, saved = struct.unpack_from('<7I', data, word(data, 100) + n * 28)
        test.assertEqual(kind, 9)
        for i in range(count):
            offset, info = struct.unpack_from('<II', data, rels + i * 8)
            test.assertLessEqual(offset + 4, sections[target][2])
            symbol = symbols[info >> 8]
            test.assertNotEqual(symbol[5], 0)
            addend = word(data, saved + i * 8)
            test.assertEqual(word(data, sections[target][7] + offset), (symbol[1] + addend) & 0xFFFFFFFF)
            if symbol[5] == section:
                test.assertLess(symbol[1] + addend, sections[section][2])
    return sections, base, header


class StructureTests(unittest.TestCase):
    def sources(self):
        for folder in ('test/nico_full_EU/files/_definitions/type_106', 'work_ps2/xff/US/type_106'):
            yield from sorted((ROOT / folder).glob('*.xff'))

    def test_identity_and_append_delete_across_originals(self):
        count = 0
        for path in self.sources():
            data, sections, section, base, header = read_definition(path)
            self.assertEqual(resize_records(data, list(range(header[3]))), data, path.name)
            if header[3]:
                key = texture_reference(data, base, header[4], sections[section][2])
                row = data[base + header[4]:base + header[4] + 128]
                output = resize_records(data, list(range(header[3])) + [None], row, key, 0xF1234567, 0)
                validate_container(self, output)
                self.assertEqual(resize_records(output, list(range(header[3]))), data, path.name)
            count += 1
        self.assertGreater(count, 800)

    def test_delete_first_middle_last_and_all(self):
        for path in self.sources():
            data, sections, section, base, header = read_definition(path)
            if not header[3]:
                continue
            for index in {0, header[3] // 2, header[3] - 1}:
                retained = [i for i in range(header[3]) if i != index]
                output = resize_records(data, retained)
                after_sections, after_base, after_header = validate_container(self, output)
                self.assertEqual(after_header[3], header[3] - 1)
                for new, old in enumerate(retained):
                    a, b = base + header[4] + old * 128, after_base + after_header[4] + new * 128
                    for relative in range(0, 128, 4):
                        if relative not in REFERENCE_FIELDS:
                            self.assertEqual(data[a + relative:a + relative + 4], output[b + relative:b + relative + 4])
                    self.assertEqual(texture_reference(data, base, a - base, sections[section][2]), texture_reference(output, after_base, b - after_base, after_sections[section][2]))
            validate_container(self, resize_records(data, []))

    def test_new_texture_and_repeated_edits(self):
        path = ROOT / 'test/nico_full_EU/files/_definitions/type_106/UK_TITLE_LAYOUT_TITLE_LAYOUT3.xff'
        data, sections, section, base, header = read_definition(path)
        key = 0x1234ABCD
        output = resize_records(data, list(range(header[3])) + [None], blank_record(), key, 1)
        ss, bb, hh = validate_container(self, output)
        self.assertEqual(hh[6], header[6] + 1)
        self.assertEqual(texture_reference(output, bb, hh[4] + header[3] * 128, ss[section][2]), key)
        output = resize_records(output, list(range(hh[3])) + [None], blank_record(), 0x76543210, 2)
        ss, bb, hh = validate_container(self, output)
        self.assertEqual(hh[6], header[6] + 2)
        output = resize_records(output, [])
        ss, bb, hh = validate_container(self, output)
        self.assertEqual(hh[3], 0)
        output = resize_records(output, [None], blank_record(), key, 3)
        ss, bb, hh = validate_container(self, output)
        self.assertEqual(hh[3], 1)
        self.assertEqual(texture_reference(output, bb, hh[4], ss[section][2]), key)

    def test_named_exports_and_original_hashes(self):
        exported = 0
        for path in self.sources():
            data, sections, section, base, header = read_definition(path)
            names = names_by_offset(data, path.stem)
            for offset, name in names.items():
                self.assertEqual(hash_name(name), word(data, offset + 4))
                exported += 1
            if not header[3]:
                continue
            key = texture_reference(data, base, header[4], sections[section][2])
            output = resize_records(data, list(range(header[3])) + [None], blank_record(), key, hash_name('TEST_NAMED_RECORD'))
            output = add_export(output, path.stem, 'TEST_NAMED_RECORD', header[3])
            ss, bb, hh = validate_container(self, output)
            self.assertEqual(word(output, 36), word(data, 36) + 1)
            decoded = names_by_offset(output, path.stem)
            self.assertEqual(decoded[bb + hh[4] + header[3] * 128], 'TEST_NAMED_RECORD')
            for old_offset, name in names.items():
                index = (old_offset - base - header[4]) // 128
                self.assertEqual(decoded[bb + hh[4] + index * 128], name)
            remaining = resize_records(output, list(range(header[3])))
            validate_container(self, remaining)
            self.assertFalse(any(name.endswith('_TEST_NAMED_RECORD') for name, fields in symbols(remaining)))
        self.assertGreater(exported, 10000)
        self.assertEqual(hash_name('TITLE_Gallery'), 0xF725B238)
        self.assertEqual(hash_name('TITLE_ico_Traler'), 0xBC7A6C7D)

    def test_names_validation_and_empty_table(self):
        project = Project(ROOT / 'test/nico_full_EU/files/_definitions')
        first = next(record for record in project.records if record.table == 'UK_TITLE_LAYOUT_TITLE_LAYOUT3')
        document = first.document
        before = document.state()
        for name in ('', 'with space', 'NULL', '\u0438\u043c\u044f'):
            with self.assertRaises(ValueError):
                project.create_record(document, first.texture, name)
            self.assertEqual(document.state(), before)
        fresh = project.create_record(document, first.texture, first.name)
        self.assertEqual(fresh.name, first.name)
        self.assertEqual(fresh.rect, (0, 0, 16, 16))
        created = project.create_record(document, 'nto/number_set_uk.nto', 'CUSTOM_RECORD')
        self.assertEqual(created.name, 'CUSTOM_RECORD')
        duplicate = project.create_record(document, first.texture, template=created)
        self.assertEqual(duplicate.name, created.name)
        duplicate = project.create_record(document, first.texture, 'CUSTOM_COPY', template=duplicate)
        self.assertEqual(duplicate.name, 'CUSTOM_COPY')
        for record in list(record for record in project.records if record.document is document):
            current = next(item for item in project.records if item.document is document)
            project.delete_record(current)
        created = project.create_record(document, first.texture, 'AFTER_EMPTY')
        self.assertEqual(created.name, 'AFTER_EMPTY')
        self.assertEqual(created.index, 1)
        validate_container(self, document.build())

    def test_model_save_reload_and_source_guard(self):
        original_root = ROOT / 'test/nico_full_EU/files/_definitions'
        path = original_root / 'type_106/UK_TITLE_LAYOUT_TITLE_LAYOUT3.xff'
        source = path.read_bytes()
        with tempfile.TemporaryDirectory(prefix='sotc-structure-') as name:
            folder = Path(name)
            (folder / 'type_106').mkdir()
            (folder / 'type_001').mkdir()
            for texture in (original_root / 'type_001').glob('*.xff'):
                (folder / 'type_001' / texture.name).write_bytes(texture.read_bytes())
            target = folder / 'type_106' / path.name
            target.write_bytes(source)
            project = Project(folder)
            first = project.records[0]
            document = first.document
            first.update({'u': 10.25})
            created = project.create_record(document, first.texture, template=first)
            self.assertEqual(created.value('u'), 10.25)
            self.assertEqual(project.records[0].value('u'), 10.25)
            created.update({'position_y': -99.5})
            output = document.build()
            self.assertEqual(project.save(), 1)
            self.assertFalse(document.dirty)
            reloaded = Project(folder)
            self.assertEqual(len(reloaded.records), 8)
            self.assertEqual(reloaded.records[-1].value('position_y'), -99.5)
            self.assertEqual(reloaded.records[-1].name, first.name)
            validate_container(self, output)
            self.assertEqual(target.read_bytes(), output)
            project.delete_record(project.records[0])
            target.write_bytes(b'changed elsewhere')
            with self.assertRaises(ValueError):
                project.save()
            self.assertEqual(target.read_bytes(), b'changed elsewhere')
        self.assertEqual(path.read_bytes(), source)

    @unittest.skipUnless(GUI, 'Use --gui for UI checks')
    def test_gui_structure_history_preview_and_dialog(self):
        from ui import Editor
        from record_dialog import RecordDialog
        app = Editor()
        try:
            app.withdraw()
            callbacks = []
            app.report_callback_exception = lambda *error: callbacks.append(error)
            app.report_error = lambda error: self.fail(str(error))
            app.load_project(ROOT / 'test/nico_full_EU/files/_definitions')
            app.load_image(ROOT / 'test/text_menu_en/bonus_font.png')
            app.update()
            first = next(record for record in app.records if record.table == 'UK_TITLE_LAYOUT_TITLE_LAYOUT3')
            app.select_record(first)
            app.open_table_preview(first.table)
            preview = app._menu_preview_instance
            document = first.document
            original = document.build()
            first_u = first.value('u')
            with patch('record_dialog.RecordDialog') as dialog:
                dialog.return_value.result = document, first.texture, first.name
                app.create_record(duplicate=True)
            self.assertEqual(len(app.project.tables[0x29DD76F0]), 8)
            self.assertEqual(len(preview.records), 8)
            created = app.selected
            group = app.create_edit(created)
            group.update({'u': 19.25})
            app.remember_changes(group.before)
            app.changed()
            self.assertEqual(app.selected.value('u'), 19.25)
            app.undo()
            self.assertEqual(app.selected.value('u'), first_u)
            app.undo()
            self.assertEqual(document.build(), original)
            self.assertEqual(len(preview.records), 7)
            app.redo()
            self.assertEqual(len(preview.records), 8)
            app.redo()
            self.assertEqual(app.selected.value('u'), 19.25)
            with patch('ui.messagebox.askyesno', return_value=True):
                app.delete_record()
            self.assertEqual(len(preview.records), 7)
            app.undo()
            self.assertEqual(len(preview.records), 8)
            self.assertEqual(app.selected.value('u'), 19.25)
            app.redo()
            self.assertEqual(len(preview.records), 7)
            self.assertEqual(document.path.read_bytes(), original)
            # Exercise the actual creation dialog without requiring interaction.
            app.after(100, lambda: next(window for window in app.winfo_children() if isinstance(window, RecordDialog)).ok())
            dialog = RecordDialog(app, document, first.texture, duplicate=True, name=first.name)
            self.assertIsNotNone(dialog.result)
            self.assertEqual(callbacks, [])
            app.clear_selection()
            self.assertIsNone(app.selected)
            with patch('record_dialog.RecordDialog') as choice:
                choice.return_value.result = document, first.texture, 'CREATED_WITHOUT_SELECTION'
                app.create_record()
                choice.assert_called_once()
                self.assertIsNone(choice.call_args.args[1])
            self.assertEqual(app.selected.name, 'CREATED_WITHOUT_SELECTION')
            self.assertEqual(app.selected.rect, (0, 0, 16, 16))
            self.assertEqual(app.selected.value('position_x'), 0)
            app.undo()
            self.assertIsNone(app.selected)
            app.redo()
            self.assertEqual(app.selected.name, 'CREATED_WITHOUT_SELECTION')
            # Exercise table selection inside the actual standalone creation dialog.
            def submit_create():
                window = next(window for window in app.winfo_children() if isinstance(window, RecordDialog))
                window.table_var.set(document.path.stem)
                window.name_var.set(first.name)
                self.assertIn(document.path.stem, window.symbol_var.get())
                window.ok()
            app.after(100, submit_create)
            choice = RecordDialog(app, None, first.texture)
            self.assertEqual(choice.result, (document, first.texture, first.name))
            # Open and choose from the actual popup, then type into the name field.
            typed = []
            def choose_and_type():
                window = next(window for window in app.winfo_children() if isinstance(window, RecordDialog))
                window.table_box.open()
                window.update()
                window.table_box.choose()
                window.update()
                window.name_entry.event_generate('<ButtonPress-1>', x=12, y=8)
                window.name_entry.event_generate('<ButtonRelease-1>', x=12, y=8)
                window.update()
                window.name_entry.event_generate('<KeyPress-1>')
                window.update()
                typed.append((window.focus_get() is window.name_entry, window.name_var.get()))
                # Dismissing an open popup by clicking the name field must work too.
                window.table_box.open()
                window.update()
                window.name_entry.event_generate('<ButtonPress-1>', x=12, y=8)
                window.name_entry.event_generate('<ButtonRelease-1>', x=12, y=8)
                window.update()
                window.name_entry.event_generate('<KeyPress-2>')
                window.update()
                typed.append((window.focus_get() is window.name_entry, window.name_var.get()))
                window.cancel()
            app.after(100, choose_and_type)
            RecordDialog(app, None, first.texture)
            self.assertEqual(typed[0], (True, '1'))
            self.assertTrue(typed[1][0])
            self.assertEqual(sorted(typed[1][1]), ['1', '2'])
            self.assertEqual(callbacks, [])
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main(verbosity=2)
