import xml.etree.ElementTree as ET
import os
import re
import json
import csv
import logging
from services.order_service import normalize_phone

logger = logging.getLogger("ai_admin")

# Список распространенных мужских имен в России для эвристического анализа
MALE_NAMES = {
    'александр', 'алексей', 'анатолий', 'андрей', 'антон', 'аркадий', 'арсений', 'артем', 'артур',
    'борис', 'вадим', 'валерий', 'василий', 'вениамин', 'виктор', 'виталий', 'владимир', 'владислав',
    'всеволод', 'вячеслав', 'георгий', 'герман', 'глеб', 'григорий', 'даниил', 'данила', 'денис',
    'дмитрий', 'евгений', 'егор', 'елисей', 'ефим', 'захар', 'иван', 'игорь', 'илья', 'кирилл',
    'климент', 'константин', 'леонид', 'макар', 'максим', 'марат', 'марк', 'матвей', 'михаил',
    'никита', 'николай', 'олег', 'павел', 'петр', 'роман', 'ростислав', 'руслан', 'рустам',
    'савелий', 'святослав', 'семен', 'сергей', 'станислав', 'степан', 'тарас', 'тимофей', 'тимур',
    'федор', 'феликс', 'филипп', 'харитон', 'эдуард', 'юрий', 'яков', 'ярослав',
    # Дополнительные имена, встреченные в бьюти-базах
    'магомед', 'тохиржон', 'сейарат', 'вилен', 'василий', 'николай', 'руслан', 'алексей'
}

# Ключевые слова, указывающие на мужской пол
MALE_KEYWORDS = {'муж', 'сын', 'папа', 'отец', 'дедушка'}

# Шаблон июльской рассылки от имени Анатолия
JULY_TEMPLATE = """Ах этот ИЮЛЬ❤️🔥 ❤️🔥 ❤️🔥 
⠀
Я, ваш виртуальный помощник Анатолий, спешу порадовать вас 🔥 июльскими скидками и подарками от центра «Форма»🔥 
⠀
{balance_info}
🍀 При Педикюре выбирайте бонус:
   - Кресло Кегеля по специальной цене 999₽ ⚡️
   - Маникюр + покрытие за 999₽ 💅
   *Также можно воспользоваться ОБОИМИ бонусами сразу!

🍀 Забота о близких: приходите вдвоем и получите скидку 15% каждая! 🌸

🍀 Любая услуга в центре — оформление бровей в ПОДАРОК! 🎁

🍀 При чеке от 4000₽ у стилистов — ампульный уход для волос в ПОДАРОК! 💆‍♀️
⠀
☝🏻 Количество мест ограничено.
⠀
📩 Записаться на консультацию или процедуру нужно в ответном сообщении уже сейчас☝🏼 
⠀
Наши адреса
📍 г. Волгодонск, Молодёжная, 7 и Ленина, 111
⠀
📄 Медицинская лицензия ЛО-61-01-008119
___
Если вы отказываетесь получать мои знаки внимания, напишите мне СТОП"""


def clean_phone(phone_str: str) -> list:
    """Очищает строку с телефонами и возвращает список валидных номеров в формате 7XXXXXXXXXX."""
    if not phone_str:
        return []
    # Находим все последовательности из 10-11 цифр
    found = re.findall(r'\b\d{10,11}\b', str(phone_str))
    cleaned_list = []
    for rp in found:
        cleaned = rp
        if len(cleaned) == 11 and cleaned.startswith('8'):
            cleaned = '7' + cleaned[1:]
        elif len(cleaned) == 10:
            cleaned = '7' + cleaned
        cleaned_list.append(cleaned)
    return cleaned_list


def is_male(fio: str) -> tuple:
    """
    Эвристически определяет, является ли клиент мужчиной.
    Возвращает (is_male_bool, reason_str).
    """
    if not fio:
        return False, "Empty FIO"
        
    fio_lower = fio.lower()
    
    # Очистка текста от знаков препинания и скобок для точного поиска слов
    words = re.findall(r'\b[а-яё\-]+\b', fio_lower)
    
    # 1. Проверка отчества (самый надежный индикатор в русском языке)
    for word in words:
        # Мужские отчества оканчиваются на -ович, -евич, -ич (но не оканчиваются на -ична/-инична - это женские)
        if (word.endswith('ович') or word.endswith('евич') or (word.endswith('ич') and not word.endswith('ична') and not word.endswith('инична'))):
            return True, f"Отчество '{word}'"
            
    # 2. Проверка популярных мужских имен
    for word in words:
        if word in MALE_NAMES:
            return True, f"Имя '{word}'"
            
    # 3. Проверка специфических ключевых слов
    for word in words:
        if word in MALE_KEYWORDS:
            return True, f"Ключевое слово '{word}'"
            
    # Дополнительно: проверка явных приписок (например, "муж Татьяны")
    if " муж " in f" {fio_lower} " or " сын " in f" {fio_lower} ":
        return True, "Приписка о родстве (муж/сын)"
        
    return False, ""


