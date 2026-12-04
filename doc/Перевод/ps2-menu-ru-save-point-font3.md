# Русский save_point_font3_uk

Как получено: английский TXT work_ps2/menu/uk/save_point_font3_uk.txt и 182 ссылок из 8 таблиц XFF. В ui.en-gb.ctxt и ui.ru.ctxt названия мест отсутствуют. Совпадающие английские названия сверены с system.en-gb.ctxt/system.ru.ctxt; отличающиеся названия PS2 переведены отдельно, без переноса названия по одному номеру записи.

Сохранены обозначения SAVEPOINT_NAME и их соответствие вырезкам PS2. Dried Marsh — «Высохшее болото», Western Plain — «Западная равнина», Arch Bridge Plain — «Равнина Арочного моста», Autumn Forest — «Осенний лес», Valley Plain — «Долинная равнина», Southern Plain — «Южная равнина», Cliff Path — «Тропа у обрыва», Round Stone Hill — «Холм Круглого камня», Lair on the Mesa — «Логово на плато». Blasted Lands — «Выжженные земли». Остальные названия и все ссылки перечислены в CSV.

Атлас 256×256, 16 цветов, альфа 128. Lucida Sans Unicode 13,5 px / 100%, bold=true для всех русских надписей. / 16 сохранено в исходной области (212,232,28,14). h заменено на «ч», Defeated — на «Побеждено». Пустое имя SAVEPOINT_NAME25 остается пустым, без придуманного названия.

Текстовые UV и позиции обновлены в work_ps2/xff/EU_RU; названия сдвинуты влево, чтобы не пересекаться со счетчиком. Рамки расширены влево с сохранением размеров углов. Служебные таблицы вариантов SP0 и число записей сохранены. Вычисляемые числа, время и остальные текстуры не изменялись. Размеры файлов XFF сохранены.

TXT/PNG: work_ps2/menu/ru. Сборка: python tools_ps2/sotc_menu.py work_ps2/menu/ru/save_point_font3_uk.txt. Просмотр: python tools_ps2/xff_editor/export_preview.py work_ps2/xff/EU_RU work_ps2/menu/ru UK_SAVE_SEQUENCE_LAYOUT_SAVEFILE_SELECT preview.png. SP0 содержит варианты, которые выбирает игра; их одновременное наложение не является готовым экраном. Игра и GUI не запускались.
