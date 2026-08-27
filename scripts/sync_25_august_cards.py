import os
import sys
import shutil
import sqlite3
import json
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MEDIA_ROOT = PROJECT_ROOT / "media_29036565"
AUG25_DIR = MEDIA_ROOT / "2026-08-25"
GLADKAYA_DB = PROJECT_ROOT / "gladkaya.db"
CRM_DB = PROJECT_ROOT / "crm.db"
KB_FILE = PROJECT_ROOT / "knowledge_base" / "gladkaya" / "05_client_cards.txt"
CATALOG_MD = MEDIA_ROOT / "CLIENT_CARDS_CATALOG.md"
CATALOG_JSON = MEDIA_ROOT / "clients_catalog.json"

# 1. File mappings for 25 August media
file_mappings = [
    ("photo_25aug_01.webp", "120_kurak_ekaterina_79081919317.webp"),
    ("photo_25aug_03.webp", "121_gorbacheva_yuliya_79298015507_anketa.webp"),
    ("photo_25aug_02.webp", "122_gorbacheva_yuliya_79298015507_pamyatka.webp"),
    ("photo_25aug_04.webp", "123_zinoveva_lida_79281753539_soglasie.webp"),
    ("photo_25aug_05.webp", "124_gamayunova_anastasiya_79289018390_anketa.webp"),
    ("photo_25aug_06.webp", "125_konoshkova_natalya_79168159940_anketa.webp"),
    ("photo_25aug_07.webp", "126_konoshkova_natalya_79168159940_pamyatka.webp"),
    ("photo_25aug_08.webp", "127_dyachenko_yuliya_79298210086_anketa.webp"),
    ("photo_25aug_09.webp", "128_dorosh_olga_79281289517_anketa.webp"),
    ("photo_25aug_10.webp", "129_dorosh_olga_79281289517_pamyatka.webp"),
    ("photo_25aug_11.webp", "130_denisova_lyubov_79518288197_anketa.webp"),
    ("photo_25aug_12.webp", "131_denisova_lyubov_79518288197_pamyatka.webp"),
    ("photo_25aug_13.webp", "132_dyakonova_darya_79515164064_anketa.webp"),
    ("photo_25aug_14.webp", "133_barats_anastasiya_79514922409_anketa_pamyatka.webp"),
    ("photo_25aug_15.webp", "134_bobrova_marina_79885303777_anketa.webp"),
    ("photo_25aug_16.webp", "135_berkutova_mariya_79286179404_anketa.webp"),
    ("photo_25aug_17.webp", "136_bogaeva_elena_79286155015_anketa.webp"),
    ("photo_25aug_18.webp", "137_bogaeva_elena_79286155015_pamyatka1.webp"),
    ("photo_25aug_19.webp", "138_bogaeva_elena_79286155015_pamyatka2.webp"),
    ("photo_25aug_20.webp", "139_bondareva_elena_79099192324_anketa.webp"),
    ("photo_25aug_21.webp", "140_bushina_evgeniya_79185828901_anketa.webp"),
    ("photo_25aug_22.webp", "141_shevchenko_yuliya_79612878418_anketa.webp"),
    ("photo_25aug_23.webp", "142_shevchenko_yuliya_79612878418_pamyatka.webp"),
    ("photo_25aug_24.webp", "143_shehavtsova_irina_79185417247_soglasie.webp"),
    ("photo_25aug_25.webp", "144_yapromysheva_natalya_79281052042_pamyatka.webp"),
    ("photo_25aug_26.webp", "145_titova_anna_79281550185_anketa.webp"),
    ("photo_25aug_27.webp", "146_titova_anna_79281550185_pamyatka.webp"),
    ("photo_25aug_28.webp", "147_tipiko_elena_79281146974_anketa_soglasie.webp"),
    ("photo_25aug_29.webp", "148_tipiko_elena_79281146974_pamyatka.webp"),
    ("photo_25aug_30.webp", "149_tyutyunnikova_natalya_79996936243_anketa.webp"),
    ("photo_25aug_31.webp", "150_tyutyunnikova_natalya_79996936243_pamyatka.webp"),
    ("photo_25aug_32.webp", "151_ustik_svetlana_79381445168_anketa.webp"),
    ("photo_25aug_33.webp", "152_sayanova_valentina_79064210475_anketa.webp"),
    ("photo_25aug_34.webp", "153_sayanova_valentina_79064210475_pamyatka.webp"),
    ("photo_25aug_35.webp", "154_sirotina_marina_79885760684_anketa.webp"),
    ("photo_25aug_36.webp", "155_sirotina_marina_79885760684_pamyatka.webp"),
    ("photo_25aug_37.webp", "156_polyakova_tatyana_79286057512_anketa.webp"),
    ("photo_25aug_38.webp", "157_shelehova_svetlana_79281327465.webp"),
    ("photo_25aug_39.webp", "158_gorodinets_marina_79185075558.webp")
]

