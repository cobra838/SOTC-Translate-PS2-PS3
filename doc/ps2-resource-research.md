# SOTC PS2 PAL: ресурсы текста и разбор XFF

Версия: европейская PS2, SCES_533.26. Смещения функций ниже отсчитываются от начала секции `.text`, а не файла. Перечень текстур находится в `doc/text.md`.

## 1. Получение ресурсов

**Как повторить:** из корня репозитория выполнить:

```powershell
python tools_ps2/sotc_nico.py unpack "папка исходной игры" "test/nico_full"
```

Пять частей `NICO.DAT`, `xab`, `xac`, `xad`, `xae` образуют общий поток. Таблица находится в начале `NICO.DAT`; смещения записаны в секторах по 2048 байт.

- `test/nico_full/files/nto` — текстуры NTO в оболочке XFF.
- `test/nico_full/files/_definitions` — отдельные описания ресурсов.
- Например, `tex_game_over_layout_fr.xff` содержит ссылку `nto/game_over_layout_fr.nto`. Картинка находится в NTO.

## 2. Символы и перемещения XFF

**Как повторить:** читать `gamecore.xff`, `manager.xff` и XFF из `_definitions` как little-endian. Поля заголовка:

| Смещение | Значение |
| --- | --- |
| `0x24` | Число символов |
| `0x38` | Число описателей перемещений |
| `0x40` | Число секций |
| `0x54` | Файловое смещение таблицы символов |
| `0x58` | Файловое смещение строк символов |
| `0x5C` | Файловое смещение таблицы секций |
| `0x64` | Файловое смещение описателей перемещений |

Символ: `<IIIBBH>`, 16 байт: индекс имени, значение, размер, info, other, индекс секции. Имя читать из таблицы строк. Индекс секции `0` означает внешнюю ссылку; определение искать в других модулях по имени.

Секция: 8 слов uint32, 32 байта. Слово `[2]` — размер, `[7]` — файловое смещение. Положение определенного символа в файле: `section[7] + symbol.value`.

Описатель перемещений: 7 слов uint32, 28 байт. Слова `[1]` — число записей, `[2]` — целевая секция, `[5]` — файловое смещение записей. Запись `<II>`: смещение внутри секции и info. `info >> 8` — индекс символа; `info & 255` — тип перемещения.

Типы MIPS: `4` — адрес перехода, `5/6` — старшая/младшая части адреса. Многие `jal` имеют нулевое поле цели (`0x0C000000`): вызываемую функцию определять через перемещение. Инструкции разбирать как PS2 Emotion Engine / little-endian MIPS.

## 3. Субтитры

**Как повторить:** в `gamecore.xff` найти `DisplayCaptionTable` (`.text+0x11DC0`) и разрешить перемещения. Она передает адрес рабочей функции `.text+0x119B8`. Разобрать ее и XFF типов `108`, `109`, `001`.

Подтверждено в рабочей функции:

- `+0x11BB0..+0x11BC8`: чтение `sheetFsLanguageCode` и выбор языка.
- `+0x11C10`: получение идентификатора загруженной текстуры из `TexListDef`.
- `+0x11D28`: переход к следующей записи реплики с шагом 24 байта.

В XFF найти экспорт `SH_…` типа object размером 40 байт. В его массиве из 10 слов: `[1]` — хеш имени, `[3]` — число записей, `[4]` — смещение данных в секции.

Первое слово записи реплики — относительная ссылка: `cell = row_offset - (word & 0x3FFFF)`. В ячейке слова `[1]` и `[2]` задают хеш цели и тип. Тип выделяется как `word[2] & 0x7FF`.

Цепочка: `SSpriteCaptionTable (108) → TexContextDef (109) → языковой элемент → TexListDef (001) → NTO`.

Языки: `1=UK`, `2=FR`, `3=SP`, `4=GE`, `5=IT`. Элемент языковой таблицы: `data_offset + 4*(language-1)`; относительная ссылка разрешается тем же способом. Первое слово данных `TexListDef` указывает на строку пути относительно начала секции.

