# SELF, ELF и таблицы

Проверено на `test_ps3/elf/Shadow.self`. Структуры и расшифровка сверены с RPCS3 `Crypto/unself.cpp`. Параметры ключа APP revision 0A взяты из `Crypto/key_vault.cpp`, формат подписи сверен со scetool.

`tools_ps3/sotc_self.py` выполняет обе стороны преобразования. В Windows используется системная AES из BCrypt. Исходный SELF нужен при обратной сборке. Таблицы находятся по типу и имени в его ELF, CSV не читается.

```text
python tools_ps3/sotc_self.py unpack test_ps3/elf/Shadow.self Shadow.elf
python tools_ps3/sotc_self.py unpack test_ps3/elf/Shadow.self work_ps3/bin/EU_01.00 --translation
python tools_ps3/sotc_self.py pack work_ps3/bin/EU_01.00 test_ps3/elf/Shadow.self Shadow.new.self
python tools_ps3/sotc_self.py verify test_ps3/elf/Shadow.self
```

Выход с расширением `.elf` сохраняет ELF, выходная папка при `unpack` получает таблицы. `--type` и `--name` ограничивают выгрузку. `--keep-elf ПУТЬ` сохраняет промежуточный ELF. При `pack` вместо папки таблиц можно передать измененный ELF. Размер и количество записей таблицы сохраняются.

В `work_ps3/bin/EU_01.00` записаны 2650 таблиц: 1910 `spritemenu_parts`, 305 `spritemenu_layer`, 42 `spritemenu_anim`, 126 `sprite_caption_table`, 52 `tex_context` и 215 связанных `texlist_def`.

`verify` повторно сжимает сегменты, вычисляет шифрованные данные и сравнивает весь SELF. На исходном файле получено побайтовое совпадение. SHA256: `3cec085c01f45d156cc56ba7d7c19bb7571fa97b0ec4d54109a2a4c37ead3e44`. Результат сохранен в `test_ps3/self_roundtrip/Shadow.self`.

Использована обычная zlib 1.3.2, уровень 6. Встроенная zlib-ng установленного Python дает другие сжатые байты. `--zlib ПУТЬ` задает библиотеку явно. При наличии GCC в PATH инструмент также ищет рядом `zlib1.dll`.

Проверено изменение экранного X одной записи `UK_TITLE_LAYOUT_TITLE_LAYOUT3`. Пересчитаны HMAC измененного сегмента, SHA1 ELF и подпись ECDSA. `test_ps3/self_roundtrip/Shadow.edited.self` успешно расшифрован RPCS3. Все программные сегменты совпали с измененным ELF. Запуск игры с этим файлом не проверялся.

RPCS3 при выгрузке retail SELF пропускает отдельную секцию `.shstrtab` из 8646 байт. `sotc_self.py` сохраняет ее данные. Поэтому его полный ELF отличается от прежней выгрузки RPCS3 только этой областью.

Источники: [RPCS3](https://github.com/RPCS3/rpcs3/tree/master/rpcs3/Crypto), [scetool](https://github.com/naehrwert/scetool), [таблица кривых](https://github.com/haxxxen/ps3mfw-builder-0.2.1-mod/blob/master/data/ldr_curves).

## Обновление 01.01

`Shadow.self` обновления использует NPDRM revision 19. Его байты сверены с файлом внутри исходного PKG. Klicensee найден в расшифрованном `EBOOT.BIN` обновления проверкой кандидатов из секций данных и подписи SELF. Утилита выполняет этот поиск автоматически. Фиксированных смещений и ключа игры в коде нет.

`EBOOT.BIN` должен лежать рядом с исходным SELF. Другой путь задается через `--loader`. Известный klicensee можно передать через `--klicensee`.

```text
python tools_ps3/sotc_self.py unpack test_ps3/patch_01.01/Shadow.self test_ps3/patch_01.01/Shadow.elf
python tools_ps3/sotc_self.py pack ТАБЛИЦЫ_ОБНОВЛЕНИЯ test_ps3/patch_01.01/Shadow.self Shadow.new.self --sign-revision 0A
```

Побайтовый цикл проверен для `EBOOT.BIN`, `ICO.self` и `Shadow.self` обновления. Проверены выгрузка таблицы меню и изменение ее экранного X. Пересобранный SELF проходит проверку ECDSA и расшифровывается в измененный ELF.

Закрытый ключ подписи NPDRM revision 19 неизвестен. Для измененного SELF используется `--sign-revision 0A`. Без изменений исходные ревизия и подпись сохраняются.
