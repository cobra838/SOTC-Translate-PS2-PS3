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

Скрипт работает с ELF и SELF. ELF содержит программу, SELF — контейнер с ELF, заголовками секций и данными подписи.

Режим `verify` проверяет побайтовое совпадение исходного и пересобранного SELF. Одинаковые распакованные данные могут давать разные сжатые байты при разных реализациях или настройках zlib.

Извлечение таблиц из ELF и запись изменённых BIN в новый ELF.

```cmd
python tools_ps3\sotc_self.py info "Shadow.elf"
python tools_ps3\sotc_self.py unpack "Shadow.elf" "work_build\ps3\tables" --translation
python tools_ps3\sotc_self.py pack "work_build\ps3\tables" "Shadow.elf" "work_build\ps3\Shadow.new.elf"
```

- `info ELF` — типы таблиц и их количество.
- `unpack ELF FOLDER` — извлечь все таблицы в подпапки по типам.
- `unpack ELF OUTPUT.elf` — сохранить ELF вместо извлечения таблиц.
- `pack INPUT SOURCE.elf OUTPUT.elf` — применить BIN из папки INPUT к исходному ELF. INPUT также может быть готовым изменённым ELF.
- `--translation` при извлечении — `spritemenu_parts`, `spritemenu_layer`, `spritemenu_anim`, `sprite_caption_table`, `tex_context` и связанные определения текстур.
- `--type TYPE` при извлечении — фильтр по типу. Можно повторять.
- `--name PATTERN` при извлечении — фильтр по имени с учётом регистра, например `"UK_*"`. Можно повторять.
- `--keep-elf FILE` при извлечении и сборке — дополнительно сохранить ELF.
- `--zlib FILE` в `pack` и `verify` — путь к библиотеке zlib для сжатия. Уровень сжатия — 6. Без `--zlib` используется zlib из Python. На Windows с Python на zlib-ng скрипт сначала ищет `zlib1.dll` рядом с GCC из PATH. Разные реализации могут создавать разные сжатые байты при одинаковом распакованном содержимом.
- `--sign-revision 0A` задает ревизию `0A` ключа подписи для выходного SELF. Без параметра используется ревизия исходного SELF.

Фильтры `--translation`, `--type` и `--name` применяются совместно. При сборке сохраняйте структуру подпапок и размеры BIN. Таблицы и исходный ELF должны быть одной версии игры.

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