Пример: первая запись `DEMO2_CUT18_CAPTION` ссылается на хеш `0xDBA6A3BA` — контекст `TEX_WANDA_CAP_J_OP2_07`. Для языка 1 он разрешается в `nto/wanda_cap_uk_op2_07.nto`. Буква J в имени контекста не определяет выбранный язык.

Результат: проверены 124 таблицы реплик, 31 контекст и 155 текстур пяти языков.

## 4. Меню и конечная надпись

**Как повторить:** в `gamecore.xff` разобрать `StartEndTelop` (`.text+0x51010`, размер 92 байта). Перемещения `+0x51010/+0x51018` ссылаются на `ScriptSpriteMenuObjDef_SPRITE_END_TELOP`; вызов `+0x51038` — `_SCRStartSpriteMenuAnim`. Далее пройти ссылки:

```text
ScriptSpriteMenuObjDef (104)
→ SpriteMenuLayerDef (105)
→ SpriteMenuPartsDef (106)
→ TexListDef (001)
→ NTO
```

Пример: `SPRITE_END_TELOP → SPRMENU_LAYER_UK_END_TELOP → UK_END_TELOP_END_TELOP → tex_end_uk → nto/end_uk.nto`. Аналогично подтверждены `end_fr.nto`, `end_ge.nto`, `end_it.nto`, `end_sp.nto`.

Для обхода построить индекс `(тип, SH-хеш) → XFF`. В секциях данных искать ячейки `(нулевой указатель, хеш цели, тип/флаги)`, выделять тип через `& 0x7FF` и проверять цель в индексе.

В `manager.xff` функция `SpriteMenuSetSpriteObjectParam` (`.text+0x95718`) вызывает `spriteInitObject`, `spriteSetPosition`, `spriteSetTextureCoordinateUV`, `spriteSetColor`, `spriteSetScale`, `spriteSetRotation`.

В таблицах `SpriteMenuPartsDef` найдены ссылки на 94 текстуры.

## 5. Шрифт титров

**Как повторить:** в `gamecore.xff` проверить перемещения `.text+0x25A18/+0x25A24`: ссылка на `SH_TexListDeftex_staffroll_font_256`. Далее код вызывает `texGetSize` (`+0x25AD0`), `texTransRequest` (`+0x25B08`), читает символы строк через `lbu` и вычисляет координаты вывода. Рядом определены `StaffRollStart` (`+0x263D8`) и `StaffRollCancel` (`+0x26440`).

Ресурс: `nto/staffroll_font_256.nto`. Все пять языковых элементов `TEX_STAFFROLL_FONT` ссылаются на один `TexListDef` с хешем `0xA1C837E2`.

## 6. Языковые варианты текстур меню

**Как повторить:** в `manager.xff` разобрать `initScriptSpriteMenuObj` (`.text+0x86C78`, 352 байта). Перемещения `+0x86C78/+0x86C80` и `+0x86CE4` указывают на `sheetFsLanguageCode`. Инструкции `+0x86C90/+0x86C98` вычисляют адрес элемента как `a1 + 4*language`. В `ScriptSpriteMenuObjDef (104)` проверить этот элемент по адресу `data_offset + 4*language` и разрешить относительную ссылку способом из раздела 3.

Значения языка: `1=UK`, `2=FR`, `3=SP`, `4=GE`, `5=IT`. Дальнейшая цепочка: слой `(105)` → части `(106)` → описание текстуры `(001)` → путь NTO.

У `SPRITE_END_TELOP` выбраны разные слои:

| Язык | Слой | Текстура |
| --- | --- | --- |
| UK | `SPRMENU_LAYER_UK_END_TELOP` | `end_uk.nto` |
| FR | `SPRMENU_LAYER_FR_END_TELOP` | `end_fr.nto` |
| SP | `SPRMENU_LAYER_SP_END_TELOP` | `end_sp.nto` |
| GE | `SPRMENU_LAYER_GE_END_TELOP` | `end_ge.nto` |
| IT | `SPRMENU_LAYER_IT_END_TELOP` | `end_it.nto` |

