# Сопоставление меню PS2 и PS3

Прочитаны все 1910 таблиц `spritemenu_parts` PS3 01.01 и все 23 014 записей. В рабочем наборе `EU_01.01_TR` проверены все 102 таблицы, включая загрузку, сохранение, настройки, паузу, Time Attack и Replay Mode.

Оригиналы PS2 EU сверены с SHA-256 манифеста распаковки. Дополнительные аналоги US взяты только из файлов с совпавшими контрольными суммами. Оригинальные BIN PS3 побайтово совпадают с таблицами `test_ps3/patch_01.01/Shadow.full.elf`.

Сопоставлены идентификаторы элементов, текстуры, связи с подтаблицами, координаты, размеры, масштаб, цвет и параметры выбора. Различия float32 до 0,0001 не учитываются. Столбец «Границы» считает записи, у которых рассчитанная граница вырезки на экране отличается более чем на 0,25 единицы координат таблицы.

Прямые, региональные и структурные соответствия: 1864. Частичные соответствия: 7. Без прямого соответствия: 31 непустая таблица и 8 пустых. Сопоставлено 21499 пар записей оригиналов. Различия границ найдены в 5481 парах.

## Полный рабочий набор

У всех 102 таблиц есть одноимённая таблица PS2 EU. Здесь сравнение исходных таблиц. В последнем столбце — сравнение рабочих PS3 с PS2 RU, а при отсутствии RU-копии с оригиналом EU. Числа обозначают количество записей.

