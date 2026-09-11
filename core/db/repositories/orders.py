import json
import logging
import re
from datetime import datetime
from typing import Optional, List, Dict, Any
from core.db.base import DatabaseConnection
from core.phone_utils import normalize_phone, get_phone_variants

logger = logging.getLogger(__name__)


class OrdersRepository:
    """Репозиторий для управления заказами корзины и заявок."""

    def __init__(self, db: DatabaseConnection, clients_repo=None, bookings_repo=None, cosmetics_repo=None):
        self.db = db
        self.clients_repo = clients_repo
        self.bookings_repo = bookings_repo
        self.cosmetics_repo = cosmetics_repo

    def set_repositories(self, clients_repo, bookings_repo, cosmetics_repo):
        self.clients_repo = clients_repo
        self.bookings_repo = bookings_repo
        self.cosmetics_repo = cosmetics_repo

    @staticmethod
    def format_booking_notes(address: str = "", descr: str = "", service_name: str = "") -> str:
        """Формирует читаемую, структурированную заметку без дубликатов."""
        address = (address or "").strip()
        descr = (descr or "").strip()
        service_name = (service_name or "").strip()

        descr = re.sub(r"\(Время/Детали:[^)]*\)", "", descr).strip()
        descr = re.sub(r"Время/Детали:[^|.]*", "", descr).strip()
        descr = re.sub(r"Время записи:[^|.]*", "", descr).strip()
        descr = descr.strip(" |.")

        def _extract_address_candidate(text: str) -> str:
            text = text.strip()
            if not text:
                return ""
            if "|" in text:
                text = text.split("|")[0].strip()
            cleaned = re.sub(r"\([^)]*\)", lambda m: m.group(0).replace(".", "§DOT§"), text)
            cleaned = re.sub(r"\b(ул|пр|просп|д|кв|пер|бул|стр|корп|г)\.", r"\1§DOT§", cleaned, flags=re.IGNORECASE)
            parts = cleaned.split(".")
            return parts[0].replace("§DOT§", ".").strip()

        clean_addr = address
        if "Услуга:" in clean_addr:
            clean_addr = clean_addr.split("Услуга:")[0].strip()
        if "Время записи:" in clean_addr:
            clean_addr = clean_addr.split("Время записи:")[0].strip()
        clean_addr = clean_addr.strip(" |.")

        if not clean_addr and descr:
            m = re.search(r"(?:Адрес/Способ получения|Способ получения|Адрес доставки|Доставка):\s*([^|\n]+)", descr, flags=re.IGNORECASE)
            if m:
                clean_addr = _extract_address_candidate(m.group(1))
            elif any(w in descr.lower() for w in ("самовывоз", "в кабинете", "строителей")):
                m2 = re.search(r"(?:🏢\s*)?([^\n|]*(?:самовывоз|строителей|в кабинете)[^\n|]*)", descr, flags=re.IGNORECASE)
                if m2:
                    clean_addr = _extract_address_candidate(m2.group(1))
            elif any(w in descr.lower() for w in ("доставк", "ул.", "пр.", "д.", "кв.", "пер.", "бул.")):
                m2 = re.search(r"(?:🚚\s*)?([^\n|]*(?:доставк|ул\.|пр\.|д\.|кв\.)[^\n|]*)", descr, flags=re.IGNORECASE)
                if m2:
                    clean_addr = _extract_address_candidate(m2.group(1))

        notes_parts = []
        if clean_addr:
            clean_addr_pure = re.sub(r"^[🏢🚚\s]+", "", clean_addr).strip()
            # Для процедур и услуг в кабинете устанавливаем "Кабинет: пр. Строителей, 8"
            is_proc = any(w in (service_name or "").lower() for w in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "урок", "стрижк", "массаж", "прием", "prx", "биоре", "уход"))
            if is_proc:
                formatted_addr = "🏢 Кабинет: пр. Строителей, 8"
            elif clean_addr.startswith("🏢") or clean_addr.startswith("🚚"):
                formatted_addr = clean_addr
            elif any(w in clean_addr_pure.lower() for w in ("кабинет", "строителей", "в кабинете")):
                formatted_addr = f"🏢 {clean_addr_pure}"
            elif "самовывоз" in clean_addr_pure.lower():
                formatted_addr = f"🏢 {clean_addr_pure}"
            elif any(w in clean_addr_pure.lower() for w in ("доставк", "ул.", "пр.", "д.", "кв.", "пер.", "бул.")) or (re.search(r"\d+[-/]\d+", clean_addr_pure) and not re.search(r"^\d{1,2}[-:]\d{2}$", clean_addr_pure)):
                if "яндекс" in clean_addr_pure.lower():
                    clean_addr_without_brackets = re.sub(r"^(?:🚚\s*)?(?:яндекс\s+доставка|доставка\s+яндекс|доставка)\s*[:\-]?\s*", "", clean_addr_pure, flags=re.IGNORECASE).strip()
                    clean_addr_without_brackets = re.sub(r"\s*\([^)]*яндекс[^)]*\)", "", clean_addr_without_brackets, flags=re.IGNORECASE).strip()
                    formatted_addr = f"🚚 Яндекс Доставка: {clean_addr_without_brackets}"
                elif "сдэк" in clean_addr_pure.lower() or "cdek" in clean_addr_pure.lower():
                    clean_addr_without_brackets = re.sub(r"^(?:🚚\s*)?(?:сдэк|доставка\s+сдэк)\s*[:\-]?\s*", "", clean_addr_pure, flags=re.IGNORECASE).strip()
                    clean_addr_without_brackets = re.sub(r"\s*\([^)]*(?:сдэк|cdek)[^)]*\)", "", clean_addr_without_brackets, flags=re.IGNORECASE).strip()
                    formatted_addr = f"🚚 СДЭК: {clean_addr_without_brackets}"
                else:
                    addr_prefix = "" if clean_addr_pure.lower().startswith("доставк") else "🚚 Доставка: "
                    formatted_addr = f"{addr_prefix}{clean_addr_pure}"
            else:
                formatted_addr = clean_addr_pure
            notes_parts.append(formatted_addr)

        clean_descr = descr
        clean_descr = re.sub(r"\(Время/Детали:[^)]*\)", "", clean_descr).strip()
        clean_descr = re.sub(r"Время/Детали:[^|.]*", "", clean_descr).strip()
        clean_descr = re.sub(r"Время записи:[^|.]*", "", clean_descr).strip()

        if clean_addr:
            pattern_addr = re.escape(clean_addr)
            clean_descr = re.sub(pattern_addr, "", clean_descr, flags=re.IGNORECASE)
            clean_addr_pure = re.sub(r"^[🏢🚚\s]+", "", clean_addr).strip()
            if clean_addr_pure:
                clean_descr = re.sub(re.escape(clean_addr_pure), "", clean_descr, flags=re.IGNORECASE)

        clean_descr = re.sub(r"(?:Адрес/Способ получения|Способ получения|Адрес доставки|Доставка):\s*", "", clean_descr, flags=re.IGNORECASE)
        if service_name:
            clean_descr = re.sub(re.escape(service_name), "", clean_descr, flags=re.IGNORECASE)
        clean_descr = re.sub(r"(?:Товар|Услуга|Косметика|Выбранный курс):\s*", "", clean_descr, flags=re.IGNORECASE)
        
        if clean_addr:
            clean_descr = clean_descr.replace("🏢", "").replace("🚚", "")

        clean_descr = re.sub(r"^[ |.,;:\-]+", "", clean_descr)
        clean_descr = re.sub(r"[ |.,;:\-]+$", "", clean_descr).strip()

        if clean_descr:
            sub_parts = [p.strip(" |.,;:-") for p in clean_descr.split("|") if p.strip(" |.,;:-")]
            seen_sub = set()
            unique_subs = []
            for sp in sub_parts:
                sp_clean = re.sub(r"^[ |.,;:\-]+", "", sp)
                sp_clean = re.sub(r"[ |.,;:\-]+$", "", sp_clean).strip()
                if sp_clean and sp_clean.lower() not in seen_sub:
                    seen_sub.add(sp_clean.lower())
                    unique_subs.append(sp_clean)

            for us in unique_subs:
                d_low = us.lower()
                a_low = clean_addr.lower()
                s_low = service_name.lower()
                
                # Игнорируем остаточные обрывки дат и времени (например: "на 20", "на 29", "в 14:00", "на субботу")
                if re.match(r"^(?:на|в|к|до)?\s*\d{1,2}(?::\d{2})?$", d_low, re.IGNORECASE):
                    continue
                if re.match(r"^(?:на|в|к)?\s*(?:понедельник|вторник|сред[ау]|четверг|пятниц[ау]|суббот[ау]|воскресень[ея]|сегодня|завтра|\d{1,2}\s*(?:янв|фев|мар|апр|ма[яе]|июн|июл|авг|сен|окт|ноя|дек)[а-я]*)", d_low, re.IGNORECASE):
                    continue
                if d_low in ("на", "в", "к", "до", "запись", "заявка", "услуга", "товар", "консультация"):
                    continue

                if (
                    d_low != a_low and
                    d_low != s_low and
                    (not a_low or d_low not in a_low) and
                    (not s_low or d_low not in s_low) and
                    us not in notes_parts
                ):
                    notes_parts.append(us)

        if not notes_parts:
            # Если реального адреса или осмысленной заметки нет — оставляем пустую строку или чистый адрес
            if clean_addr and not re.match(r"^(?:на|в|к)?\s*\d+", clean_addr, re.I):
                return clean_addr
            return ""

        return " | ".join(notes_parts)

    def _sync_order_to_booking(self, order: dict, tenant_id: int = 1):
        """Автоматическая синхронизация заказа со списком бронирований/записей."""
        try:
            business_type = order.get("business_type", "direct")
            name = (order.get("name") or order.get("client_name") or "Клиент").strip()
            phone = (order.get("phone") or "").strip()
            if not phone:
                return

            client_id = None
            if self.clients_repo:
                client_id = self.clients_repo.add_client(name=name, phone=phone, source=f"bot_{business_type}", tenant_id=tenant_id)

            address = (order.get("address") or "").strip()
            descr = (order.get("descr") or "").strip()
            status_raw = order.get("status", "")
            raw_products = order.get("products") or []
            if isinstance(raw_products, str):
                try:
                    products = json.loads(raw_products)
                except Exception:
                    products = [raw_products]
            elif isinstance(raw_products, list):
                products = raw_products
            else:
                products = []

            service_name = ""
            raw_service = str(order.get("service") or "").strip()
            if raw_service and not raw_service.startswith("(") and not raw_service.startswith("Время/Детали:"):
                service_name = raw_service
            elif products:
                prod_names = []
                for p in products:
                    if isinstance(p, dict):
                        p_name = p.get("name") or p.get("title") or p.get("product_name") or ""
                        if p_name:
                            prod_names.append(p_name)
                    elif isinstance(p, str) and p.strip():
                        prod_names.append(p.strip())
                if prod_names:
                    service_name = ", ".join(prod_names)

            if not service_name or service_name.startswith("(") or service_name.startswith("Время/Детали:"):
                if "Услуга:" in address:
                    parts = address.split("Услуга:")
                    if len(parts) > 1:
                        service_name = parts[1].split("|")[0].strip()
                elif "Пробный урок" in address or "пробный" in status_raw.lower():
                    service_name = "Пробный урок"
                elif descr and "Выбранный курс:" in descr:
                    service_name = descr.split("Выбранный курс:")[1].strip()
                elif descr and "Товар:" in descr:
                    service_name = descr.split("Товар:")[1].split(".")[0].strip()
                elif descr and "Косметика:" in descr:
                    service_name = descr.split("Косметика:")[1].split(".")[0].strip()
                elif descr and not descr.startswith("(") and not descr.startswith("Время/Детали:") and not descr.startswith("Новая запись"):
                    service_name = descr.split(".")[0].strip()
                else:
                    service_name = "Запись / Консультация"

            today_str = datetime.now().strftime("%Y-%m-%d")
            try:
                from core.utils import resolve_date_from_trial_time
                parsed_date = (
                    resolve_date_from_trial_time(order.get("booking_time") or "") or
                    resolve_date_from_trial_time(address) or
                    resolve_date_from_trial_time(descr)
                )
            except Exception:
                parsed_date = None
            booking_date = parsed_date or today_str

            booking_time = "12:00"
            time_match = (
                re.search(r"(\d{1,2}:\d{2})", order.get("booking_time") or "") or
                re.search(r"(\d{1,2}:\d{2})", descr) or
                re.search(r"(\d{1,2}:\d{2})", address)
            )
            if time_match:
                booking_time = time_match.group(1)

            st_low = status_raw.lower()
            if any(s in st_low for s in ("cancelled", "отменен", "отменено", "отменена")):
                status = "cancelled"
            elif any(s in st_low for s in ("отправлено в crm", "урок создан", "подтверждена", "подтверждено", "confirmed")):
                status = "confirmed"
            else:
                status = "new"

            cleaned_srv = re.sub(r"^(?:заказ(?:\s+(?:крема|товара|косметики|продукции))?|покупка(?:\s+(?:крема|товара|косметики))?|оформление(?:\s+заказа)?)\s*[:\-]?\s*", "", service_name, flags=re.IGNORECASE).strip()
            if cleaned_srv:
                service_name = cleaned_srv

            notes = self.format_booking_notes(address=address, descr=descr, service_name=service_name)
            norm_p = normalize_phone(phone)
            p_core = norm_p[-10:] if len(norm_p) >= 10 else norm_p

            order_amount = order.get("amount") or order.get("price") or 0.0
            if not order_amount:
                b_type = order.get("business_type") or "gladkaya"
                try:
                    from core.utils import estimate_service_price
                    order_amount = estimate_service_price(service_name, business_type=b_type)
                except Exception:
                    order_amount = 0.0
            order_amount = float(order_amount or 0.0)

            with self.db.connect() as conn:
                # 1. Сначала ищем активную запись клиента на ту же дату
                if p_core:
                    existing = conn.execute(
                        """
                        SELECT id, service_name, notes, amount, booking_date, status 
                        FROM bookings 
                        WHERE client_phone LIKE ? 
                          AND booking_date = ?
                          AND status NOT IN ('cancelled', 'completed', 'отменен', 'отменено', 'отменена', 'проведено', 'выполнен', 'выполнено')
                        ORDER BY id DESC
                        """,
                        (f"%{p_core}%", booking_date)
                    ).fetchone()
                else:
                    existing = conn.execute(
                        """
                        SELECT id, service_name, notes, amount, booking_date, status 
                        FROM bookings 
                        WHERE client_name LIKE ? 
                          AND booking_date = ?
                          AND status NOT IN ('cancelled', 'completed', 'отменен', 'отменено', 'отменена', 'проведено', 'выполнен', 'выполнено')
                        ORDER BY id DESC
                        """,
                        (f"%{name}%", booking_date)
                    ).fetchone()

                # 2. Если на эту дату нет, но у клиента есть другая АКТИВНАЯ запись (сценарий переноса записи на другую дату)
                if not existing:
                    if p_core:
                        existing = conn.execute(
                            """
                            SELECT id, service_name, notes, amount, booking_date, status 
                            FROM bookings 
                            WHERE client_phone LIKE ? 
                              AND status NOT IN ('cancelled', 'completed', 'отменен', 'отменено', 'отменена', 'проведено', 'выполнен', 'выполнено')
                            ORDER BY id DESC
                            """,
                            (f"%{p_core}%",)
                        ).fetchone()
                    else:
                        existing = conn.execute(
                            """
                            SELECT id, service_name, notes, amount, booking_date, status 
                            FROM bookings 
                            WHERE client_name LIKE ? 
                              AND status NOT IN ('cancelled', 'completed', 'отменен', 'отменено', 'отменена', 'проведено', 'выполнен', 'выполнено')
                            ORDER BY id DESC
                            """,
                            (f"%{name}%",)
                        ).fetchone()

                if existing:
                    existing_srv = str(existing["service_name"] or "").strip()
                    existing_notes = str(existing["notes"] or "").strip()

                    is_existing_proc = any(kw in existing_srv.lower() for kw in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "урок", "стрижк", "массаж", "прием"))
                    is_new_cosmetic = any(kw in service_name.lower() for kw in ("крем", "сыворотк", "лосьон", "флюид", "шампунь", "бальзам", "маск", "aiva", "celimax", "sesderma", "ute", "myrica", "virgin", "товар", "уход"))
                    
                    if is_existing_proc and is_new_cosmetic:
                        # 1. Извлекаем чистую базовую процедуру из existing_srv или service_name
                        base_proc = existing_srv
                        for sep in (" + Товар:", " + товар:", " + крем", " + сыворотк", " + косметика", " + уход", " + "):
                            if sep in base_proc:
                                base_proc = base_proc.split(sep)[0].strip()
                        if not base_proc or not any(kw in base_proc.lower() for kw in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "урок", "стрижк", "массаж", "прием")):
                            if " + " in service_name:
                                cand_proc = service_name.split(" + ")[0].strip()
                                if any(kw in cand_proc.lower() for kw in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "урок", "стрижк", "массаж", "прием")):
                                    base_proc = cand_proc
                        if not base_proc:
                            base_proc = "Процедура"

                        # 2. Извлекаем чистое название косметического средства
                        pure_product = service_name
                        if " + Товар:" in pure_product:
                            pure_product = pure_product.split(" + Товар:")[1].strip()
                        elif " + товар:" in pure_product:
                            pure_product = pure_product.split(" + товар:")[1].strip()
                        elif " + " in pure_product:
                            parts = pure_product.split(" + ")
                            # Берем часть, где содержится косметика
                            cosm_parts = [p.strip() for p in parts if any(kw in p.lower() for kw in ("крем", "сыворотк", "лосьон", "флюид", "шампунь", "бальзам", "маск", "aiva", "celimax", "sesderma", "ute", "myrica", "virgin"))]
                            if cosm_parts:
                                pure_product = cosm_parts[-1]
                            else:
                                pure_product = parts[-1].strip()

                        pure_product = re.sub(r"^(?:Товар|Услуга|Косметика|Выдача товара)\s*[:\-]?\s*", "", pure_product, flags=re.IGNORECASE).strip()
                        # Удаляем возможное дублирование названия процедуры внутри товара
                        if base_proc and base_proc.lower() in pure_product.lower():
                            pure_product = re.sub(re.escape(base_proc), "", pure_product, flags=re.IGNORECASE).strip(" +:-")

                        merged_service = f"{base_proc} + Товар: {pure_product}" if pure_product else base_proc

                        # 3. Формируем чистую заметку
                        base_address = "🏢 Кабинет: пр. Строителей, 8"
                        if "🏢" in existing_notes or "Кабинет" in existing_notes or "Строителей" in existing_notes:
                            addr_cand = existing_notes.split("|")[0].strip()
                            if addr_cand:
                                base_address = addr_cand
                        elif clean_addr:
                            base_address = clean_addr

                        merged_notes = f"{base_address} | Выдача товара: {pure_product}" if pure_product else base_address

                        conn.execute(
                            """
                            UPDATE bookings 
                            SET service_name = ?, booking_date = ?, booking_time = ?, status = ?, notes = ?, client_name = ?, client_phone = ?,
                                amount = CASE WHEN (amount IS NULL OR amount = 0) AND ? > 0 THEN ? ELSE amount END
                            WHERE id = ?
                            """,
                            (merged_service, booking_date, booking_time, status, merged_notes, name, phone, order_amount, order_amount, existing["id"])
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE bookings 
                            SET service_name = ?, booking_date = ?, booking_time = ?, status = ?, notes = ?, client_name = ?, client_phone = ?,
                                amount = CASE WHEN (amount IS NULL OR amount = 0) AND ? > 0 THEN ? ELSE amount END
                            WHERE id = ?
                            """,
                            (service_name, booking_date, booking_time, status, notes, name, phone, order_amount, order_amount, existing["id"])
                        )
                    conn.commit()
                else:
                    if self.bookings_repo:
                        self.bookings_repo.add_booking(
                            client_name=name,
                            client_phone=phone,
                            service_name=service_name,
                            booking_date=booking_date,
                            booking_time=booking_time,
                            client_id=client_id,
                            status=status,
                            notes=notes,
                            tenant_id=tenant_id,
                            amount=order_amount
                        )
        except Exception as e:
            logger.error(f"[OrdersRepository] Error syncing order to booking: {e}")

    def _sync_order_to_cosmetic_purchase(self, order: dict, tenant_id: int = 1):
        """Автоматическая синхронизация заказа косметики с циклами напоминаний."""
        try:
            name = (order.get("name") or order.get("client_name") or "Клиент").strip()
            phone = (order.get("phone") or "").strip()
            if not phone:
                return

            products = order.get("products", [])
            descr = order.get("descr", "") or ""
            address = order.get("address", "") or ""

            detected_items = []
            if isinstance(products, list):
                for p in products:
                    if isinstance(p, dict):
                        p_name = p.get("name") or p.get("title") or p.get("product_name") or ""
                        if p_name:
                            detected_items.append(p_name)
                    elif isinstance(p, str) and p.strip():
                        detected_items.append(p.strip())

            if not detected_items and order.get("service"):
                serv = str(order.get("service")).strip()
                if serv and not serv.startswith("(") and not serv.startswith("Время/Детали:"):
                    detected_items.append(serv)

            if not detected_items:
                combined_text = f"{descr} {address}".lower()
                cosmetic_keywords = ("крем", "сыворотк", "лосьон", "флюид", "пилинг", "шампунь", "бальзам", "маск", "aiva", "celimax", "sesderma", "ute", "myrica", "virgin", "уход")
                if any(kw in combined_text for kw in cosmetic_keywords):
                    clean_descr = descr.split(".")[0].strip() if descr else "Уходовое средство"
                    detected_items.append(clean_descr)

            if detected_items and self.cosmetics_repo:
                today_str = datetime.now().strftime("%Y-%m-%d")
                for item in detected_items:
                    prod_type = "hair" if any(w in item.lower() for w in ("шампун", "бальзам", "волос", "ute", "myrica")) else "cream"
                    self.cosmetics_repo.add_cosmetic_purchase(
                        client_name=name,
                        client_phone=phone,
                        product_name=item,
                        product_type=prod_type,
                        purchase_date=today_str,
                        lifecycle_days=45,
                        tenant_id=tenant_id
                    )
        except Exception as e:
            logger.error(f"[OrdersRepository] Error syncing order to cosmetic purchase: {e}")

    def add_or_update_order(self, order: dict, tenant_id: int = 1, session_order_id: Optional[int] = None) -> tuple[int, bool]:
        """
        Добавляет новый заказ или обновляет существующий заказ для текущей сессии диалога.
        Предотвращает создание дубликатов заявок при повторных/уточняющих репликах в рамках одного диалога.
        Возвращает (order_id, is_new).
        """
        phone = order.get("phone", "")
        norm_p = normalize_phone(phone) if phone else ""
        p_core = norm_p[-10:] if len(norm_p) >= 10 else norm_p
        
        name = (order.get("name") or order.get("client_name") or "").strip()
        new_products = order.get("products", [])
        if isinstance(new_products, str):
            new_products = [new_products]
        new_descr = order.get("descr", "") or ""
        new_address = order.get("address", "") or ""
        
        with self.db.connect() as conn:
            existing = None
            if session_order_id:
                existing = conn.execute(
                    """
                    SELECT id, name, phone, address, products_json, descr, status
                    FROM orders 
                    WHERE id = ? AND (tenant_id = ? OR tenant_id IS NULL)
                    """,
                    (session_order_id, tenant_id)
                ).fetchone()

            if not existing and p_core:
                existing = conn.execute(
                    """
                    SELECT id, name, phone, address, products_json, descr, status
                    FROM orders 
                    WHERE phone LIKE ? 
                      AND (status IS NULL OR status = '' OR status NOT IN ('cancelled', 'completed', 'отменен', 'отменено', 'проведено'))
                      AND (tenant_id = ? OR tenant_id IS NULL)
                    ORDER BY id DESC LIMIT 1
                    """,
                    (f"%{p_core}%", tenant_id)
                ).fetchone()

            if existing:
                order_id = existing["id"]
                # Объединяем продукты и описание, если пришли новые уточняющие данные
                old_prods = json.loads(existing["products_json"]) if existing["products_json"] else []
                merged_prods = list(old_prods) if isinstance(old_prods, list) else [str(old_prods)]
                for np in new_products:
                    if np and np not in merged_prods:
                        # Если новый продукт содержит более детальное описание, заменяем общее
                        replaced = False
                        for idx, op in enumerate(merged_prods):
                            if isinstance(op, str) and isinstance(np, str) and (op.lower() in np.lower() or np.lower() in op.lower()):
                                merged_prods[idx] = np if len(np) >= len(op) else op
                                replaced = True
                                break
                        if not replaced:
                            merged_prods.append(np)

                final_address = new_address or existing["address"]
                final_descr = new_descr or existing["descr"]
                
                conn.execute(
                    """
                    UPDATE orders
                    SET name = ?, phone = ?, address = ?, products_json = ?, descr = ?
                    WHERE id = ?
                    """,
                    (
                        name or existing["name"],
                        phone or existing["phone"],
                        final_address,
                        json.dumps(merged_prods, ensure_ascii=False),
                        final_descr,
                        order_id
                    )
                )
                conn.commit()
                self._sync_order_to_booking(order, tenant_id=tenant_id)
                self._sync_order_to_cosmetic_purchase(order, tenant_id=tenant_id)
                return order_id, False
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO orders (business_type, name, phone, address, products_json, descr, status, tenant_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order.get("business_type", ""),
                        order.get("name", ""),
                        order.get("phone", ""),
                        order.get("address", ""),
                        json.dumps(new_products, ensure_ascii=False),
                        order.get("descr", ""),
                        order.get("status", "new"),
                        tenant_id,
                        order.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    )
                )
                conn.commit()
                last_id = cursor.lastrowid
                self._sync_order_to_booking(order, tenant_id=tenant_id)
                self._sync_order_to_cosmetic_purchase(order, tenant_id=tenant_id)
                return last_id, True

    def add_order(self, order: dict, tenant_id: int = 1) -> int:
        """Добавляет заказ (или обновляет существующий активный для устранения дублей) и синхронизирует."""
        order_id, _ = self.add_or_update_order(order, tenant_id)
        return order_id

    def get_all_orders(self, tenant_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Возвращает все заказы."""
        try:
            with self.db.connect() as conn:
                if tenant_id is not None:
                    rows = conn.execute("SELECT * FROM orders WHERE tenant_id = ? ORDER BY id DESC", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
                orders = []
                for row in rows:
                    orders.append({
                        "id": row["id"],
                        "tenant_id": row["tenant_id"] if "tenant_id" in row.keys() else 1,
                        "business_type": row["business_type"],
                        "name": row["name"],
                        "phone": row["phone"],
                        "address": row["address"],
                        "products": json.loads(row["products_json"]) if row["products_json"] else [],
                        "descr": row["descr"],
                        "status": row["status"],
                        "amount": row["amount"] if "amount" in row.keys() else 0.0,
                        "source": row["source"] if "source" in row.keys() else "ai_assistant",
                        "created_at": row["created_at"] if "created_at" in row.keys() else None
                    })
                return orders
        except Exception as e:
            logger.error(f"[OrdersRepository] get_all_orders failed: {e}")
            return []

    def clear_orders(self):
        """Очищает таблицу заказов и сбрасывает счетчик ID."""
        with self.db.connect() as conn:
            conn.execute("DELETE FROM orders")
            conn.execute("INSERT OR REPLACE INTO sqlite_sequence (name, seq) VALUES ('orders', 1000)")
            conn.commit()

    def delete_order(self, order_id: int) -> bool:
        """Удаляет заказ по ID."""
        with self.db.connect() as conn:
            cur = conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
            conn.commit()
            return cur.rowcount > 0

    def delete_orders_by_phone(self, phone: str):
        """Удаляет все заказы клиента по номеру телефона."""
        variants = list(get_phone_variants(phone))
        if not variants:
            variants = [str(phone).strip()]
        with self.db.connect() as conn:
            placeholders = ",".join("?" for _ in variants)
            conn.execute(f"DELETE FROM orders WHERE phone IN ({placeholders})", tuple(variants))
            conn.commit()