Проверено 74 текстуры: 70 локализованных, три общих числовых атласа и один общий атлас выбора языка. Для каждой разрешены ссылки до частей, слоев и корневых объектов меню. Полная таблица: [ps2-menu-texture-links.csv](ps2-menu-texture-links.csv).

| Семейство | Число | Корневые объекты меню |
| --- | --- | --- |
| `bonus_font*` | 5 | `SPRITE_TITLE`, `SPRITE_CHOOSE_NTSC_PAL_LAYOUT` |
| `controller_alert*` | 5 | `SPRITE_CONTROLLER_ALERT` |
| `game_over_layout*` | 5 | `SPRITE_GAME_OVER_LAYOUT` |
| `load_title_font2*` | 5 | `SPRITE_BOOT_ALERT_LAYOUT`, `SPRITE_LOAD`, `SPRITE_TITLE` |
| `ntsc_pal_select*` | 5 | `SPRITE_CHOOSE_NTSC_PAL_LAYOUT` |
| `ntsc_pal_alert*` | 5 | `SPRITE_CHOOSE_NTSC_PAL_LAYOUT` |
| `option_font*` | 5 | `SPRITE_OPTION` |
| `pause_font*` | 5 | Пауза, настройки, загрузка, сохранение, пауза Time Attack и Replay |
| `progressive_alert*` | 5 | `SPRITE_BOOT_PROGRESSIVE_ALERT`, `SPRITE_OPTION` |
| `save_font2*` | 5 | `SPRITE_BOOT_ALERT_LAYOUT`, `SPRITE_SAVE`; загрузка также использует варианты FR, IT, UK |
| `save_point_font*` | 5 | `SPRITE_LOAD`, `SPRITE_SAVE` |
| `scee_logo*` | 5 | `SPRITE_SCE_LOGO_LAYOUT` |
| `time_attack_font*` | 5 | Объекты Time Attack и Replay |
| `end_*` | 5 | `SPRITE_END_TELOP` |
| `number_set_uk` | 1 | `SPRITE_BOOT_ALERT_LAYOUT`, `SPRITE_LOAD`, `SPRITE_SAVE` |
| `number_set2_uk` | 1 | `SPRITE_LOAD`, `SPRITE_SAVE` |
| `number_set_10x14_uk` | 1 | `SPRITE_TIME_ATTACK_IN`, `SPRITE_TIME_ATTACK_TIME` |
| `choose_language` | 1 | `SPRITE_CHOOSE_LANGUAGE_LAYOUT` |

У `SPRITE_CHOOSE_LANGUAGE_LAYOUT` все пять языковых элементов ссылаются на `SPRMENU_LAYER_COMMON_CHOOSE_LANGUAGE_LAYOUT` с хешем `0x52637FC0`. Его части `COMMON_CHOOSE_LANGUAGE_LAYOUT_BG/CH/EU/JP/US` используют одну текстуру `nto/choose_language.nto`.

Три числовых атласа с суффиксом `_uk` используются также частями меню других языков; отдельных файлов этих атласов для FR/SP/GE/IT в проверенных ссылках нет.

## 7. Координаты и время показа субтитров

**Как повторить:** разобрать в `gamecore.xff` обработчик таблицы `.text+0x119B8` и функцию отрисовки `.text+0x11588`; в `kernel.xff` проверить `iosSetDCViewPort` (`.text+0x12918`) и установку корневого viewport в `iosGsResizeRootDC` (`.text+0x150B0`). Выгрузить записи XFF типов `108`, `109`, `001` командой:

```powershell
python doc/ps2-subtitle_layout.py test/nico_full/files test/ps2-subtitle-layout.csv --regions test/ps2-subtitle-atlas-regions.csv
```

Запись реплики — `<IBBHffff>`, 24 байта: ссылка на контекст, байт, номер полосы, отступ от нижнего края, начало, конец, появление, исчезновение. Полоса текстуры: `(0, номер*64, 512, 64)`. Экранный прямоугольник: `(0, H-отступ-64, 512, 64)`, где `H` возвращает `getDrawScreenHeight`. Во всех записях отступ равен 80. Отрицательные параметры появления и исчезновения заменяются на 0.25 секунды.

