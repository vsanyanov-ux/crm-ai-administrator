import json
from pathlib import Path

MEDIA_ROOT = Path(r"c:\Users\vanya\Antigravity Projects\Corporate\AI Admin\media_29036565")
CATALOG_MD = MEDIA_ROOT / "CLIENT_CARDS_CATALOG.md"
CATALOG_JSON = MEDIA_ROOT / "clients_catalog.json"

aug25_entries = [
    {
        "index": 120,
        "filename": "120_kurak_ekaterina_79081919317.webp",
        "client_name": "Курак Екатерина",
        "phone": "+79081919317",
        "comment": "Скриншот контакта | Чат MAX (25.08.2026)",
    },
    {
        "index": 121,
        "filename": "121_gorbacheva_yuliya_79298015507_anketa.webp",
        "client_name": "Горбачёва Юлия (анкета)",
        "phone": "+79298015507",
        "comment": "Д/Р 26.11.1987 (36 лет) | Тёмные круги под глазами, сосудистый рисунок | Аллергия на Супрастин",
    },
    {
        "index": 122,
        "filename": "122_gorbacheva_yuliya_79298015507_pamyatka.webp",
        "client_name": "Горбачёва Юлия (памятка)",
        "phone": "+79298015507",
        "comment": "Hyalrepair 04 Bioreparant (2024) + C-Peel сыворотка | Plinest (июнь 2026)",
    },
    {
        "index": 123,
        "filename": "123_zinoveva_lida_79281753539_soglasie.webp",
        "client_name": "Зиновьева Лида (Релатокс)",
        "phone": "+79281753539",
        "comment": "Согласие Релатокс: 27.01.24 (шея 18, подб. 7+1, лоб 10+2, м/б 12); 26.07.24 (гордецов 3, глаза 14, лоб 12)",
    },
    {
        "index": 124,
        "filename": "124_gamayunova_anastasiya_79289018390_anketa.webp",
        "client_name": "Гамаюнова Анастасия",
        "phone": "+79289018390",
        "comment": "Д/Р 14.07.1999 | Аллергия: пыль, шерсть, пух | Непереносимость цефотаксим (цефазолин) | Желтый пилинг в июне",
    },
    {
        "index": 125,
        "filename": "125_konoshkova_natalya_79168159940_anketa.webp",
        "client_name": "Коношкова Наталья (анкета)",
        "phone": "+79168159940",
        "comment": "Анкета о здоровье",
    },
    {
        "index": 126,
        "filename": "126_konoshkova_natalya_79168159940_pamyatka.webp",
        "client_name": "Коношкова Наталья (памятка)",
        "phone": "+79168159940",
        "comment": "Жирная комб. кожа, закрытые комедоны | Курс Azelac M (2024-2025), Profec, Розоил маски | Уход: Cetaphil, Akme ниацинамид, Bioderma Sebium, Tokobo",
    },
    {
        "index": 127,
        "filename": "127_dyachenko_yuliya_79298210086_anketa.webp",
        "client_name": "Дьяченко Юлия",
        "phone": "+79298210086",
        "comment": "Д/Р 28.10.1996 | Анкета о здоровье",
    },
    {
        "index": 128,
        "filename": "128_dorosh_olga_79281289517_anketa.webp",
        "client_name": "Дорош Ольга (анкета)",
        "phone": "+79281289517",
        "comment": "Д/Р 17.07.1986 | Аллергия: реакция пятнами на массаж на животе и в солярии",
    },
    {
        "index": 129,
        "filename": "129_dorosh_olga_79281289517_pamyatka.webp",
        "client_name": "Дорош Ольга (памятка)",
        "phone": "+79281289517",
        "comment": "Розацеа с 2019 (ремиссия) | Реакция на Hyalrepair 04 | Hyaluform 1% | Уход: Антикупероз, Angiopharm, пептиды, Icon Skin, Round Lab",
    },
    {
        "index": 130,
        "filename": "130_denisova_lyubov_79518288197_anketa.webp",
        "client_name": "Денисова Любовь (анкета)",
        "phone": "+79518288197",
        "comment": "Д/Р 18.08.1985 | Дерматозоподобные шероховатые пятна на щеке 2х3 см | Аллергия на рыбу",
    },
    {
        "index": 131,
        "filename": "131_denisova_lyubov_79518288197_pamyatka.webp",
        "client_name": "Денисова Любовь (памятка)",
        "phone": "+79518288197",
        "comment": "Салициловый пилинг, Hyaluform 1%, Hyalrepair 04, C-Peel (2024-2026) | Уход: Ламеллярный, Angiopharm, Etimia транексам., Kaine комбуча",
    },
    {
        "index": 132,
        "filename": "132_dyakonova_darya_79515164064_anketa.webp",
        "client_name": "Дьяконова Дарья",
        "phone": "+79515164064",
        "comment": "Д/Р 06.10.1998 | Демодекоз (Розамет, метронидазол, Адвантан) | Отек на кислоты | Назначено: Азелик гель, Рос лосьон",
    },
    {
        "index": 133,
        "filename": "133_barats_anastasiya_79514922409_anketa_pamyatka.webp",
        "client_name": "Барац Анастасия",
        "phone": "+79514922409",
        "comment": "Д/Р 16.09.1984 (38 лет) | NCTF 135 HA+ (март 2023) | Hyalrepair 04 Bioreparant (март-апр 2023)",
    },
    {
        "index": 134,
        "filename": "134_bobrova_marina_79885303777_anketa.webp",
        "client_name": "Боброва Марина",
        "phone": "+79885303777",
        "comment": "36 лет | Анкета о здоровье",
    },
    {
        "index": 135,
        "filename": "135_berkutova_mariya_79286179404_anketa.webp",
        "client_name": "Беркутова Мария",
        "phone": "+79286179404",
        "comment": "Д/Р 11.02.1988 | Реакция носа на солнце (краснота, шелушение), красные пятна на УФ, чувствительность к гиалуроновой кислоте",
    },
    {
        "index": 136,
        "filename": "136_bogaeva_elena_79286155015_anketa.webp",
        "client_name": "Богаева Елена (анкета)",
        "phone": "+79286155015",
        "comment": "Д/Р 26.12.1982 (40 лет) | Любитель бань до 100°C",
    },
    {
        "index": 137,
        "filename": "137_bogaeva_elena_79286155015_pamyatka1.webp",
        "client_name": "Богаева Елена (памятка 1)",
        "phone": "+79286155015",
        "comment": "Миндальный М 3 сл. (май 2023) | Азелак М 3 сл. (май 2023) | Высыпания при шоколаде, ПМС",
    },
    {
        "index": 138,
        "filename": "138_bogaeva_elena_79286155015_pamyatka2.webp",
        "client_name": "Богаева Елена (памятка 2)",
        "phone": "+79286155015",
        "comment": "Чистки лица | Курс Hyalrepair 04, 08 (2021-2023) | Токсин м/б 12 ед, лоб 3.5 ед | Липостоп 2 мл подбородок",
    },
    {
        "index": 139,
        "filename": "139_bondareva_elena_79099192324_anketa.webp",
        "client_name": "Бондарева Елена",
        "phone": "+79099192324",
        "comment": "г. Москва | Анкета о здоровье",
    },
    {
        "index": 140,
        "filename": "140_bushina_evgeniya_79185828901_anketa.webp",
        "client_name": "Бушина Евгения",
        "phone": "+79185828901",
        "comment": "Д/Р 07.05.1986 | Крапивница неясной этиологии | Уставшая кожа, фотостарение, купероз, поры, гиперкератоз",
    },
    {
        "index": 141,
        "filename": "141_shevchenko_yuliya_79612878418_anketa.webp",
        "client_name": "Шевченко Юлия (анкета)",
        "phone": "+79612878418",
        "comment": "Д/Р 09.08.1991 (31 г) | Аллергия на витамин C с 11 лет | Губы",
    },
    {
        "index": 142,
        "filename": "142_shevchenko_yuliya_79612878418_pamyatka.webp",
        "client_name": "Шевченко Юлия (памятка)",
        "phone": "+79612878418",
        "comment": "Hyaluform 1% (красные пятна) | Azelac 14 + Azelac маска (папуло-пустулезные воспаления) | Plinest (2026) | Уход: Сеспантенол, Ламедерм",
    },
    {
        "index": 143,
        "filename": "143_shehavtsova_irina_79185417247_soglasie.webp",
        "client_name": "Шехавцова Ирина (Релатокс)",
        "phone": "+79185417247",
        "comment": "Д/Р 18.10.1984 | Релатокс: лоб 5 ед, м/б 12 ед (24.01.24)",
    },
    {
        "index": 144,
        "filename": "144_yapromysheva_natalya_79281052042_pamyatka.webp",
        "client_name": "Япромышева Наталья (памятка)",
        "phone": "+79281052042",
        "comment": "Мезо головы Apriline Hair (4 процедуры 2023) | Celluslim 1.6-3.0 мл | Липостоп 3.0 мл | М-комплекс 3.0 мл лицо+шея",
    },
    {
        "index": 145,
        "filename": "145_titova_anna_79281550185_anketa.webp",
        "client_name": "Титова Анна (анкета)",
        "phone": "+79281550185",
        "comment": "Д/Р 24.02.1982 | III фототип, нормальная обезвоженная кожа, тусклость, пигментация лба",
    },
    {
        "index": 146,
        "filename": "146_titova_anna_79281550185_pamyatka.webp",
        "client_name": "Титова Анна (памятка)",
        "phone": "+79281550185",
        "comment": "Ботулотоксин м/б 12 ед (2023) | C-Peel + Hyaluform 1% (2024) | Hyalrepair 02 Bioreparant (2024)",
    },
    {
        "index": 147,
        "filename": "147_tipiko_elena_79281146974_anketa_soglasie.webp",
        "client_name": "Типико Елена (анкета/Релатокс)",
        "phone": "+79281146974",
        "comment": "Д/Р 09.12.1985 | Витилиго с 2020 | Аллергия на сырые яйца | Релатокс м/б 12 ед, лоб 5 ед (2024)",
    },
    {
        "index": 148,
        "filename": "148_tipiko_elena_79281146974_pamyatka.webp",
        "client_name": "Типико Елена (памятка)",
        "phone": "+79281146974",
        "comment": "Курс Азелаиновых пилингов (2022-2023) | Skin Synergy Vitamin C + Peel + Азелак ру | Карбокситерапия | Уход: Retises, Hydraderm",
    },
    {
        "index": 149,
        "filename": "149_tyutyunnikova_natalya_79996936243_anketa.webp",
        "client_name": "Тютюнникова Наталья (анкета)",
        "phone": "+79996936243",
        "comment": "Д/Р 09.09.1988 (34 г) | Витилиго с ноября 2022 (лоб, глаз, интимная зона)",
    },
    {
        "index": 150,
        "filename": "150_tyutyunnikova_natalya_79996936243_pamyatka.webp",
        "client_name": "Тютюнникова Наталья (памятка)",
        "phone": "+79996936243",
        "comment": "Реакция воспалением на крем Atopalm | Назначено: Etimia гель, Etimia крем с альфа-липоевой кислотой",
    },
    {
        "index": 151,
        "filename": "151_ustik_svetlana_79381445168_anketa.webp",
        "client_name": "Устик Светлана (анкета)",
        "phone": "+79381445168",
        "comment": "Д/Р 16.01.1989 | Нейротоксин, плазмолифтинг (дек. 2024)",
    },
    {
        "index": 152,
        "filename": "152_sayanova_valentina_79064210475_anketa.webp",
        "client_name": "Саянова Валентина (анкета)",
        "phone": "+79064210475",
        "comment": "Д/Р 06.04.1984 (39 л) | Аллергия: пчелы, тетрациклины | Пигментация 7 лет | Обезвоженная, купероз | Краснота на мороз/вино",
    },
    {
        "index": 153,
        "filename": "153_sayanova_valentina_79064210475_pamyatka.webp",
        "client_name": "Саянова Валентина (памятка)",
        "phone": "+79064210475",
        "comment": "Стойкая эритема, шершавость, гиперкератоз | Антикуперозная сыворотка | Atopalm, Etimia транексам./азелаин., Angiopharm",
    },
    {
        "index": 154,
        "filename": "154_sirotina_marina_79885760684_anketa.webp",
        "client_name": "Сиротина Марина (анкета)",
        "phone": "+79885760684",
        "comment": "Д/Р 08.09.2002 | Процедуры 2 недели назад",
    },
    {
        "index": 155,
        "filename": "155_sirotina_marina_79885760684_pamyatka.webp",
        "client_name": "Сиротина Марина (памятка)",
        "phone": "+79885760684",
        "comment": "Hyalrepair 02 (лифтинг, ластеминт) | Hyalrepair 04 (пигментация после моря)",
    },
    {
        "index": 156,
        "filename": "156_polyakova_tatyana_79286057512_anketa.webp",
        "client_name": "Полякова Татьяна",
        "phone": "+79286057512",
        "comment": "Анкета о здоровье | Эстетический уход",
    },
    {
        "index": 157,
        "filename": "157_shelehova_svetlana_79281327465.webp",
        "client_name": "Шелехова Светлана",
        "phone": "+79281327465",
        "comment": "Скриншот контакта | Чат MAX (25.08.2026 11:51 AM)",
    },
    {
        "index": 158,
        "filename": "158_gorodinets_marina_79185075558.webp",
        "client_name": "Городинец Марина",
        "phone": "+79185075558",
        "comment": "Скриншот контакта | Чат MAX (25.08.2026 11:52 AM)",
    }
]