def is_out_of_town(row_text: str) -> bool:
    """Проверяет, является ли клиент иногородним."""
    if not row_text:
        return False
    return "иногород" in row_text.lower()


def parse_balance(balance_str: str) -> tuple:
    """
    Извлекает тип баланса (Депозит/Бонусы) и его сумму.
    Возвращает (balance_type, amount_float, formatted_str).
    """
    if not balance_str:
        return None, 0.0, ""
        
    balance_str_clean = balance_str.replace('\xa0', ' ').strip()
    
    # Ищем тип баланса
    balance_type = None
    if "депозит" in balance_str_clean.lower():
        balance_type = "Депозит"
    elif "бонус" in balance_str_clean.lower():
        balance_type = "Бонусы"
        
    if not balance_type:
        return None, 0.0, ""
        
    # Извлекаем числовое значение (например, "1 280,00" или "1000")
    match = re.search(r'([\d\s]+,\d{2}|[\d\s]+)\s*р\.', balance_str_clean)
    if match:
        amount_str = match.group(1).replace(' ', '').replace(',', '.')
        try:
            amount = float(amount_str)
            return balance_type, amount, balance_str_clean
        except ValueError:
            pass
            
    return balance_type, 0.0, balance_str_clean


def load_salon_clients():
    """
    Парсит файл 'Forma Customers DB/Очищенные_клиенты_июль.csv'
    Возвращает список клиентов для проверки принадлежности к базе.
    """
    csv_path = os.path.join("Forma Customers DB", "Очищенные_клиенты_июль.csv")
    if not os.path.exists(csv_path):
        logger.warning(f"CSV file not found at {csv_path}")
        return []
        
    clients = []
    try:
        with open(csv_path, mode="r", encoding="utf-8") as f:
            # Читаем первую строчку для проверки разделителя и полей
            content = f.read(100)
            delimiter = ";" if ";" in content else ","
            f.seek(0)
            
            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                # Очищаем ключи от BOM
                clean_row = {k.lstrip('\ufeff'): v for k, v in row.items()}
                fio = clean_row.get("ФИО", "")
                if not fio:
                    continue
                # Убираем суффикс " уч" (ученик/учетная запись)
                if fio.endswith(" уч"):
                    fio = fio[:-3]
                    
                phone = clean_row.get("Телефон", "").strip()
                balance = clean_row.get("Баланс в Клатч", "").strip()
                message_text = clean_row.get("Текст Сообщения", "").strip()
                
                clients.append({
                    "name": fio.strip(),
                    "phone": phone,
                    "balance": balance if balance else "Депозит: 0,00 р.",
                    "previous_service": "Маникюр / Стрижка",
                    "status": "Спит",
                    "message": message_text
                })
    except Exception as e:
        logger.error(f"Error parsing Salon CSV: {e}")
        
    return clients


def generate_personal_message(fio: str, balance_str: str) -> str:
    """Генерирует индивидуальный текст сообщения для клиента с учетом баланса."""
    first_name = "клиент"
    if fio:
        # Пробуем вычленить имя (обычно это второе слово при формате Фамилия Имя Отчество, или первое если Имя Фамилия)
        parts = [p.strip() for p in re.split(r'[\s,()]+', fio) if p.strip()]
        # Исключаем слова "нет рассылке", "акция" и т.д.
        clean_parts = [p for p in parts if p.lower() not in {'нет', 'рассылке', 'рассылки', 'акция', 'вк', 'новая', 'серебро'}]
        if len(clean_parts) >= 2:
            # В РФ базах обычно идет Фамилия Имя Отчество. Проверим второе слово
            name_candidate = clean_parts[1]
            if not name_candidate.endswith('а') and not name_candidate.endswith('я') and not name_candidate.endswith('и') and not name_candidate.endswith('на'):
                # Если второе слово не похоже на женское имя по окончаниям, проверим первое
                if clean_parts[0].endswith('а') or clean_parts[0].endswith('я'):
                    first_name = clean_parts[0]
                else:
                    first_name = name_candidate
            else:
                first_name = name_candidate
        elif len(clean_parts) == 1:
            first_name = clean_parts[0]
            
    # Капитализируем имя
    first_name = first_name.capitalize()
    
    # Формируем блок баланса
    balance_type, amount, raw_bal = parse_balance(balance_str)
    balance_info = ""
    if balance_type and amount > 0:
        # Убираем точку на конце raw_bal (например, "Депозит: 1 000,00 р."), чтобы избежать двойной точки в предложении
        raw_bal_clean = raw_bal.rstrip('.')
        balance_info = f"💡 Кстати! У вас на балансе есть {raw_bal_clean}. Вы можете полностью или частично оплатить ими процедуры по акции! 🥰\n⠀\n"
        
    # Подставляем в шаблон
    message = JULY_TEMPLATE.format(balance_info=balance_info)
    
    # Заменяем "И вновь я" на персонализированное приветствие
    message = f"Здравствуйте, {first_name}! 🌸\n\n" + message
    
    return message


