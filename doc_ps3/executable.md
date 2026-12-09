# Исполняемый файл PS3

Рабочая копия — `test_ps3/elf/Shadow.self`. ELF получен установленным RPCS3:

```text
rpcs3.exe --headless --decrypt test_ps3/elf/Shadow.self
```

Результат — `test_ps3/elf/Shadow.elf`, PowerPC64, big-endian. Ниже указаны виртуальные адреса ELF.

- `loadCdNtoFile` → `0x2B0F10` → обработчик NTO `0x22B808`. Обработчик читает данные NTO и по его имени строит `nto/_ps3/%s.ctxr`. Для анимации палитры предусмотрены `%s_clutscroll%02d.ctxr`. NTO участвует в работе текстуры PS3.
- В `0x22BBD0` выбирается шаблон пути CTXR. Вызов `0x22BBEC` передает полученный путь в поиск ресурса.
- `texGetSize` в `0x22A270` читает размеры из заголовка NTO. `spriteSetTextureCoordinateSTFromUV` в `0x2279BC` читает тот же заголовок и делит U на ширину, V на высоту. Соответствующие функции есть в `sotc-decomp/src/xff/MANAGER/texGetSize.c` и `spriteSetTextureCoordinateSTFromUV.c`. Адреса относятся к `test_ps3/elf_01.00/Shadow.elf`.
- Таблица `UK_TITLE_LAYOUT_TITLE_LAYOUT3` находится в ELF по адресу `0xF2A464`. Хеш `0x29DD76F0` и количество записей `7` совпадают с PS2. Массив записей начинается в `0xF2A074`, шаг — `0x90` байт. Указатели на семь записей находятся в `0xF2A48C`.
- В PS2 соответствующая таблица лежит в `test/nico_full_EU/files/_definitions/type_106/UK_TITLE_LAYOUT_TITLE_LAYOUT3.xff`. В PS3 она встроена в исполняемый файл.

Выгрузка всех таблиц:

```text
python tools_ps3/sotc_self.py unpack test_ps3/elf/Shadow.elf test_ps3/tables
```

В `test_ps3/tables` выгружены 26 212 таблиц из 222 реестров. Каталоги названы по типам, файлы `.bin` — по именам таблиц. В `.bin` лежат исходные big-endian записи. При сборке адреса определяются заново из реестров исходного ELF. CSV и `source.sha256` не используются. Обратная сборка без изменений совпала побайтово.

У 227 таблиц записи находятся в нулевой области памяти ELF. Для них выгружены нулевые массивы. Редактирование этих массивов при сборке отклоняется.

Работа напрямую с SELF и проверка его обратной сборки описаны в [self.md](self.md).

Связи меню с текстурами: `doc_ps3/ps3-menu-textures.csv`. Каждая строка связывает таблицу с NTO и CTXR. `direct_records` содержит номера прямых записей, `nested_tables` — вложенные таблицы. Проверены все 23 014 записей меню. Ссылки прочитаны из ELF и разрешены через `texlist_def`. Языковые подмены CTXR взяты из матрицы в `Shadow.elf` по адресу `0x7104D4`.

Все физические копии найденных текстур перечислены в `doc_ps3/ps3-menu-texture-locations.csv`. Пути проверены по `nico/__manifest.json` и готовой распаковке. `ctxr_copies=0` означает, что соответствующего пути нет в этом PSARC.