| Одинаковое имя PS2 и PS3 | Записи PS2 → PS3 | Сопоставлено | Границы оригиналов | Границы рабочих |
|---|---:|---:|---:|---:|
| `COMMON_CHOOSE_LANGUAGE_LAYOUT_BG` | 1 → 1 | 1 | 0 | 0 EU |
| `COMMON_CHOOSE_LANGUAGE_LAYOUT_CH` | 11 → 11 | 11 | 0 | 0 EU |
| `COMMON_CHOOSE_LANGUAGE_LAYOUT_EU` | 11 → 11 | 11 | 0 | 0 EU |
| `COMMON_CHOOSE_LANGUAGE_LAYOUT_JP` | 7 → 7 | 7 | 0 | 0 EU |
| `COMMON_CHOOSE_LANGUAGE_LAYOUT_US` | 7 → 7 | 7 | 0 | 0 EU |
| `COMMON_CHOOSE_NTSC_PAL_LAYOUT_ENGLISH` | 50 → 50 | 50 | 0 | 48 |
| `COMMON_CHOOSE_NTSC_PAL_LAYOUT_ENGLISH_2` | 24 → 24 | 24 | 0 | 22 |
| `COMMON_CHOOSE_NTSC_PAL_LAYOUT_ENGLISH_3` | 8 → 8 | 8 | 0 | 6 |
| `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOT_ENOUGH_NP0` | 10 → 10 | 10 | 0 | 0 |
| `UK_BOOT_PROGRESSIVE_ALERT_PROGRESSIVE_ALERT` | 49 → 49 | 49 | 0 | 38 |
| `UK_BOOT_PROGRESSIVE_ALERT_PROGRESSIVE_TEST` | 48 → 48 | 48 | 0 | 46 |
| `UK_CONTROLLER_ALERT_CONT_ALERT` | 31 → 12 | 12 | 3 | 3 |
| `UK_END_TELOP_END_TELOP` | 1 → 1 | 1 | 0 | 0 EU |
| `UK_GAME_OVER_LAYOUT_GAME_END_ALERT` | 15 → 13 | 13 | 4 | 4 |
| `UK_GAME_OVER_LAYOUT_GAME_OVER` | 4 → 4 | 4 | 4 | 4 |
| `UK_LOADING_LOADING` | 2 → 2 | 2 | 0 | 2 |
| `UK_LOAD_SEQUENCE_LAYOUT_BUTTON_MANUAL` | 6 → 2 | 2 | 2 | 2 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_ALERT` | 21 → 20 | 20 | 3 | 16 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_ALERT_NP0` | 12 → 12 | 12 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_ALERT_NP1` | 10 → 10 | 10 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_ALERT_NP2` | 10 → 10 | 10 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_ALERT_SP0` | 28 → 28 | 28 | 0 | 28 |
| `UK_LOAD_SEQUENCE_LAYOUT_DATALOAD_FAIL` | 19 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_LOADFILE_SELECT` | 71 → 71 | 71 | 0 | 57 |
| `UK_LOAD_SEQUENCE_LAYOUT_LOADFILE_SELECT_NP0` | 12 → 12 | 12 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_LOADFILE_SELECT_NP1` | 10 → 10 | 10 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_LOADFILE_SELECT_NP2` | 10 → 10 | 10 | 0 | 0 |
| `UK_LOAD_SEQUENCE_LAYOUT_LOADFILE_SELECT_SP0` | 28 → 28 | 28 | 0 | 28 |
| `UK_LOAD_SEQUENCE_LAYOUT_MAMOCA_EJECT_ALERT` | 27 → 17 | 17 | 10 | 17 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_ACCESS_FAIL` | 19 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_FORMATED` | 10 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_FORMATING` | 29 → 17 | 17 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_FORMAT_ALERT` | 20 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_FORMAT_FAIL` | 16 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING` | 12 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING2` | 15 → 9 | 9 | 0 | 9 |
| `UK_LOAD_SEQUENCE_LAYOUT_SAVEDATA_NOTHING` | 14 → 10 | 10 | 1 | 10 |
| `UK_OPTIONS_LAYOUT_BUTTON_CONFIG` | 57 → 47 | 46 | 17 | 27 |
| `UK_OPTIONS_LAYOUT_BUTTON_CONFIG_SP0` | 14 → 14 | 14 | 0 | 0 EU |
| `UK_OPTIONS_LAYOUT_BUTTON_MANUAL` | 6 → 2 | 2 | 2 | 2 |
| `UK_OPTIONS_LAYOUT_BUTTON_SELECT_WINDOW` | 22 → 22 | 22 | 0 | 1 |
| `UK_OPTIONS_LAYOUT_OPTION_TOP` | 89 → 71 | 57 | 53 | 57 |
| `UK_OPTIONS_LAYOUT_PROGRESSIVE_ALERT` | 40 → 40 | 40 | 0 | 38 |
| `UK_OPTIONS_LAYOUT_PROGRESSIVE_TEST` | 37 → 37 | 37 | 0 | 35 |
| `UK_PAUSE_SEQUENCE_LAYOUT_GAMEEND_ALERT` | 14 → 13 | 13 | 4 | 4 |
| `UK_PAUSE_SEQUENCE_LAYOUT_ITEM_CHECKBOX` | 26 → 26 | 26 | 26 | 26 |
| `UK_PAUSE_SEQUENCE_LAYOUT_ITEM_CHECKBOX_SP0` | 2 → 2 | 2 | 0 | 2 |
| `UK_PAUSE_SEQUENCE_LAYOUT_ITEM_CHECKBOX_SP1` | 16 → 16 | 16 | 16 | 16 |
| `UK_PAUSE_SEQUENCE_LAYOUT_MENU_LIST_ADD_ITEM` | 28 → 17 | 13 | 9 | 10 |
| `UK_PAUSE_SEQUENCE_LAYOUT_MENU_LIST_NORMAL` | 27 → 16 | 16 | 12 | 13 |
| `UK_REPLAY_MODE_END_REPLAY_END` | 16 → 13 | 13 | 4 | 13 |
| `UK_REPLAY_MODE_IN_REPLAY_IN` | 16 → 13 | 13 | 4 | 13 |
| `UK_REPLAY_MODE_OVER_ALERT_REPLAY_OVER` | 5 → 3 | 3 | 3 | 3 |
| `UK_REPLAY_MODE_PAUSE_ITEM_CHECKBOX` | 26 → 26 | 26 | 26 | 26 |
| `UK_REPLAY_MODE_PAUSE_ITEM_CHECKBOX_SP0` | 2 → 2 | 2 | 0 | 2 |
| `UK_REPLAY_MODE_PAUSE_ITEM_CHECKBOX_SP1` | 16 → 16 | 16 | 16 | 16 |
| `UK_REPLAY_MODE_PAUSE_REPLAY_PAUSE` | 16 → 14 | 14 | 5 | 14 |
| `UK_REPLAY_MODE_PAUSE_REPLAY_PAUSE_ADD_ITEM` | 17 → 15 | 15 | 6 | 15 |
| `UK_REPLAY_MODE_RETRY_REPLAY_RETRY` | 14 → 13 | 13 | 4 | 13 |
| `UK_SAVE_SEQUENCE_LAYOUT_BACKHOME_NO_MEMOCA` | 12 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_BUTTON_MANUAL` | 6 → 2 | 2 | 2 | 2 |
| `UK_SAVE_SEQUENCE_LAYOUT_CONTINUE_GAME` | 16 → 13 | 13 | 3 | 12 |
| `UK_SAVE_SEQUENCE_LAYOUT_FILE_SAVE_FAIL` | 17 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_FILE_SAVE_FINISH` | 11 → 10 | 10 | 1 | 10 |
| `UK_SAVE_SEQUENCE_LAYOUT_FILE_SAVING_ALERT` | 27 → 18 | 17 | 1 | 10 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_ACCESS_FAIL` | 19 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_FORMATED` | 10 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_FORMATING` | 29 → 17 | 17 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_FORMAT_ALERT` | 20 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_FORMAT_FAIL` | 16 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_NOTHING` | 13 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_NOTHING2` | 15 → 9 | 9 | 0 | 9 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_VOL_NOTHING` | 20 → 9 | 9 | 0 | 6 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_VOL_NOTHING_NP0` | 10 → 10 | 10 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_OVERWRITE_ALERT` | 22 → 20 | 20 | 3 | 18 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_OVERWRITE_ALERT_NP0` | 12 → 12 | 12 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_OVERWRITE_ALERT_NP1` | 10 → 10 | 10 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_OVERWRITE_ALERT_NP2` | 10 → 10 | 10 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_OVERWRITE_ALERT_SP0` | 28 → 28 | 28 | 0 | 28 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT` | 71 → 71 | 71 | 0 | 57 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT_NP0` | 12 → 12 | 12 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT_NP1` | 10 → 10 | 10 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT_NP2` | 10 → 10 | 10 | 0 | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT_SP0` | 28 → 28 | 28 | 0 | 28 |
| `UK_SAVE_SEQUENCE_LAYOUT_SAVE_START_ALERT` | 13 → 13 | 13 | 2 | 12 |
| `UK_TIME_ATTACK_END_TIME_ATTACK_END` | 16 → 13 | 13 | 4 | 13 |
| `UK_TIME_ATTACK_IN_TIME_ATTACK_CHECK` | 1 → 1 | 1 | 0 | 0 |
| `UK_TIME_ATTACK_IN_TIME_ATTACK_IN` | 24 → 19 | 19 | 6 | 15 |
| `UK_TIME_ATTACK_IN_TIME_ATTACK_IN_NP0` | 26 → 26 | 26 | 0 | 0 |
| `UK_TIME_ATTACK_IN_TIME_ATTACK_IN_SP0` | 16 → 16 | 16 | 0 | 0 |
| `UK_TIME_ATTACK_OVER_ALERT_TIMEATTACK_OVER` | 5 → 3 | 3 | 3 | 3 |
| `UK_TIME_ATTACK_PAUSE_TIME_ATTACK_PAUSE` | 16 → 14 | 14 | 5 | 14 |
| `UK_TIME_ATTACK_RETRY_TIME_ATTACK_RETRY` | 14 → 13 | 13 | 4 | 13 |
| `UK_TIME_ATTACK_TIME_TIME_ATTACK_TIME` | 6 → 4 | 4 | 2 | 2 |
| `UK_TIME_ATTACK_TIME_TIME_ATTACK_TIME_NP0` | 26 → 26 | 26 | 0 | 0 |
| `UK_TITLE_LAYOUT_BONUS_MV_50HZ_IN` | 15 → 15 | 15 | 0 | 14 |
| `UK_TITLE_LAYOUT_BONUS_MV_50HZ_OUT` | 16 → 16 | 16 | 0 | 15 |
| `UK_TITLE_LAYOUT_TITLE_BONUS_ALERT` | 10 → 10 | 10 | 0 | 7 |
| `UK_TITLE_LAYOUT_TITLE_GALLERY` | 3 → 3 | 3 | 0 | 3 |
| `UK_TITLE_LAYOUT_TITLE_LAYOUT` | 8 → 7 | 7 | 4 | 4 |
| `UK_TITLE_LAYOUT_TITLE_LAYOUT2` | 10 → 8 | 8 | 5 | 5 |
| `UK_TITLE_LAYOUT_TITLE_LAYOUT3` | 7 → 7 | 7 | 1 | 4 |

