# Инструменты SOTC PS3

Команды выполняются из корня репозитория.

## sotc_psarc.py

Распаковка и сборка `nico.psarc` через [rpsarc](https://github.com/cobra838/rpsarc).

```cmd
python tools_ps3\sotc_psarc.py unpack "nico.psarc" "work_build\ps3\nico" --rpsarc rpsac.exe
python tools_ps3\sotc_psarc.py pack "work_build\ps3\nico" "nico_new.psarc" --rpsarc rpsac.exe
```

- `list FOLDER` — список ресурсов и их архивных имён.
- `verify FOLDER SOURCE` — сравнить с исходной распаковкой.
- `--rpsarc FILE` — путь к rpsarc, если его нет в PATH.
- `--jobs N` — число потоков при распаковке и проверке, по умолчанию 4.
- `--temp-dir FOLDER` — папка временной распаковки rpsarc.

Одинаковые сегментные копии объединяются. При сборке восстанавливаются исходные архивные имена.

## ico_ctxr.py

Преобразование CTXR ↔ DDS с сохранением альфы, флагов и всех уровней mipmap.

```cmd
python tools_ps3\ico_ctxr.py unpack "image.ctxr" "image.dds"
python tools_ps3\ico_ctxr.py pack "image.dds" "image_new.ctxr"
```

- `unpack-dir` — распаковать файлы из папки.
- `pack-dir` — собрать файлы из папки.
- `unpack-all` — распаковать с подпапками и сохранением путей.
- `--png` при извлечении — PNG основного уровня для просмотра вместо DDS.
- `--overwrite` — перезапись.
- `--texture-lod` при сборке — включить TEXTURE_LOD.
- `--ctxr-format 85|9e|be` при сборке — ARGB, непрозрачный RGB или непрозрачный линейный RGB.

## sotc_menu.py

Создание DDS меню и субтитров из TXT.

```cmd
python tools_ps3\sotc_menu.py "work_ps3\menu\eu_ru\pause_font3_uk.txt" "work_build\ps3\menu_dds" --overwrite
```

- `--png` — PNG вместо DDS.
- `--mipmaps N` — число уровней DDS, включая основной, по умолчанию полная цепочка.
- `--alpha N` — альфа 0–255.
- `--overwrite` — перезапись.
- `--force` — разрешить обрезание текста.
- `--export-txt FILE` — сохранить пересчитанный TXT вместо рендера.
- `--canvas-width W` — целевая ширина для экспорта TXT.
- `--canvas-height H` — целевая высота для экспорта TXT.
- `--auto-scale "PARAMETERS"` — параметры для пересчёта через запятую, вместе с целевой шириной и высотой.

Полученный DDS преобразуйте в CTXR командой `ico_ctxr.py pack`.

## sotc_self.py

Извлекает ELF и таблицы из SELF или ELF. Применяет изменённые BIN либо готовый ELF к исходному файлу. При выходе `.self` пересобирает SELF, при выходе `.elf` сохраняет ELF.

```cmd
python tools_ps3\sotc_self.py info "Shadow.self"
python tools_ps3\sotc_self.py unpack "Shadow.self" "work_build\ps3\Shadow.elf"
python tools_ps3\sotc_self.py unpack "Shadow.self" "work_build\ps3\tables" --translation
python tools_ps3\sotc_self.py pack "work_build\ps3\tables" "Shadow.self" "work_build\ps3\Shadow.new.self"
python tools_ps3\sotc_self.py verify "Shadow.self"
```

Если `Shadow.self` получает ключ из отдельного загрузчика:

```cmd
python tools_ps3\sotc_self.py unpack "Shadow.self" "work_build\ps3\Shadow.elf" --loader "EBOOT.BIN"
```

- `info SOURCE` — типы таблиц и их количество.
- `unpack SOURCE OUTPUT.elf` — извлечь ELF.
- `unpack SOURCE FOLDER` — извлечь таблицы в подпапки по типам.
- `pack INPUT SOURCE OUTPUT` — применить BIN из папки или готовый изменённый ELF. Для выхода `.self` нужен исходный SELF.
- `verify SOURCE.self` — пересобрать SELF и проверить побайтовое совпадение с исходным.
- `--loader EBOOT.BIN` — искать ключ для загружаемого NPDRM SELF внутри указанного загрузчика. По умолчанию ищет `EBOOT.BIN` рядом с SELF. Для расшифровки самого `EBOOT.BIN` этот параметр не подходит.
- `--klicensee KEY` — передать известный ключ NPDRM как 32 шестнадцатеричных символа. Путь к RAP или EDAT сюда не подходит. Доступен для всех команд.
- `--translation` при извлечении — выбрать таблицы меню и связанные определения текстур.
- `--type TYPE`, `--name PATTERN` при извлечении — фильтры по типу и имени. Каждый можно повторять.
- `--keep-elf FILE` при извлечении и сборке — дополнительно сохранить ELF.
- `--zlib FILE` в `pack` и `verify` — указать библиотеку zlib. Уровень сжатия — 6. Без параметра используется zlib из Python или найденная `zlib1.dll` при Python с zlib-ng на Windows.
- `--sign-revision 0A` при сборке SELF — использовать ревизию ключа подписи `0A` вместо ревизии исходного SELF.

Фильтры применяются совместно. При сборке сохраняйте структуру подпапок и размеры BIN. Таблицы и исходный файл должны быть одной версии игры.

Процесс в [self.md](../doc_ps3/self.md).

## sotc_tables.py

Редактирование полей таблиц XFF/BIN через TXT и перенос между PS2 и PS3.

```cmd
python tools_ps3\sotc_tables.py unpack "TABLE.bin" "work_build\ps3\table.txt" --elf "Shadow.elf"
python tools_ps3\sotc_tables.py pack "work_build\ps3\table.txt" "TABLE.bin" "work_build\ps3\TABLE.new.bin" --elf "Shadow.elf"
python tools_ps3\sotc_tables.py transfer "TABLE.xff" "TABLE.bin" "work_build\ps3\TABLE.new.bin" --target-elf "Shadow.elf"
```

- `info FILE` — вывести поля таблицы.
- `verify FILE` — проверить побайтовую пересборку.
- `--elf FILE` — соответствующий ELF для BIN.
- `--source-elf FILE` — ELF исходного BIN при переносе.
- `--target-elf FILE` — ELF целевого BIN при переносе.
- `--definitions FOLDER` — папка `type_001` для имён текстур PS2.
- `--fields "u,v,width,height"` — переносить только перечисленные поля.
- `--texture NAME` — переносить только записи указанной текстуры.
- `--allow-unmatched` — разрешить записи без пары при переносе.
- `--overwrite` — перезапись.

Формат TXT и пересчёт полей: [table-tools.md](../doc_ps3/table-tools.md).

## sotc_ui_aspect.py

Поправка горизонтальных пропорций интерфейса 16:9 для EU 01.01.

```cmd
python tools_ps3\sotc_ui_aspect.py "test_ps3\patch_01.01\Shadow.full.elf" "work_build\ps3\Shadow.wide.elf"
```

- `--factor N` — коэффициент по X, по умолчанию 9/14.

## xff_editor

Тот же редактор из `tools_ps2` работает с таблицами PS3.

```cmd
python tools_ps2\xff_editor\main.py --bin-folder "work_ps3\bin\EU_01.01_TR" --elf "test_ps3\patch_01.01\Shadow.full.elf" --texture "work_ps3\menu\png\eu_ru\pause_font3_uk.png" --nto-folder "work_ps3\ctxr\EU_01.01_TR"
```

- `--bin-folder FOLDER` — папка таблиц или `spritemenu_parts`.
- `--bin FILE` — открыть один BIN вместо папки.
- `--elf FILE` — ELF той же версии, что и таблицы.
- `--texture FILE` — PNG, DDS или CTXR атласа.
- `--nto-folder FOLDER` — искать размеры координат NTO в этой папке и подпапках.
- `--language ru|en` — язык интерфейса.

Для `tools_ps2\xff_editor\export_preview.py` также передайте `--elf`. Пример экспорта: [tools_ps2](../tools_ps2/README.ru.md#xff_editorexport_previewpy).

# Пояснения

- Текстуры меню и субтитров в распаковке: `nto\_ps3` и `bp_precache\nto\_ps3`, в том числе внутри каталогов сегментов.
- Заставки: `bp_splashscreens\_ps3`.
- Русские TXT меню: `work_ps3\menu\eu_ru`.
- Русские TXT субтитров: `work_ps3\sub\ru`.
- Русские TXT заставок: `work_ps3\menu\eu_ru_splashscreen`.
- Изменённые BIN 01.01: `work_ps3\bin\EU_01.01_TR`.
- Сборка текстур и ELF: [build_ps3.py](../README.md#build-ps3).
