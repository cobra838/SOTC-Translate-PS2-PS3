"""Checks against real extracted English/PAL menu records.

Run: python tools_ps2/xff_editor/test_editor.py
Add --gui to also exercise the Tkinter editor (opens a temporary window).
All saved XFFs in these checks go to temporary directories.
"""
import csv
from pathlib import Path
import struct
import sys
import tempfile
import unittest

from model import Document, FIELDS, Project, read_definition

ROOT = Path(__file__).resolve().parents[2]
GUI = '--gui' in sys.argv
if GUI:
    sys.argv.remove('--gui')


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = Project(ROOT / 'test/nico_full_EU/files/_definitions')
        cls.bonus = cls.project.for_texture('nto/bonus_font.nto')

    def test_all_csv_records(self):
        actual = {(record.table, record.index, record.texture): record for record in self.project.records}
        count = 0
        with (ROOT / 'doc/ps2-menu-layout.csv').open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                record = actual[row['table'], int(row['record']), row['texture']]
                expected = tuple(float(row[name]) for name in ('src_x', 'src_y', 'src_width', 'src_height'))
                self.assertEqual(record.rect, expected)
                self.assertEqual(record.offset, int(row['record_file_offset'], 0))
                self.assertEqual(record.document.original[record.offset:record.offset + 128].hex(), row['raw_record_hex'])
                count += 1
        self.assertGreater(count, 1000)
        print(f'CSV records checked: {count}')

    def test_identity_every_xff(self):
        for document in self.project.documents:
            self.assertEqual(document.build(), document.original, document.path.name)
        self.assertEqual(len(self.bonus), 26)
        records = [record for record in self.bonus if record.rect == (202, 216, 8, 14)]
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0].table, records[1].table)

    def test_patch_only_selected_record_fields(self):
        record = next(record for record in self.bonus if record.table == 'UK_TITLE_LAYOUT_BONUS_MV_50HZ_IN' and record.index == 13)
        document = record.document
        before = document.snapshot()
        try:
            values = {'u': -1.25, 'v': 112.5, 'width': 192.25, 'height': 16.5}
            record.update(values)
            built = document.build()
            expected = bytearray(document.original)
            for name, value in values.items():
                struct.pack_into('<f', expected, record.offset + FIELDS[name], value)
            self.assertEqual(built, expected)
            self.assertEqual(len(built), len(document.original))
            self.assertEqual(record.rect, tuple(values.values()))
            record.update({'u': 0, 'v': 111, 'width': 185, 'height': 14})
            self.assertEqual(document.build(), document.original)
        finally:
            document.edits = before

    def test_invalid_update_is_atomic(self):
        record = self.bonus[0]
        before = record.document.snapshot()
        with self.assertRaises(ValueError):
            record.update({'u': 18, 'v': float('nan')})
        self.assertEqual(record.document.snapshot(), before)
        with self.assertRaises((ValueError, OverflowError)):
            record.update({'u': 1e100})
        self.assertEqual(record.document.snapshot(), before)

    def test_original_negative_coordinate(self):
        record = next(record for record in self.project.records if record.table == 'UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_ACCESS_FAIL' and record.index == 14)
        self.assertEqual(record.rect, (-1, 90, 42, 14))
        self.assertEqual(record.document.build(), record.document.original)

    def test_copy_and_source_conflict(self):
        record = self.bonus[0]
        document = record.document
        before = document.snapshot()
        try:
            record.update({'u': 3.25})
            with tempfile.TemporaryDirectory(prefix='sotc-xff-editor-') as name:
                self.assertEqual(self.project.save_copies(name), 1)
                target = Path(name) / document.path.relative_to(self.project.root)
                self.assertEqual(target.read_bytes(), document.build())
                self.assertEqual(document.path.read_bytes(), document.original)
                self.assertEqual(read_definition(target)[0], document.build())
                with self.assertRaises(FileExistsError):
                    self.project.save_copies(name)
                local = Document(target, target.read_bytes())
                local.patch(record.offset + FIELDS['v'], 98.5)
                local.save()
                self.assertFalse(local.dirty)
                local.patch(record.offset + FIELDS['u'], 2)
                target.write_bytes(b'changed elsewhere')
                with self.assertRaises(ValueError):
                    local.save()
                self.assertEqual(target.read_bytes(), b'changed elsewhere')
        finally:
            document.edits = before

    @unittest.skipUnless(GUI, 'Use --gui for UI checks')
    def test_gui_move_resize_undo_and_save_copies(self):
        from types import SimpleNamespace
        from ui import Editor
        app = Editor()
        try:
            app.withdraw()
            app.report_error = lambda error: self.fail(str(error))
            app.load_project(ROOT / 'test/nico_full_EU/files/_definitions')
            app.load_image(ROOT / 'test/text_menu_en/bonus_font.png')
            app.update()
            self.assertEqual(len(app.records), 26)
            record = next(record for record in app.records if record.table == 'UK_TITLE_LAYOUT_BONUS_MV_50HZ_IN' and record.index == 13)
            app.select_record(record)
            app.update()
            original = record.rect
            x0, y0, x1, y1 = app.canvas_rect(record)
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            # Event coordinates are relative to the scrolled canvas viewport.
            x -= app.canvas.canvasx(0)
            y -= app.canvas.canvasy(0)
            app.pointer_down(SimpleNamespace(x=x, y=y))
            app.pointer_move(SimpleNamespace(x=x + 5 * app.zoom, y=y + 3 * app.zoom))
            app.pointer_up()
            self.assertEqual(record.rect, (original[0] + 5, original[1] + 3, original[2], original[3]))
            app.undo()
            self.assertEqual(record.rect, original)
            app.redo()
            self.assertEqual(record.value('u'), original[0] + 5)
            app.undo()
            app.update()
            hx, hy = app.handles(record)['se']
            hx -= app.canvas.canvasx(0)
            hy -= app.canvas.canvasy(0)
            app.pointer_down(SimpleNamespace(x=hx, y=hy))
            app.pointer_move(SimpleNamespace(x=hx + 10 * app.zoom, y=hy + 2 * app.zoom))
            app.pointer_up()
            self.assertEqual(record.rect, (original[0], original[1], original[2] + 10, original[3] + 2))
            with tempfile.TemporaryDirectory(prefix='sotc-xff-ui-') as name:
                app.project.save_copies(name)
                target = Path(name) / record.document.path.relative_to(app.project.root)
                self.assertEqual(target.read_bytes(), record.document.build())
                self.assertEqual(record.document.path.read_bytes(), record.document.original)
            app.undo()
            self.assertEqual(record.rect, original)
            self.assertFalse(app.project.dirty_documents)
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main(verbosity=2)
