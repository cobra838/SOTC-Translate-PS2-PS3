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