# Update Markdown
with open(CATALOG_MD, "r", encoding="utf-8") as f:
    md_lines = f.readlines()

new_md_lines = []
for line in md_lines:
    if line.startswith("# Реестр"):
        new_md_lines.append("# Реестр выгруженных медиа и карточек клиентов (Диалог 29036565)\n")
    elif "Всего скачано файлов:" in line:
        new_md_lines.append(f"Всего скачано файлов: **158** в папку [`media_29036565`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/media_29036565).\n")
    else:
        new_md_lines.append(line)

for ne in aug25_entries:
    f_path = f"file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/media_29036565/{ne['filename']}"
    line = f"| {ne['index']} | [{ne['filename']}]({f_path}) | **{ne['client_name']}** | {ne['phone']} | {ne['comment']} |\n"
    new_md_lines.append(line)

with open(CATALOG_MD, "w", encoding="utf-8") as f:
    f.writelines(new_md_lines)
print(f"Updated {CATALOG_MD.name}")

# Update JSON
with open(CATALOG_JSON, "r", encoding="utf-8") as f:
    cat_json = json.load(f)

for ne in aug25_entries:
    cat_json.append({
        "index": ne["index"],
        "filename": ne["filename"],
        "client_name": ne["client_name"],
        "phone": ne["phone"].replace("+", ""),
        "comment": ne["comment"],
        "raw_text": ne["comment"],
        "source_url": ""
    })

with open(CATALOG_JSON, "w", encoding="utf-8") as f:
    json.dump(cat_json, f, ensure_ascii=False, indent=2)
print(f"Updated {CATALOG_JSON.name}")
