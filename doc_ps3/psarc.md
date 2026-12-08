# Распаковка PSARC

`tools_ps3/sotc_psarc.py` принимает архив PSARC через [rpsarc](https://github.com/cobra838/rpsarc) или готовую распаковку rpsarc с `__manifest.json` внутри. Из пути ресурса убирается начальный числовой каталог сегмента. Совпадающие копии объединяются после проверки SHA256. Разные данные сохраняются раздельно под исходными путями.

```text
python tools_ps3/sotc_psarc.py unpack nico.psarc test_ps3/nico --rpsarc RPSARC.EXE
python tools_ps3/sotc_psarc.py unpack ПАПКА_ИСХОДНОЙ_РАСПАКОВКИ test_ps3/nico
python tools_ps3/sotc_psarc.py verify test_ps3/nico ПАПКА_ИСХОДНОЙ_РАСПАКОВКИ
python tools_ps3/sotc_psarc.py pack test_ps3/nico nico.new.psarc --rpsarc ПУТЬ_К_RPSARC.EXE
```

В `test_ps3/nico` сохранены 24 042 файла ресурсов. Проверены все 119 783 исходных файла. Разных данных под совпадающими путями не обнаружено.

В `__manifest.json` поле `path` указывает рабочий файл, поле `name` сохраняет полный исходный путь внутри PSARC. Несколько исходных имен могут ссылаться на один рабочий файл. Этот манифест также можно напрямую передать команде `rpsarc c`.

На выборке с CTXR, NTO, обычным и пустым CSV выполнена упаковка и повторная распаковка rpsarc. Исходные имена, числовые каталоги и байты всех файлов восстановлены. Побайтовое совпадение всего PSARC не проверялось.