for src_name, dst_name in file_mappings:
    src_p = AUG25_DIR / src_name
    dst_p = MEDIA_ROOT / dst_name
    if src_p.exists():
        shutil.copy2(src_p, dst_p)
        print(f"Copied {src_name} -> {dst_name}")

# 2. Detailed list of 27 clients from August 25
clients_aug25 = [
    {
        "num": 54,
        "name": "Курак Екатерина",
        "phone": "79081919317",
        "phone_fmt": "+7 (908) 191-93-17",
        "dob": "",
        "profile": "Индивидуальный уход за кожей лица и регулярные эстетические процедуры.",
        "appointments": "Подбор домашнего ухода и консультация косметолога.",
        "notes": "Карточка контакта из чата MAX (25.08.2026). Фото: 120_kurak_ekaterina_79081919317.webp"
    },
    {
        "num": 55,
        "name": "Горбачёва Юлия",
        "phone": "79298015507",
        "phone_fmt": "+7 (929) 801-55-07",
        "dob": "26.11.1987",
        "profile": "Тёмные круги под глазами, сосудистый рисунок на лице (36 лет). Аллергия на Супрастин. В ноябре проводился пилинг.",
        "appointments": "Биорепарация Hyalrepair 04 Bioreparant 1.5 ml (21.03.24, 18.04.24, 29.07.24) + C-Peel сыворотка. Полинуклеотиды Plinest (01.06.26).",
        "notes": "Анкета о здоровье и памятка процедур. Фото: 121_gorbacheva_yuliya_79298015507_anketa.webp, 122_gorbacheva_yuliya_79298015507_pamyatka.webp"
    },
    {
        "num": 56,
        "name": "Зиновьева Лида",
        "phone": "79281753539",
        "phone_fmt": "+7 (928) 175-35-39",
        "dob": "",
        "profile": "Ботулинотерапия: коррекция мимических морщин верхней и нижней трети лица, шеи.",
        "appointments": "Релатокс (27.01.24, протокол на 39 ед.: шея 18, подбородок 7+1, лоб 10+2, межбровье 12). Докоррекция (16.02.24: 1, 2 ед.). Релатокс (26.07.24, протокол на 29 ед.: мышца гордецов 3 ед., периорбитальная зона л/пр 7+7 ед., лоб 12 ед.).",
        "notes": "Информированное согласие Релатокс. Фото: 123_zinoveva_lida_79281753539_soglasie.webp"
    },
    {
        "num": 57,
        "name": "Гамаюнова Анастасия",
        "phone": "79289018390",
        "phone_fmt": "+7 (928) 901-83-90",
        "dob": "14.07.1999",
        "profile": "Аллергоанамнез: аллергия на бытовую пыль, шерсть, пух. Непереносимость антибиотиков: цефотаксим (цефазолин) — одышка/головокружение. Носит брекеты. Ранее страдала акне (акне прошли).",
        "appointments": "Жёлтый (ретиноевый) пилинг (июнь). Комплексный поддерживающий уход.",
        "notes": "Анкета о здоровье. Фото: 124_gamayunova_anastasiya_79289018390_anketa.webp"
    },
    {
        "num": 58,
        "name": "Коношкова Наталья",
        "phone": "79168159940",
        "phone_fmt": "+7 (916) 815-99-40",
        "dob": "",
        "profile": "Жирная комбинированная кожа в хорошем состоянии. Закрытые комедоны на щеках с переходом в локальные воспаления. Вспыхивает при отмене Азелика. Посттравматическая сосудистая пигментация слева.",
        "appointments": "Пилинги Azelac M (19.02.24: 2 слоя 30 мин + Розоил маска; 22.09.24: 2 слоя + экстракция 10-15 комедонов на подбородке + Profec маска + Розоил маска 20 мин; 28.04.25: 3 слоя + Profec маска 15 мин). Домашний уход: гель Cetaphil, сыворотка Akme с ниацинамидом, увл. крем Akme (вечер), Bioderma Sebium крем (утро), Клензит на ночь точечно на щеки, энзимная пудра, солнцезащита SPF Tokobo.",
        "notes": "Анкета и памятка процедур. Фото: 125_konoshkova_natalya_79168159940_anketa.webp, 126_konoshkova_natalya_79168159940_pamyatka.webp"
    },
    {
        "num": 59,
        "name": "Дьяченко Юлия",
        "phone": "79298210086",
        "phone_fmt": "+7 (929) 821-00-86",
        "dob": "28.10.1996",
        "profile": "Молодая кожа, комплексная терапия и уход за лицом.",
        "appointments": "Первичная диагностика и составление карты процедур.",
        "notes": "Анкета о здоровье. Фото: 127_dyachenko_yuliya_79298210086_anketa.webp"
    },
    {
        "num": 60,
        "name": "Дорош Ольга",
        "phone": "79281289517",
        "phone_fmt": "+7 (928) 128-95-17",
        "dob": "17.07.1986",
        "profile": "Нормальная обезвоженная кожа. Анамнез: розацеа с 2019 г. (последние 2 года стойкая ремиссия). Щеки розовеют от алкоголя, холода, жары. Аллергия на крем Holy Land. Местная реакция на Hyalrepair 04 (красные папулы). Пятна после массажа на животе и в солярии.",
        "appointments": "Биорепарация Hyalrepair 04 Bioreparant 1.5 ml (29.03.24). Биоревитализация Hyaluform 1% 1.5 ml (14.06.24). Домашний уход: Антикуперозная сыворотка, активный тоник Angiopharm, крем с церамидами Angiopharm, крем для век с пептидами, сыворотка Icon Skin, крем Briva с пептидами, уход Round Lab от покраснений.",
        "notes": "Анкета и памятка процедур. Фото: 128_dorosh_olga_79281289517_anketa.webp, 129_dorosh_olga_79281289517_pamyatka.webp"
    },
    {
        "num": 61,
        "name": "Денисова Любовь",
        "phone": "79518288197",
        "phone_fmt": "+7 (951) 828-81-97",
        "dob": "18.08.1985",
        "profile": "Дерматозоподобные шероховатые пятна на правой щеке (2х3 см без четких границ). Аллергия на рыбу (желтый полосатик). Покраснение на тонер Корнеотерапия Skin Synergy и Антикуперозную сыворотку.",
        "appointments": "Салициловый пилинг 20 мин + анти-эйдж маска (09.11.24). Биоревитализация Hyaluform 1% (06.12.24). Биорепарация Hyalrepair 04 (29.12.24, 27.06.25). Пилинги C-Peel (17.01.25, 15.02.25). Визиты 2026: 05.06.26, 03.07.26, 24.07.26. Домашний уход: Ламеллярный крем, увлажняющая сыворотка Angiopharm, крем д/век Angiopharm, тонер Kaine с комбучей 100 мл, Etimia с транексамовой к-той, Etimia крем с НУФ, Sesderma C-Vit.",
        "notes": "Анкета и памятка процедур. Фото: 130_denisova_lyubov_79518288197_anketa.webp, 131_denisova_lyubov_79518288197_pamyatka.webp"
    },
    {
        "num": 62,
        "name": "Дьяконова Дарья",
        "phone": "79515164064",
        "phone_fmt": "+7 (951) 516-40-64",
        "dob": "06.10.1998",
        "profile": "Анамнез: демодекоз (лечилась Розамет, метронидазол в таблетках, мазь Адвантан). Реакция отеком на кислоты и масляные текстуры дома.",
        "appointments": "Рекомендована терапия: гель Азелик, лосьон Рос, деликатное некомедогенное очищение.",
        "notes": "Анкета о здоровье. Фото: 132_dyakonova_darya_79515164064_anketa.webp"
    },
    {
        "num": 63,
        "name": "Барац Анастасия",
        "phone": "79514922409",
        "phone_fmt": "+7 (951) 492-24-09",
        "dob": "16.09.1984",
        "profile": "Курсовая мезотерапия и биорепарация (38 лет).",
        "appointments": "NCTF 135 HA+ (03.03.23). Hyalrepair 04 Bioreparant 1.5 ml (17.03.23, 10.04.23).",
        "notes": "Анкета и памятка процедур на одном бланке. Фото: 133_barats_anastasiya_79514922409_anketa_pamyatka.webp"
    },
    {
        "num": 64,
        "name": "Боброва Марина",
        "phone": "79885303777",
        "phone_fmt": "+7 (988) 530-37-77",
        "dob": "",
        "profile": "Комплексный антивозрастной уход и восстановление тургора кожи (36 лет).",
        "appointments": "Первичная консультация и подбор протокола ухода.",
        "notes": "Анкета о здоровье. Фото: 134_bobrova_marina_79885303777_anketa.webp"
    },
    {
        "num": 65,
        "name": "Беркутова Мария",
        "phone": "79286179404",
        "phone_fmt": "+7 (928) 617-94-04",
        "dob": "11.02.1988",
        "profile": "Кожа носа реагирует на солнце покраснением и шелушением. Реакция на УФ — красные пятна. Аллергия / чувствительность на косметические компоненты с плотной гиалуроновой кислотой.",
        "appointments": "Солнцезащитные барьерные протоколы и деликатное восстановление эпидермиса.",
        "notes": "Анкета о здоровье. Фото: 135_berkutova_mariya_79286179404_anketa.webp"
    },
    {
        "num": 66,
        "name": "Богаева Елена",
        "phone": "79286155015",
        "phone_fmt": "+7 (928) 615-50-15",
        "dob": "26.12.1982",
        "profile": "Любитель высокотемпературных бань (до 100°C). 40 лет. Склонность к высыпаниям при нарушении диеты (шоколад, ПМС).",
        "appointments": "Чистка лица (27.06.21, 06.06.23). Курс Hyalrepair 04 (06.08.21, 21.06.22, 18.07.22, 15.06.23, 30.06.23, 21.07.23). Hyalrepair 08 (20.07.22). Пилинги: Миндальный М 3 слоя (12.05.23), Азелак М 3 слоя (26.05.23), Манделак (06.06.23). Ботулинотерапия: токсин межбровье 12 ед, лоб 3.5 ед (30.06.23). Липолитик Липостоп 2 мл в подбородок (21.07.23).",
        "notes": "Анкета и две памятки процедур. Фото: 136_bogaeva_elena_79286155015_anketa.webp, 137_bogaeva_elena_79286155015_pamyatka1.webp, 138_bogaeva_elena_79286155015_pamyatka2.webp"
    },
    {
        "num": 67,
        "name": "Бондарева Елена",
        "phone": "79099192324",
        "phone_fmt": "+7 (909) 919-23-24",
        "dob": "",
        "profile": "Клиент из г. Москва. Индивидуальный уход за кожей лица в поездках и омолаживающие процедуры.",
        "appointments": "Индивидуальные сессии при визитах в Ростов-на-Дону.",
        "notes": "Анкета о здоровье. Фото: 139_bondareva_elena_79099192324_anketa.webp"
    },
    {
        "num": 68,
        "name": "Бушина Евгения",
        "phone": "79185828901",
        "phone_fmt": "+7 (918) 582-89-01",
        "dob": "07.05.1986",
        "profile": "Аллергия: крапивница неясной этиологии. Статус кожи: уставшая кожа, фотостарение, купероз, расширенные поры, обезвоженность, гиперкератоз. Жалобы на морщины на лбу и тусклый цвет.",
        "appointments": "Коррекция фотостарения и гиперкератоза. Домашний уход: пенка Липидемик, крем L'Oreal.",
        "notes": "Анкета о здоровье. Фото: 140_bushina_evgeniya_79185828901_anketa.webp"
    },
    {
        "num": 69,
        "name": "Шевченко Юлия",
        "phone": "79612878418",
        "phone_fmt": "+7 (961) 287-84-18",
        "dob": "09.08.1991",
        "profile": "Аллергия на витамин C с 11 лет, возможно на пыль. Стягивание кожи после умывания, шелушение. Реакция на Hyaluform (красные пятна на подбородке и носогубных складках). С осени 2023 обострение папуло-пустулезных воспалений на щеках от Aglicolic и гидрадерм.",
        "appointments": "Биоревитализация Hyaluform 1% (18.12.22). Пилинги Azelac 14 гель 15 мин + Azelac маска 10 мин (19.03.24). Полинуклеотиды Plinest (27.02.26). Контурная пластика губ. Домашний уход: Сеспантенол, Ламедерм.",
        "notes": "Анкета и памятка процедур. Фото: 141_shevchenko_yuliya_79612878418_anketa.webp, 142_shevchenko_yuliya_79612878418_pamyatka.webp"
    },
    {
        "num": 70,
        "name": "Шехавцова Ирина",
        "phone": "79185417247",
        "phone_fmt": "+7 (918) 541-72-47",
        "dob": "18.10.1984",
        "profile": "Ботулинотерапия мимических морщин верхней трети лица.",
        "appointments": "Релатокс 17 ед. (24.01.24: лоб 1х5 = 5 ед., межбровье 12 ед.).",
        "notes": "Информированное согласие Релатокс. Фото: 143_shehavtsova_irina_79185417247_soglasie.webp"
    },
    {
        "num": 71,
        "name": "Япромышева Наталья",
        "phone": "79281052042",
        "phone_fmt": "+7 (928) 105-20-42",
        "dob": "",
        "profile": "Трихологическая мезотерапия и коррекция локальных жировых отложений лица и шеи.",
        "appointments": "Курс мезотерапии кожи головы Apriline Hair (06.04.23, 25.04.23, 26.05.23, 16.06.23). Липолитик Celluslim 1.6-3.0 мл (14.09.23, 25.09.23). Липостоп 3.0 мл (04.09.23). М-комплекс 3.0 мл лицо+шея (19.10.23).",
        "notes": "Памятка процедур. Фото: 144_yapromysheva_natalya_79281052042_pamyatka.webp"
    },
    {
        "num": 72,
        "name": "Титова Анна",
        "phone": "79281550185",
        "phone_fmt": "+7 (928) 155-01-85",
        "dob": "24.02.1982",
        "profile": "III фототип. Нормальная обезвоженная кожа. Жалобы: тусклый цвет лица, уставший вид, мимические морщинки на лбу, гиперпигментация лба. Дома ранее использовала только Nivea.",
        "appointments": "Ботулинотерапия: межбровье 12 ед (16.04.23). Пилинг C-Peel + Hyaluform 1% 1.5 ml (08.04.24). Биорепарация Hyalrepair 02 Bioreparant 1.5 ml (25.05.24).",
        "notes": "Анкета и памятка процедур. Фото: 145_titova_anna_79281550185_anketa.webp, 146_titova_anna_79281550185_pamyatka.webp"
    },
    {
        "num": 73,
        "name": "Типико Елена",
        "phone": "79281146974",
        "phone_fmt": "+7 (928) 114-69-74",
        "dob": "09.12.1985",
        "profile": "Витилиго с 2020 г. (руки, пальцы, тело). Аллергия на сырые куриные яйца. Домашний уход ранее отсутствовал. При первых пилингах появлялась папуло-пустулезная сыпь на щеках и подбородке, затем стойкий лифтинг и укрепление сосудов.",
        "appointments": "Курс пилингов: Азелаиновый (14.12.22, 24.12.22, 08.01.23, 11.04.23, 04.08.23). Skin Synergy Vitamin C + Peel + Азелак ру + пептидная маска (29.11.24). Ангио Карбокситерапия (15.03.25). Ботулинотерапия Релатокс: межбровье 12 ед, лоб 5 ед (30.01.24). Домашний уход: Retises крем-гель, Retises крем д/век, Hydraderm Hyal, C-Vit флюид.",
        "notes": "Анкета, согласие Релатокс и памятка. Фото: 147_tipiko_elena_79281146974_anketa_soglasie.webp, 148_tipiko_elena_79281146974_pamyatka.webp"
    },
    {
        "num": 74,
        "name": "Тютюнникова Наталья",
        "phone": "79996936243",
        "phone_fmt": "+7 (999) 693-62-43",
        "dob": "09.09.1988",
        "profile": "Витилиго с ноября 2022 г. (лоб, правый глаз, интимная зона). 34 года. Высыпания на косметику через неделю применения — реакция воспалением на крем Atopalm.",
        "appointments": "Подбор лечебного и восстанавливающего ухода: гель Etimia, крем Etimia с альфа-липоевой кислотой.",
        "notes": "Анкета и памятка процедур. Фото: 149_tyutyunnikova_natalya_79996936243_anketa.webp, 150_tyutyunnikova_natalya_79996936243_pamyatka.webp"
    },
    {
        "num": 75,
        "name": "Устик Светлана Сергеевна",
        "phone": "79381445168",
        "phone_fmt": "+7 (938) 144-51-68",
        "dob": "16.01.1989",
        "profile": "Регулярный инъекционный и аппаратный уход за кожей лица.",
        "appointments": "Нейротоксин (август), плазмолифтинг (декабрь 2024). Подбор домашнего постпроцедурного ухода.",
        "notes": "Анкета о здоровье. Фото: 151_ustik_svetlana_79381445168_anketa.webp"
    },
    {
        "num": 76,
        "name": "Саянова Валентина",
        "phone": "79064210475",
        "phone_fmt": "+7 (906) 421-04-75",
        "dob": "06.04.1984",
        "profile": "Аллергия на укусы пчел, антибиотики тетрациклинового ряда. Пигментация во время беременности (7 лет назад). Комбинированная обезвоженная чувствительная себопрофицитная кожа, деформационный тип старения, купероз/сосудистые звездочки на щеках. Краснеет на мороз и вино. Стойкая эритема, шершавость, гиперкератоз.",
        "appointments": "Антикуперозная сыворотка (18.03.24). Терапия эритемы и восстановление липидного барьера (03.04.25): Atopalm крем, очищающий гель Etimia, крем Etimia с транексамовой и азелаиновой кислотами. Дома: ламеллярный крем Angiopharm, тоник для чувств. кожи Angiopharm.",
        "notes": "Анкета и памятка процедур. Телефон подтвержден в чате MAX. Фото: 152_sayanova_valentina_79064210475_anketa.webp, 153_sayanova_valentina_79064210475_pamyatka.webp"
    },
    {
        "num": 77,
        "name": "Сиротина Марина",
        "phone": "79885760684",
        "phone_fmt": "+7 (988) 576-06-84",
        "dob": "08.09.2002",
        "profile": "Молодая кожа, коррекция гиперпигментации после инсоляции/моря и поддержание тонуса.",
        "appointments": "Биорепарация Hyalrepair 02 Bioreparant 1.5 ml на лифтинг (02.08) + домашний ластеминт. Hyalrepair 04 Bioreparant 1.5 ml от пигментации после моря (21.08).",
        "notes": "Анкета и памятка процедур. Фото: 154_sirotina_marina_79885760684_anketa.webp, 155_sirotina_marina_79885760684_pamyatka.webp"
    },
    {
        "num": 78,
        "name": "Полякова Татьяна",
        "phone": "79286057512",
        "phone_fmt": "+7 (928) 605-75-12",
        "dob": "",
        "profile": "Индивидуальный уход и эстетическая косметология лица.",
        "appointments": "Консультация и подбор базовой программы ухода.",
        "notes": "Анкета о здоровье. Фото: 156_polyakova_tatyana_79286057512_anketa.webp"
    },
    {
        "num": 79,
        "name": "Шелехова Светлана",
        "phone": "79281327465",
        "phone_fmt": "+7 (928) 132-74-65",
        "dob": "",
        "profile": "Профессиональный подбор косметики и косметологических процедур.",
        "appointments": "Индивидуальный план салонного ухода.",
        "notes": "Карточка контакта из чата MAX (25.08.2026 11:51 AM). Фото: 157_shelehova_svetlana_79281327465.webp"
    },
    {
        "num": 80,
        "name": "Городинец Марина",
        "phone": "79185075558",
        "phone_fmt": "+7 (918) 507-55-58",
        "dob": "",
        "profile": "Косметологический уход за кожей лица и подбор средств домашнего протокола.",
        "appointments": "Индивидуальная консультация косметолога.",
        "notes": "Карточка контакта из чата MAX (25.08.2026 11:52 AM). Фото: 158_gorodinets_marina_79185075558.webp"
    }
]

