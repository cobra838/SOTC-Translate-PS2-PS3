# Инструменты SOTC PS2

Команды выполняются из корня репозитория.

## sotc_nico.py

Распаковка и сборка `NICO.DAT` и соседних частей архива.

```cmd
python tools_ps2\sotc_nico.py unpack "NICO.DAT" "work_build\nico"
python tools_ps2\sotc_nico.py pack "work_build\nico" "work_build\nico_new"
```

- Вместо `NICO.DAT` можно указать папку игры. Остальные части ищутся рядом.
- `list SOURCE` — список ресурсов.
- `verify FOLDER SOURCE` — сравнить пересборку с исходной игрой.

## sotc_nto.py

Преобразование NTO ↔ PNG.

```cmd
python tools_ps2\sotc_nto.py unpack "work_build\nico\files\nto\pause_font3_uk.nto" "work_build\textures\pause_font3_uk.png"
python tools_ps2\sotc_nto.py pack "work_build\textures\pause_font3_uk.png" "work_build\nto\pause_font3_uk.nto"
```

- `unpack-dir` — распаковать файлы из папки.
- `pack-dir` — собрать файлы из папки.
- `unpack-all` — распаковать с подпапками и сохранением путей.
- `pack-all` — собрать с подпапками и сохранением путей.
- `--alpha raw|png` при извлечении — исходная альфа или пересчёт 128 → 255.
- `--overwrite` — перезапись.
- `preview NTO PNG` — изображение для просмотра.
- `--background "#232323"` — фон для `preview`.

## sotc_menu.py

Создание PNG меню и субтитров из TXT.

```cmd
python tools_ps2\sotc_menu.py "work_ps2\menu\eu_ru\pause_font3_uk.txt" "work_ps2\menu\png\eu_ru" --alpha 255 --overwrite
```

- `--alpha N` — альфа 0–255.
- `--overwrite` — перезапись.
- `--force` — разрешить обрезание текста.
- `--export-txt FILE` — сохранить пересчитанный TXT вместо рендера.
- `--canvas-width W` — целевая ширина для экспорта TXT.
- `--canvas-height H` — целевая высота для экспорта TXT.
- `--auto-scale "PARAMETERS"` — параметры для пересчёта через запятую, вместе с целевой шириной и высотой.

## xff_editor/main.py

Редактор таблиц XFF, предпросмотр меню и создание текстурных TXT.

```cmd
python tools_ps2\xff_editor\main.py --xff-folder "work_ps2\xff\EU_RU" --texture "work_ps2\menu\png\eu_ru\pause_font3_uk.png"
```

- `--xff-folder FOLDER` — папка `files`, `_definitions` или `type_106`.
- `--texture FILE` — изображение атласа.
- `--language ru|en` — язык интерфейса.

## xff_editor/export_preview.py

Сохранение собранного меню в PNG.

```cmd
python tools_ps2\xff_editor\export_preview.py "work_ps2\xff\EU_RU" "work_ps2\menu\png\eu_ru" "UK_GAME_OVER_LAYOUT_GAME_OVER" "work_build\preview.png"
```

- `--all` — вместо имени таблицы и PNG укажите папку для всех предпросмотров.
- `--size W H` — размер изображения, по умолчанию 512×448.
- `--background dark|light|checker|transparent` — фон.
- `--records N ...` — вывести только указанные записи.
- `--raw-alpha` — отключить пересчёт альфы PS2.

# Пояснения

- Распакованные текстуры меню и субтитров: `work_build\nico\files\nto`.
- Распакованные таблицы: `work_build\nico\files\_definitions`.
- Одинаковые копии ресурсов объединяются. Отличающиеся версии находятся в `files\_variants`.
- Русские TXT меню: `work_ps2\menu\eu_ru` и `work_ps2\menu\us_ru`.
- Русские TXT субтитров: `work_ps2\sub\ru`.
- Сборка игры из TXT, PNG и XFF: [build_ps2.py](../README.md#build-ps2).