## Разные имена UK и COMMON

Совпадение состава подтверждает соответствие данных. Оно не подтверждает, что обе версии таблицы вызываются игрой.

| PS3 | PS2 | Соответствие |
|---|---|---|
| `COMMON_WORK_CHOOSE_NTSC_PAL_LAYOUT_ENGLISH` | `COMMON_CHOOSE_NTSC_PAL_LAYOUT_ENGLISH` | Часть записей исходного экрана |
| `COMMON_WORK_CHOOSE_NTSC_PAL_LAYOUT_FRENCH` | `COMMON_CHOOSE_NTSC_PAL_LAYOUT_FRENCH` | Часть записей исходного экрана |
| `COMMON_WORK_CHOOSE_NTSC_PAL_LAYOUT_GERMANY` | `COMMON_CHOOSE_NTSC_PAL_LAYOUT_GERMANY` | Часть записей исходного экрана |
| `COMMON_WORK_CHOOSE_NTSC_PAL_LAYOUT_ITALIAN` | `COMMON_CHOOSE_NTSC_PAL_LAYOUT_ITALIAN` | Часть записей исходного экрана |
| `COMMON_WORK_CHOOSE_NTSC_PAL_LAYOUT_SPANISH` | `COMMON_CHOOSE_NTSC_PAL_LAYOUT_SPANISH` | Часть записей исходного экрана |
| `UK_BOOT_ALERT_LAYOUT_MEMOCA_LOAD_ALERT_SP0` | `US_BOOT_ALERT_LAYOUT_MEMOCA_LOAD_ALERT_SP0` | Региональный вариант — PS3-таблица пустая |
| `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOTHING_SP0` | `US_BOOT_ALERT_LAYOUT_MEMOCA_NOTHING_SP0` | Региональный вариант — PS3-таблица пустая |
| `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOT_ENOUGH1UND2_NP0` | `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOT_ENOUGH1AND2_NP0` | Все идентификаторы записей совпадают |
| `UK_BOOT_ALERT_LAYOUT_NONAME_NP0` | `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOTHING_NP0` | Все идентификаторы записей совпадают |
| `UK_LOAD_SEQUENCE_LAYOUT_NONAME` | `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING2` | Все идентификаторы записей совпадают |
| `UK_LOAD_SEQUENCE_LAYOUT_NONAME_SP0` | `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING_SP0` | Все идентификаторы записей совпадают |
| `UK_SAVE_SEQUENCE_LAYOUT_NONAME` | `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_NOTHING2` | Все идентификаторы записей совпадают |
| `UK_SAVE_SEQUENCE_LAYOUT_NONAME_SP0` | `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_NOTHING_SP0` | Все идентификаторы записей совпадают |
| `UK_TITLE_LAYOUT_NONAME` | `UK_TITLE_LAYOUT_TITLE_GALLERY` | Общая часть меню, структура различается |

