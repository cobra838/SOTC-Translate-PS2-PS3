# sotc_nico.py

```cmd
python tools_ps2\sotc_nico.py list "path\to\game folder"
python tools_ps2\sotc_nico.py unpack "path\to\game folder" "test\nico_resources"
python tools_ps2\sotc_nico.py pack "test\nico_resources" "test\nico_rebuilt"
python tools_ps2\sotc_nico.py verify "test\nico_resources" "path\to\original game folder"
```

## Распаковать всю игру

```cmd
python tools_ps2\sotc_nico.py unpack "путь\к\папке игры" "test\nico_resources"
```

Входная папка содержит `NICO.DAT`, `xab`, `xac`, `xad`, `xae`. Имена ищутся без учета регистра, `XAB.` также распознается. Можно указать и сам `NICO.DAT`: остальные части ищутся рядом.

Результат:

- `files/nto`, `files/nmo`, `files/anim`, `files/sound` и другие пути — файлы с именами из внутренних контейнеров.
- `files/_definitions` — описания ресурсов в формате XFF, сгруппированные по типу и внутреннему имени.
- `files/_variants/<номер записи>/...` — отличающиеся версии ресурсов с одинаковыми исходными путями. Идентичные копии объединяются, изменение общего файла применяется ко всем его ссылкам.
- `files/_unnamed` — записи без имени во внутренних таблицах, включая отдельные аудиоданные и direct-файлы. Их номера сохранены.
- `manifest.json` и `layout` — таблицы, порядок записей, служебные поля и промежутки для точной обратной сборки.

Текстуры NTO остаются в своем игровом формате, sotc_nico не конвертирует NTO в PNG.

## Посмотреть содержимое

```cmd
python tools_ps2\sotc_nico.py list "путь\к\папке игры"
```

## Собрать обратно

```cmd
python tools_ps2\sotc_nico.py pack "test\nico_resources" "test\nico_rebuilt"
```

Сборка читает извлеченные ресурсы, восстанавливает вложенные контейнеры, пересчитывает размеры и выравнивание их данных. Для размещения записей основного архива работает так: файлы помещаются между прежними смещениями, места сохраняются, иначе все записи размещаются заново с выравниванием по 2048 байт. Обновляются все ссылки в таблице. Результат разделяется на исходные части, последняя часть может изменить размер.

## Проверить точное совпадение

```cmd
python tools_ps2\sotc_nico.py verify "test\nico_resources" "путь\к\папке исходной игры"
```

Команда выполняет тот же путь сборки и сравнивает каждый байт с исходными частями без записи копии архива. Отчет и SHA256 каждой части сохраняются в `verification.txt`. Без изменений результат должен совпадать полностью.

# sotc_nto.py

python tools_ps2\sotc_nto.py unpack "test\nico_full\files\nto\wanda_cap_uk_op2_01.nto" "test\nto_png\wanda_cap_uk_op2_01.png"
python tools_ps2\sotc_nto.py pack "test\nto_png\wanda_cap_uk_op2_01.png" "test\nto_new\wanda_cap_uk_op2_01.nto"
python tools_ps2\sotc_nto.py unpack-dir "test\nico_full\files\nto" "test\nto_png"
python tools_ps2\sotc_nto.py pack-dir "test\nto_png" "test\nto_new"