def is_client_in_database(phone: str) -> bool:
    """
    Проверяет, есть ли клиент с указанным номером телефона в клиентской базе.
    Используется для фильтрации сообщений от неизвестных номеров.
    """
    if not phone:
        return False
    
    # НОРМАЛИЗУЕМ телефон для корректного сравнения
    normalized_phone = normalize_phone(phone)
    
    clients = load_salon_clients()
    for client in clients:
        client_phone = client.get("phone", "").strip()
        # Также нормализуем телефон из CSV для сравнения
        normalized_client_phone = normalize_phone(client_phone)
        if normalized_client_phone == normalized_phone:
            return True
    return False


def process_campaign_database(xls_path: str) -> dict:
    """
    Парсит XLS-базу, фильтрует по всем правилам и подготавливает списки.
    Возвращает словарь со статистикой и списками контактов.
    """
    if not os.path.exists(xls_path):
        raise FileNotFoundError(f"Файл базы клиентов не найден: {xls_path}")
        
    namespaces = {
        'ss': 'urn:schemas-microsoft-com:office:spreadsheet'
    }
    
    tree = ET.parse(xls_path)
    root = tree.getroot()
    ws = root.find('.//ss:Worksheet', namespaces)
    if ws is None:
        raise ValueError("В Excel-файле не найден лист Worksheet!")
        
    rows = ws.findall('.//ss:Row', namespaces)
    if not rows:
        raise ValueError("В Excel-листе нет строк!")
        
    # Заголовок
    header = []
    cells = rows[0].findall('ss:Cell', namespaces)
    for cell in cells:
        data = cell.find('ss:Data', namespaces)
        header.append(data.text if data is not None else "")
        
    stats = {
        'total_rows': len(rows) - 1,
        'skipped_empty': 0,
        'filtered_no_mailing': [],
        'filtered_blocked': [],
        'filtered_male': [],
        'filtered_out_of_town': [],
        'filtered_no_phone': [],
        'valid_contacts': []
    }
    
    for r_idx, row in enumerate(rows[1:], start=1):
        cells = row.findall('ss:Cell', namespaces)
        row_data = []
        for cell in cells:
            data = cell.find('ss:Data', namespaces)
            row_data.append(data.text if data is not None else "")
            
        while len(row_data) < len(header):
            row_data.append("")
            
        fio = row_data[1] if len(row_data) > 1 else ""
        info = row_data[4] if len(row_data) > 4 else ""
        phones_raw = row_data[5] if len(row_data) > 5 else ""
        balance_raw = row_data[6] if len(row_data) > 6 else ""
        
        fio_clean = fio.strip() if fio else ""
        
        if not fio_clean and not phones_raw:
            stats['skipped_empty'] += 1
            continue
            
        # Объединяем всю строку для поиска ключевых слов
        full_row_text = " ".join([str(x) for x in row_data]).lower()
        
        # 1. Валидация телефонов
        phones = clean_phone(phones_raw)
        if not phones:
            stats['filtered_no_phone'].append({
                'row': r_idx, 'fio': fio_clean, 'raw_phones': phones_raw
            })
            continue
            
        # 2. Фильтрация "нет рассылке"
        if "нет рассылке" in full_row_text or "нет рассылки" in full_row_text or "нет рассылк" in full_row_text:
            stats['filtered_no_mailing'].append({
                'row': r_idx, 'fio': fio_clean, 'phones': phones
            })
            continue
            
        # 3. Фильтрация "блок"
        if "блок" in full_row_text:
            stats['filtered_blocked'].append({
                'row': r_idx, 'fio': fio_clean, 'phones': phones
            })
            continue
            
        # 4. Фильтрация мужчин
        male_flag, reason = is_male(fio_clean)
        if male_flag:
            stats['filtered_male'].append({
                'row': r_idx, 'fio': fio_clean, 'phones': phones, 'reason': reason
            })
            continue
            
        # 5. Фильтрация иногородних
        if is_out_of_town(full_row_text):
            stats['filtered_out_of_town'].append({
                'row': r_idx, 'fio': fio_clean, 'phones': phones, 'text': full_row_text
            })
            continue
            
        # 6. Если прошел все проверки — добавляем в валидные
        personal_msg = generate_personal_message(fio_clean, balance_raw)
        
        stats['valid_contacts'].append({
            'row': r_idx,
            'fio': fio_clean,
            'phones': phones,
            'balance_raw': balance_raw,
            'personal_message': personal_msg
        })
        
    return stats