## Без прямого соответствия

Ниже полный список. Поиск выполнен в исходных таблицах PS2 EU и US, включая поиск по идентификаторам элементов и по полям записей при других именах. Для пустых таблиц сравнивать разметку нечего.

| PS3 | Записей |
|---|---:|
| `CH_CONTROLLER_ALERT_NONAME` | 10 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_BG` | 0 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_LOGO` | 5 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_SCE` | 5 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START` | 1 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START_FR` | 1 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START_GE` | 1 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START_IT` | 1 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START_SP` | 1 |
| `E3_EUDEMO_E3_LOGO_TITLE_LAYOUT_START_UK` | 1 |
| `EUDEMO_E3_LOGO_DEMO_LAYOUT_NONAME` | 3 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_BG` | 0 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_LOGO` | 3 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_SCE` | 5 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START` | 1 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START_FR` | 1 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START_GE` | 1 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START_IT` | 1 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START_SP` | 1 |
| `EUDEMO_E3_LOGO_TITLE_LAYOUT_START_UK` | 1 |
| `JPDEMO_E3_LOGO_DEMO_LAYOUT_NONAME` | 3 |
| `JPDEMO_E3_LOGO_TITLE_LAYOUT_BG` | 0 |
| `JPDEMO_E3_LOGO_TITLE_LAYOUT_LOGO` | 5 |
| `JPDEMO_E3_LOGO_TITLE_LAYOUT_SCE` | 5 |
| `JPDEMO_E3_LOGO_TITLE_LAYOUT_START` | 2 |
| `JP_CONTROLLER_ALERT_NONAME` | 19 |
| `JP_TIME_ATTACK_TIME_NONAME` | 0 |
| `KR_CONTROLLER_ALERT_NONAME` | 14 |
| `TGS_CONTROLLER_ALERT_NONAME` | 19 |
| `UK_BOOT_ALERT_LAYOUT_MEMOCA_NOT_ENOUGH1UND2` | 0 |
| `UK_BOOT_ALERT_LAYOUT_NONAME` | 18 |
| `UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING2_SP0` | 0 |
| `UK_SAVE_SEQUENCE_LAYOUT_MEMOCA_NOTHING2_SP0` | 0 |
| `USDEMO_E3_LOGO_DEMO_LAYOUT_NONAME` | 3 |
| `USDEMO_E3_LOGO_TITLE_LAYOUT_BG` | 0 |
| `USDEMO_E3_LOGO_TITLE_LAYOUT_LOGO` | 3 |
| `USDEMO_E3_LOGO_TITLE_LAYOUT_SCE` | 5 |
| `USDEMO_E3_LOGO_TITLE_LAYOUT_START` | 1 |
| `US_BOOT_ALERT_LAYOUT_NONAME` | 18 |

## Файлы

- `comparison_ps2/menu-tables-ps2-ps3.csv` — все 1910 таблиц, выбранные аналоги и итоги сравнения.
- `comparison_ps2/menu-record-differences-ps2-ps3.csv` — значения изменившихся полей. `comparison=originals` обозначает оригиналы, `comparison=working` — рабочие копии. Строки `record_presence` содержат записи, для которых нет пары на другой платформе.

Таблицы, текстуры, TXT и исполняемые файлы при этой сверке не изменялись.