Проверены 216 исходных записей из 124 таблиц; для пяти языков получено 1080 строк и 1015 используемых полос в 155 текстурах. Все записи CSV сверены с исходными байтами XFF, прямоугольники проверены по размерам NTO. Выгрузки и описание полей: [ps2-subtitle-layout.csv](ps2-subtitle-layout.csv), [ps2-subtitle-atlas-regions.csv](ps2-subtitle-atlas-regions.csv), [ps2-subtitle-layout.md](ps2-subtitle-layout.md).

## 8. Координаты фрагментов меню

**Как повторить:** в `manager.xff` разобрать `SpriteMenuSetSpriteObjectParam` (`.text+0x95718`, 576 байт). Вызовы `spriteSetPosition` (`+0x957AC`), `spriteSetTextureCoordinateUV` (`+0x957C4`), `spriteSetScale` (`+0x958B0`) и `spriteSetRotation` (`+0x958BC`) показывают смещения полей исходной записи. В XFF типа `106` найти заголовок `SH_…` способом из раздела 3; записи начинаются с `SH[4]`, их число — `SH[3]`, шаг — 128 байт. Первое слово записи разрешается в `TexListDef (001)` способом из раздела 3.

```powershell
python doc/ps2-menu_layout.py test/nico_full/files test/ps2-menu-layout.csv
```

Список 74 текстур задан в `REQUESTED` скрипта. Он использует функции чтения XFF из `doc/ps2-subtitle_layout.py`. Результат: [ps2-menu-layout.csv](ps2-menu-layout.csv), 7084 записи из 632 исходных XFF. Каждая запись сохранена отдельно, включая повторные ссылки на один прямоугольник. `table` совпадает с именем исходного XFF без расширения; `record` — номер записи с 1. Суффиксы к именам таблиц не добавляются.

Поля записи, little-endian:

| Смещение | Содержимое |
| --- | --- |
| `+0x00` | Относительная ссылка на `TexListDef` |
| `+0x04` | Хеш фрагмента |
| `+0x1C`, `+0x20` | float32: позиция X, Y |
| `+0x24`, `+0x28` | float32: масштаб X, Y |
| `+0x2C`, `+0x30`, `+0x34`, `+0x38` | float32: U, V, ширина, высота фрагмента |
| `+0x3C`, `+0x40`, `+0x44`, `+0x48` | float32: исходные R, G, B, alpha |
| `+0x4C` | float32: вращение |

В CSV `src_x/src_y/src_width/src_height` задают прямоугольник в текстуре. `src_x1_exclusive/src_y1_exclusive` — суммы начала и размера. `position_*`, `scale_*`, `rotation`, `color_*` — исходные параметры части меню; позиция относится к объекту/слою меню, а не к абсолютному углу экрана. Анимация и преобразования родительских объектов могут менять итоговый вывод. `texture_language` обозначает языковой вариант текстуры; у трёх общих числовых атласов и `choose_language` стоит `COMMON`. Это не ограничение языков меню, использующих эту текстуру.

`source_xff`, `source_section`, `record_section_offset`, `record_file_offset` указывают исходную запись. `table_hash`, `fragment_hash`, `texture_hash`, `reference_word` сохраняют идентификаторы и исходное слово ссылки. `raw_record_hex` содержит все 128 байт записи, включая нерасшифрованные поля. У всех 7084 строк проверено совпадение исходных байтов; 13 выгруженных float32 в каждой строке побайтово совпадают с соответствующими полями XFF.

Размеры NTO подтверждены `texGetSize` (`manager.xff`, `.text+0x2FFC0`) и `spriteSetTextureCoordinateSTFromUV` (`.text+0x2A2B8`): в байте `NTO2+0x1E` младший полубайт — степень двойки ширины, старший — высоты. Поэтому `progressive_alert_uk` имеет размер `256×128`, `end_uk` — `64×32`. Таблица использует этот порядок независимо от текущего декодера PNG.

