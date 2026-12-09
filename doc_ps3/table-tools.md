# Таблицы меню XFF и BIN

`tools_ps3/sotc_tables.py` работает с PS2 `SpriteMenuPartsDef` (`type_106`) и PS3 `spritemenu_parts`. Имена таблиц и хеши берутся из исходных файлов. Остальные типы таблиц пока не обрабатываются.

**PS2 — для заполнения `texture_table` передайте `--definitions` с папкой `type_001`.** Там находятся имена текстурных таблиц. Без этого каталога `texture_hash` сохраняется, а `texture_table` остается пустым. При `unpack` и последующем `pack` указывай один и тот же каталог.

**PS3 — передайте `--elf` с соответствующим ELF или SELF.** Он нужен для чтения BIN и определения имен связанных таблиц. Для переноса используются `--source-elf` и `--target-elf` согласно стороне с BIN.

Команды:

```text
python tools_ps3/sotc_tables.py unpack SOURCE.xff TABLE.txt --definitions test/nico_full_EU/files/_definitions/type_001
python tools_ps3/sotc_tables.py unpack SOURCE.bin TABLE.txt --elf Shadow.elf
python tools_ps3/sotc_tables.py pack TABLE.txt ORIGINAL.xff RESULT.xff --definitions test/nico_full_EU/files/_definitions/type_001
python tools_ps3/sotc_tables.py pack TABLE.txt ORIGINAL.bin RESULT.bin --elf Shadow.elf
python tools_ps3/sotc_tables.py transfer SOURCE.xff TARGET.bin RESULT.bin --target-elf Shadow.elf
python tools_ps3/sotc_tables.py transfer SOURCE.bin TARGET.xff RESULT.xff --source-elf Shadow.elf
python tools_ps3/sotc_tables.py verify SOURCE.bin --elf Shadow.elf
python tools_ps3/sotc_tables.py info SOURCE.xff --definitions test/nico_full_EU/files/_definitions/type_001
```

Вместо ELF можно передать SELF. `--loader` задает загрузчик для NPDRM. Для BIN нужен исполняемый файл именно его версии. BIN с чужими адресами ссылок отклоняется.

TXT содержит исходное имя таблицы, хеш, платформу, число записей и SHA256 шаблона. Секции записей нумеруются с 1. Доступны flags, menu_id, submenu, экранные X/Y, масштаб X/Y, U/V, ширина, высота, RGBA и вращение. Хеш фрагмента и ссылка на текстуру служат идентификаторами.

`pack` использует тот же исходный шаблон, с которого выгружен TXT. Он меняет известные поля и сохраняет остальные байты. Ссылки на ресурсы в этом варианте скрипта доступны для просмотра.

`transfer` принимает целевой оригинал и переносит в него поля исходника. Направление определяется форматами файлов. По умолчанию переносятся все перечисленные поля. `--fields u,v,width,height` ограничивает перенос. Ссылки и неизвестные байты берутся из целевого шаблона. Записи сопоставляются по хешу фрагмента и порядковому номеру его повторения. Несовпадающие записи требуют явного `--allow-unmatched`. Целевые записи без пары сохраняются.


`--texture bonus_font` ограничивает перенос записями выбранной текстуры. Можно передать имя текстурной таблицы (`tex_bonus_font`), путь NTO (`nto/bonus_font.nto`) или базовое имя текстуры. Для определения пути нужен ELF/SELF. Записи остальных текстур сохраняются из целевого файла.

Масштабирование задается явно:

```text
--source-width 256 --source-height 256 --canvas-width 512 --canvas-height 512 --auto-scale u,v,width,height
```

По X масштабируются выбранные `u,width,position_x,scale_x`, по Y — `v,height,position_y,scale_y`. `--records 1,3` ограничивает масштабирование указанными записями целевого файла. Остальные выбранные для переноса поля переносятся без масштабирования. Разрешение изображения не определяет автоматически, какие поля таблицы менять.

`--overwrite` разрешает заменять результат. Исходник, шаблон и ELF/SELF перезаписывать запрещено.

Проверка выполнена на трех оригиналах `UK_TITLE_LAYOUT_TITLE_LAYOUT3` из `test_ps3/table_sources`. TXT и обратно собранные файлы находятся в `test_ps3/table_tests`. Для всех трех форматов получено побайтовое совпадение. Проверены переносы PS2 → PS3 01.00/01.01, оба обратных переноса и перенос между версиями PS3. Изменения ограничены выбранными полями, адреса ссылок и остальные байты целевого файла сохранены.

Проверочный пример TXT и таблицы: `build_test/ps3_bonus_font`. Из `work_ps2/menu/eu_ru/bonus_font.txt` командой `sotc_menu.py --export-txt` получен TXT 512×512 с масштабом 2 для геометрии, шрифтов и эффектов. BIN обновления 01.01 получен командой `sotc_tables.py transfer` из русского PS2 XFF с фильтром `--texture bonus_font`. В исходных NTO обеих платформ размер 256×256, поэтому поля таблицы перенесены в системе 256×256. Физический размер CTXR — 512×512. Три соответствующие вырезки проверены по отрендеренному атласу. Остальные четыре записи таблицы сохранены побайтово.

## Редактор

В `tools_ps2/xff_editor/main.py` нажми «Папка таблиц…» и выбери каталог версии PS3 или его `spritemenu_parts`. Редактор определит BIN и запросит ELF/SELF этой же версии.

```text
python tools_ps2/xff_editor/main.py --bin-folder work_ps3/bin/EU_01.00 --elf test_ps3/elf/Shadow.elf
python tools_ps2/xff_editor/main.py --bin TABLE.bin --elf Shadow.self --loader EBOOT.BIN --texture ATLAS.ctxr
```

В «Файл → Папка ресурсов…» выбери корень распаковки `nico`. Подпапки `bp_precache`, числовые каталоги и остальные ресурсы индексируются вместе. Та же папка используется атласом, предпросмотром меню и сравнением. При переключении текстуры соответствующее изображение находится автоматически. Одинаковые копии в разных сегментах не требуют выбора.

Кнопка «Текстура…» открывает отдельные PNG, DDS и CTXR. Для открытия изображения NTO не требуется. Для CTXR и DDS Float нужен NumPy из `requirements.txt`.

«Сохранить» записывает правки в BIN. Ссылки и прочие байты сохраняются. Для возврата BIN в SELF используется `sotc_self.py pack`. Создание, дублирование и удаление записей BIN отключены.

Для записей меню размер системы координат читается из NTO, найденного по имени во всей папке ресурсов. NTO может лежать в другом сегменте, отдельно от CTXR в `bp_precache`. Папка ресурсов выбирается явно, ее имя может быть любым. Ручного запроса отдельного NTO нет. Отдельные заставки без связи с таблицами меню открываются как изображения.