# 3. Update SQLite databases
for db_path in [GLADKAYA_DB, CRM_DB]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    for cl in clients_aug25:
        notes_full = f"Профиль: {cl['profile']} | Назначения: {cl['appointments']} | {cl['notes']}"
        if cl['dob']:
            notes_full = f"Д/Р: {cl['dob']} | {notes_full}"
            
        cur.execute("SELECT id FROM clients WHERE phone = ?", (cl['phone'],))
        row = cur.fetchone()
        if row:
            cur.execute("""
                UPDATE clients SET name = ?, notes = ?, source = 'max_cards' WHERE phone = ?
            """, (cl['name'], notes_full, cl['phone']))
            print(f"[{db_path.name}] Updated client {cl['name']} ({cl['phone']})")
        else:
            cur.execute("""
                INSERT INTO clients (name, phone, balance, source, tenant_id, notes)
                VALUES (?, ?, '0', 'max_cards', 1, ?)
            """, (cl['name'], cl['phone'], notes_full))
            print(f"[{db_path.name}] Inserted client {cl['name']} ({cl['phone']})")
    conn.commit()
    conn.close()

# 4. Append to 05_client_cards.txt
kb_append_text = "\n"
for cl in clients_aug25:
    dob_line = f"• Дата рождения: {cl['dob']}\n" if cl['dob'] else ""
    kb_append_text += f"""
Клиент №{cl['num']}: {cl['name']}
• Телефон: {cl['phone_fmt']}
{dob_line}• Профиль кожи / Запрос: {cl['profile']}
• Назначения и уход: {cl['appointments']}
• Примечания / Логистика: {cl['notes']}
"""

with open(KB_FILE, "r", encoding="utf-8") as f:
    current_kb = f.read()

if "Клиент №54: Курак Екатерина" not in current_kb:
    with open(KB_FILE, "a", encoding="utf-8") as f:
        f.write(kb_append_text)
    print(f"Appended {len(clients_aug25)} new clients to {KB_FILE.name}")
else:
    print(f"Clients already in {KB_FILE.name}")

print("\n--- ALL 27 NEW CLIENTS SYNCED SUCCESSFULLY! ---")