Пять исходных записей выходят за границы текстуры по UV; их координаты сохранены без исправлений и отмечены `src_outside_texture=1`. Пример: `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_ACCESS_FAIL`, запись 14, `load_title_font2_uk`, прямоугольник `(-1, 90, 42, 14)`.

## 9. Исправление геометрии NTO

**Как повторить:** проверить порядок полей в `texGetSize` (`manager.xff`, `.text+0x2FFC0`) и нормализацию U/V в `spriteSetTextureCoordinateSTFromUV` (`.text+0x2A2B8`). В `NTO2+0x1E` младший полубайт задаёт `log2(width)`, старший — `log2(height)`. Этот порядок используется при чтении и сборке в `tools_ps2/sotc_nto.py`, а также при чтении размеров в скриптах выгрузки CSV.

Для 4-битного swizzle исправлены горизонтальный шаг страниц и шаг строк. Для уровней меньше страницы 128×128 используются шаг не меньше 128 и удаление неиспользуемых адресных битов компактного уровня. Один расчёт адресов используется для распаковки и обратной упаковки; проверяется отсутствие повторных и выходящих за размер адресов. Частный случай 16×16 включён в общий расчёт.

Контрольные размеры: `progressive_alert_uk` — `256×128`, `end_uk` — `64×32`. Примеры PNG, предпросмотры и проверенные обратно собранные NTO находятся в `test/nto_geometry_v3`.

Повторная выгрузка в новую папку:

```powershell
python tools_ps2/sotc_nto.py unpack-dir test/nico_full/files/nto test/nto_v3
python tools_ps2/sotc_nto.py pack-dir test/nto_v3 test/nto_v3_rebuilt
```

Формат JSON — `sotc-nto-png`. При сборке проверяются также размеры всех уровней, чтобы сохранённые поля заголовка не могли подменить геометрию PNG.

Проверены все 1580 исходных NTO: 1504 файла 4 bpp, 74 файла 8 bpp и 2 файла 32 bpp; всего 2190 уровней. Каждый уровень сохранён в PNG и прочитан обратно, затем NTO собран с сохранёнными нестандартными полями. Все 1580 результатов побайтово совпали с исходными файлами. У 1529 квадратных текстур пиксели всех уровней совпали с прежним декодером; неквадратных текстур — 51. Изменение пикселя в неквадратном `progressive_alert_uk` меняет соответствующий пиксель после сборки и ровно один байт исходного пиксельного блока.

## 10. Искусственная жирность на малых размерах

**Как повторить:** в локальной копии Photocraft (`test/photocraft-source`), ревизия `9d9cce18e364d344cbc707b096d4bea4623eadbe`, прочитать `crates/text/src/render.rs` и `crates/text/src/embolden.rs`. Если рабочие файлы не извлечены, использовать `git -C test/photocraft-source show HEAD:crates/text/src/render.rs`. В `render.rs` найти `faux_bold_radius`, в `embolden.rs` — расширение контура перед растеризацией.

Формула расширения на сторону: `max(size/72, min(size/40, 0.45))`, размер в пикселях. При 13 px радиус равен 0.325 px. Прежний `sotc_menu.py` использовал минимум 1 px, что чрезмерно утолщало мелкий текст.

В `sotc_menu.py` перенесена формула толщины; весь растеризатор Photocraft не переносился. Pillow/FreeType рисует контур и его расширение при увеличенном размере, затем маска уменьшается фильтром BOX. Увеличение ограничено: `max(1, min(16, ceil(256/size)))`. Курсив и горизонтальное масштабирование применяются к увеличенной маске. Выбор настоящего жирного начертания сохранён; новый расчёт используется при отсутствии подходящего начертания, то есть для synthetic bold.

Проверены 24 случая обычного и настоящего жирного начертания: пиксели совпали с прежним кодом. Для Lucida Sans Unicode на 10, 13 и 14.6 px новое искусственное начертание толще обычного и легче прежнего; сравнение — `test/bold_compare/lucida_small_bold.png`. Все 30 блоков текущего `save_point_font3_uk.txt` прошли проверку размещения без изменения TXT и PNG.
