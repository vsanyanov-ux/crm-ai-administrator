import sqlite3
import json
import os
import redis
import logging
import ydb
import time
import re
from datetime import datetime
from typing import Optional, Dict, Any, List

logger = logging.getLogger(__name__)

# Чтение конфигурации из переменных окружения
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./crm.db")
REDIS_URL = os.getenv("REDIS_URL", "")


class SQLiteStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        except Exception:
            pass
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    full_name TEXT,
                    phone TEXT,
                    salon_address TEXT,
                    role TEXT DEFAULT 'master',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    messages_json TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Схема миграций для добавления колонок
            try:
                conn.execute("ALTER TABLE sessions ADD COLUMN session_state_json TEXT")
            except sqlite3.OperationalError:
                pass

            try:
                conn.execute("ALTER TABLE bookings ADD COLUMN reminder_sent_24h INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass

            try:
                conn.execute("ALTER TABLE bookings ADD COLUMN amount REAL DEFAULT 0.0")
            except sqlite3.OperationalError:
                pass

            try:
                conn.execute("ALTER TABLE bookings ADD COLUMN source TEXT DEFAULT 'ai_assistant'")
            except sqlite3.OperationalError:
                pass

            try:
                conn.execute("ALTER TABLE orders ADD COLUMN amount REAL DEFAULT 0.0")
            except sqlite3.OperationalError:
                pass

            try:
                conn.execute("ALTER TABLE orders ADD COLUMN source TEXT DEFAULT 'ai_assistant'")
            except sqlite3.OperationalError:
                pass

            for table in ("sessions", "orders", "clients", "bookings", "cosmetic_purchases"):
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id INTEGER DEFAULT 1")
                except sqlite3.OperationalError:
                    pass

            conn.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    business_type TEXT,
                    name TEXT,
                    phone TEXT,
                    address TEXT,
                    products_json TEXT,
                    descr TEXT,
                    status TEXT,
                    amount REAL DEFAULT 0.0,
                    source TEXT DEFAULT 'ai_assistant',
                    tenant_id INTEGER DEFAULT 1
                )
            """)
            conn.execute("INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('orders', 1000)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    phone TEXT UNIQUE,
                    balance TEXT,
                    source TEXT DEFAULT 'direct',
                    tenant_id INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS bookings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    client_name TEXT,
                    client_phone TEXT,
                    service_name TEXT,
                    booking_date TEXT,
                    booking_time TEXT,
                    status TEXT DEFAULT 'new',
                    notes TEXT,
                    amount REAL DEFAULT 0.0,
                    source TEXT DEFAULT 'ai_assistant',
                    reminder_sent_24h INTEGER DEFAULT 0,
                    tenant_id INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS cosmetic_purchases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    client_name TEXT,
                    client_phone TEXT,
                    product_name TEXT,
                    product_type TEXT DEFAULT 'cream',
                    purchase_date TEXT,
                    lifecycle_days INTEGER DEFAULT 45,
                    reminder_date TEXT,
                    reminder_sent INTEGER DEFAULT 0,
                    reminder_sent_at TIMESTAMP,
                    status TEXT DEFAULT 'active',
                    notes TEXT,
                    tenant_id INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS dialog_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    client_phone TEXT,
                    role TEXT,
                    text TEXT,
                    channel TEXT DEFAULT 'unknown',
                    business_type TEXT DEFAULT 'general',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_dialog_logs_session ON dialog_logs(session_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_dialog_logs_phone ON dialog_logs(client_phone)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_dialog_logs_created_at ON dialog_logs(created_at)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS journey_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    previous_stage TEXT,
                    business_type TEXT DEFAULT 'gladkaya',
                    client_phone TEXT,
                    turn_count INTEGER DEFAULT 1,
                    tenant_id INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_journey_events_session ON journey_events(session_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_journey_events_stage ON journey_events(stage)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_journey_events_created_at ON journey_events(created_at)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS call_bridge_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    caller_phone TEXT NOT NULL,
                    raw_phone TEXT,
                    provider TEXT DEFAULT 'generic',
                    call_type TEXT DEFAULT 'missed',
                    status TEXT DEFAULT 'pending',
                    channel_used TEXT,
                    message_sent TEXT,
                    business_type TEXT DEFAULT 'gladkaya',
                    tenant_id INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_call_bridge_phone ON call_bridge_events(caller_phone)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_call_bridge_created ON call_bridge_events(created_at)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS call_bridge_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    business_type TEXT UNIQUE NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    preferred_channel TEXT DEFAULT 'whatsapp_first',
                    sms_provider TEXT DEFAULT 'mock',
                    sms_api_key TEXT DEFAULT '',
                    message_template TEXT DEFAULT 'Здравствуйте! Не успела ответить на звонок — сейчас на процедуре. Наш ИИ-администратор на связи 24/7, готов ответить на любые вопросы и записать вас онлайн: {link}',
                    telegram_bot_username TEXT DEFAULT 'GladkayaBeautyBot',
                    whatsapp_phone TEXT DEFAULT '',
                    rate_limit_minutes INTEGER DEFAULT 15,
                    tenant_id INTEGER DEFAULT 1,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Создаем системного администратора по умолчанию при первом запуске
            user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if user_count == 0:
                from core.security import hash_password, CRM_PASSWORD
                default_hash = hash_password(CRM_PASSWORD or "gladkaya2026")
                conn.execute(
                    "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                    ("gladkaya", default_hash, "Татьяна Гладкая", "admin")
                )

            conn.commit()

    def get_session_messages(self, session_id: str) -> list:
        try:
            with self._get_conn() as conn:
                row = conn.execute("SELECT messages_json FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
                if row:
                    return json.loads(row["messages_json"])
                return []
        except Exception:
            return []

    def save_session_messages(self, session_id: str, messages: list):
        with self._get_conn() as conn:
            # Получаем или создаем сессию для сохранения сообщений, сохраняя при этом session_state_json
            row = conn.execute("SELECT session_state_json FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            state_val = row["session_state_json"] if row else None
            
            conn.execute(
                "INSERT OR REPLACE INTO sessions (session_id, messages_json, session_state_json, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, json.dumps(messages, ensure_ascii=False), state_val, datetime.now().isoformat())
            )
            conn.commit()

    def get_session_state(self, session_id: str) -> dict:
        try:
            with self._get_conn() as conn:
                row = conn.execute("SELECT session_state_json FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
                if row and row["session_state_json"]:
                    return json.loads(row["session_state_json"])
                return {}
        except Exception:
            return {}

    def save_session_state(self, session_id: str, state: dict):
        with self._get_conn() as conn:
            row = conn.execute("SELECT messages_json FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            messages_val = row["messages_json"] if row else json.dumps([])
            
            conn.execute(
                "INSERT OR REPLACE INTO sessions (session_id, messages_json, session_state_json, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, messages_val, json.dumps(state, ensure_ascii=False), datetime.now().isoformat())
            )
            conn.commit()

    def log_dialog_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        """Намертво и безопасно сохраняет реплику диалога в несгораемый архив dialog_logs."""
        if not text or not str(text).strip():
            return
        try:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO dialog_logs (session_id, client_phone, role, text, channel, business_type, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        client_phone or "",
                        role,
                        str(text).strip(),
                        channel or "",
                        business_type or "",
                        datetime.now().isoformat()
                    )
                )
                conn.commit()
        except Exception as e:
            logger.error(f"[SQLiteStore] Ошибка логирования в dialog_logs: {e}")

    def get_dialog_logs(self, session_id: str = None, client_phone: str = None, limit: int = 100) -> list:
        """Возвращает историю реплик из несгораемого архива."""
        try:
            with self._get_conn() as conn:
                if session_id:
                    rows = conn.execute("SELECT * FROM dialog_logs WHERE session_id = ? ORDER BY id ASC LIMIT ?", (session_id, limit)).fetchall()
                elif client_phone:
                    rows = conn.execute("SELECT * FROM dialog_logs WHERE client_phone = ? ORDER BY id ASC LIMIT ?", (client_phone, limit)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM dialog_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"[SQLiteStore] Ошибка чтения dialog_logs: {e}")
            return []

    def append_session_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        self.log_dialog_message(session_id=session_id, role=role, text=text, client_phone=client_phone, channel=channel, business_type=business_type)
        messages = self.get_session_messages(session_id)
        messages.append({"role": role, "text": text})
        # Храним последние 15 сообщений для контекста ИИ (будет оптимизировано через токеновое окно)
        messages = messages[-15:]
        self.save_session_messages(session_id, messages)

    def clear_session(self, session_id: str):
        with self._get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            conn.commit()

    def clear_session_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        target = normalize_phone(phone)
        if not target:
            target = phone.strip()
        if not target:
            return
        core_digits = target[1:] if len(target) == 11 else target
        with self._get_conn() as conn:
            rows = conn.execute("SELECT session_id, session_state_json FROM sessions").fetchall()
            sids_to_del = []
            for row in rows:
                sid = row["session_id"]
                state_json = row["session_state_json"] or ""
                if (target in sid) or (core_digits and len(core_digits) >= 7 and core_digits in sid) or (target in state_json):
                    sids_to_del.append(sid)
            for sid in sids_to_del:
                conn.execute("DELETE FROM sessions WHERE session_id = ?", (sid,))
            conn.commit()

    def create_user(self, username: str, password_hash: str, full_name: str = "", phone: str = "", salon_address: str = "", role: str = "master") -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (username, password_hash, full_name, phone, salon_address, role)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (username.strip(), password_hash, full_name.strip(), phone.strip(), salon_address.strip(), role)
            )
            conn.commit()
            return cursor.lastrowid

    def get_user_by_username(self, username: str) -> dict:
        try:
            with self._get_conn() as conn:
                row = conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def get_user_by_id(self, user_id: int) -> dict:
        try:
            with self._get_conn() as conn:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def get_all_users(self) -> list:
        try:
            with self._get_conn() as conn:
                rows = conn.execute("SELECT id, username, full_name, phone, salon_address, role, created_at FROM users ORDER BY id ASC").fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

    def get_all_sessions(self, tenant_id: int = None) -> dict:
        try:
            with self._get_conn() as conn:
                if tenant_id is not None:
                    rows = conn.execute("SELECT session_id, messages_json FROM sessions WHERE tenant_id = ?", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT session_id, messages_json FROM sessions").fetchall()
                return {row["session_id"]: json.loads(row["messages_json"]) for row in rows}
        except Exception:
            return {}

    def get_all_orders(self, tenant_id: int = None) -> list:
        try:
            with self._get_conn() as conn:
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
                        "status": row["status"]
                    })
                return orders
        except Exception:
            return []

    @staticmethod
    def format_booking_notes(address: str = "", descr: str = "", service_name: str = "") -> str:
        """
        Формирует читаемую, структурированную и очищенную от дублирования заметку для бронирования / записи.
        Исключает повторы адреса ('Самовывоз', 'ул. Курчатова'), дублирование названия услуги и лишние технические теги.
        """
        address = (address or "").strip()
        descr = (descr or "").strip()
        service_name = (service_name or "").strip()

        # 1. Первичная очистка descr от системных тегов времени и деталей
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
            res = parts[0].replace("§DOT§", ".").strip()
            return res

        clean_addr = address
        if "Услуга:" in clean_addr:
            clean_addr = clean_addr.split("Услуга:")[0].strip()
        if "Время записи:" in clean_addr:
            clean_addr = clean_addr.split("Время записи:")[0].strip()
        clean_addr = clean_addr.strip(" |.")

        # Если явного address нет, пробуем извлечь его из descr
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
            if clean_addr.startswith("🏢") or clean_addr.startswith("🚚"):
                formatted_addr = clean_addr
            elif any(w in clean_addr_pure.lower() for w in ("самовывоз", "в кабинете", "строителей")):
                formatted_addr = f"🏢 {clean_addr_pure}"
            elif any(w in clean_addr_pure.lower() for w in ("доставк", "ул.", "пр.", "д.", "кв.", "пер.", "бул.")) or re.search(r"\d+[-/]\d+", clean_addr_pure):
                addr_prefix = "" if clean_addr_pure.lower().startswith("доставк") else "🚚 Доставка: "
                formatted_addr = f"{addr_prefix}{clean_addr_pure}"
            else:
                formatted_addr = clean_addr_pure
            notes_parts.append(formatted_addr)

        clean_descr = descr
        clean_descr = re.sub(r"\(Время/Детали:[^)]*\)", "", clean_descr).strip()
        clean_descr = re.sub(r"Время/Детали:[^|.]*", "", clean_descr).strip()
        clean_descr = re.sub(r"Время записи:[^|.]*", "", clean_descr).strip()

        # Удаляем упоминание адреса из descr, чтобы исключить дублирование
        if clean_addr:
            pattern_addr = re.escape(clean_addr)
            clean_descr = re.sub(pattern_addr, "", clean_descr, flags=re.IGNORECASE)
            clean_addr_pure = re.sub(r"^[🏢🚚\s]+", "", clean_addr).strip()
            if clean_addr_pure:
                clean_descr = re.sub(re.escape(clean_addr_pure), "", clean_descr, flags=re.IGNORECASE)

        # Удаляем технические префиксы
        clean_descr = re.sub(r"(?:Адрес/Способ получения|Способ получения|Адрес доставки|Доставка):\s*", "", clean_descr, flags=re.IGNORECASE)
        
        # Удаляем service_name или префиксы услуг/товаров
        if service_name:
            clean_descr = re.sub(re.escape(service_name), "", clean_descr, flags=re.IGNORECASE)
        clean_descr = re.sub(r"(?:Товар|Услуга|Косметика|Выбранный курс):\s*", "", clean_descr, flags=re.IGNORECASE)
        
        # Удаляем оставшиеся эмодзи зданий/машинок если адрес уже был извлечен
        if clean_addr:
            clean_descr = clean_descr.replace("🏢", "").replace("🚚", "")

        # Удаляем оставшиеся висящие точки, пайпы, запятые, двоеточия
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
                if (
                    d_low != a_low and
                    d_low != s_low and
                    (not a_low or d_low not in a_low) and
                    (not s_low or d_low not in s_low) and
                    us not in notes_parts
                ):
                    notes_parts.append(us)

        if not notes_parts:
            return descr or address

        return " | ".join(notes_parts)

    def _sync_order_to_booking(self, order: dict, tenant_id: int = 1):
        try:
            business_type = order.get("business_type", "direct")
            name = (order.get("name") or order.get("client_name") or "Клиент").strip()
            phone = (order.get("phone") or "").strip()
            if not phone:
                return

            client_id = self.add_client(name=name, phone=phone, source=f"bot_{business_type}", tenant_id=tenant_id)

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

            # 1. Извлечение наименования услуги/товара (service_name)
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

            # 2. Определение даты и времени
            today_str = datetime.now().strftime("%Y-%m-%d")
            from core.utils import resolve_date_from_trial_time
            parsed_date = (
                resolve_date_from_trial_time(order.get("booking_time") or "") or
                resolve_date_from_trial_time(address) or
                resolve_date_from_trial_time(descr)
            )
            booking_date = parsed_date or today_str

            booking_time = "12:00"
            time_match = (
                re.search(r"(\d{1,2}:\d{2})", order.get("booking_time") or "") or
                re.search(r"(\d{1,2}:\d{2})", descr) or
                re.search(r"(\d{1,2}:\d{2})", address)
            )
            if time_match:
                booking_time = time_match.group(1)

            # 3. Статус
            if any(s in status_raw.lower() for s in ("cancelled", "отменен", "отменено", "отменена")):
                status = "cancelled"
            elif any(s in status_raw for s in ("Отправлено в CRM", "Урок создан", "Подтверждена")):
                status = "confirmed"
            else:
                status = "new"

            # 4. Формирование читаемых заметок (notes)
            notes = self.format_booking_notes(address=address, descr=descr, service_name=service_name)

            from services.order_service import normalize_phone
            from core.utils import estimate_service_price
            norm_p = normalize_phone(phone)
            p_core = norm_p[-10:] if len(norm_p) >= 10 else norm_p

            order_amount = order.get("amount") or order.get("price") or 0.0
            if not order_amount:
                b_type = order.get("business_type") or "gladkaya"
                order_amount = estimate_service_price(service_name, business_type=b_type)
            order_amount = float(order_amount or 0.0)

            with self._get_conn() as conn:
                existing = conn.execute(
                    "SELECT id FROM bookings WHERE (client_phone LIKE ? OR client_name LIKE ?) AND booking_date = ? ORDER BY id DESC",
                    (f"%{p_core}%", name, booking_date)
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE bookings 
                        SET service_name = ?, booking_time = ?, status = ?, notes = ?, client_name = ?, client_phone = ?,
                            amount = CASE WHEN (amount IS NULL OR amount = 0) AND ? > 0 THEN ? ELSE amount END
                        WHERE id = ?
                        """,
                        (service_name, booking_time, status, notes, name, phone, order_amount, order_amount, existing["id"])
                    )
                    conn.commit()
                else:
                    self.add_booking(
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
            logger.error(f"Error syncing order to booking: {e}")

    def add_order(self, order: dict, tenant_id: int = 1) -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO orders (business_type, name, phone, address, products_json, descr, status, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order.get("business_type", ""),
                    order.get("name", ""),
                    order.get("phone", ""),
                    order.get("address", ""),
                    json.dumps(order.get("products", []), ensure_ascii=False),
                    order.get("descr", ""),
                    order.get("status", ""),
                    tenant_id
                )
            )
            conn.commit()
            last_id = cursor.lastrowid

        self._sync_order_to_booking(order, tenant_id=tenant_id)
        self._sync_order_to_cosmetic_purchase(order, tenant_id=tenant_id)
        return last_id

    def add_client(self, name: str, phone: str, balance: str = "0.00", source: str = "direct", tenant_id: int = 1) -> int:
        if phone:
            clean = "".join(c for c in str(phone) if c.isdigit())
            if len(clean) == 11 and clean.startswith("8"):
                clean = "7" + clean[1:]
            phone = clean if clean else phone.lstrip("+")
        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO clients (name, phone, balance, source, tenant_id)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(phone) DO UPDATE SET
                    name=excluded.name,
                    balance=excluded.balance,
                    source=excluded.source,
                    tenant_id=excluded.tenant_id
                """,
                (name, phone, balance, source, tenant_id)
            )
            conn.commit()
            return cursor.lastrowid


    def get_client_by_phone(self, phone: str, tenant_id: int = None) -> dict:
        try:
            with self._get_conn() as conn:
                clean = "".join(c for c in str(phone) if c.isdigit())
                phone_variants = (phone, clean, f"+{clean}" if clean else phone)
                if tenant_id is not None:
                    row = conn.execute(
                        "SELECT * FROM clients WHERE (phone = ? OR phone = ? OR phone = ?) AND tenant_id = ?",
                        (*phone_variants, tenant_id)
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM clients WHERE phone = ? OR phone = ? OR phone = ?",
                        phone_variants
                    ).fetchone()
                if row:
                    return dict(row)
                return None
        except Exception:
            return None


    def get_all_clients(self, tenant_id: int = None) -> list:
        try:
            with self._get_conn() as conn:
                if tenant_id is not None:
                    rows = conn.execute("SELECT * FROM clients WHERE tenant_id = ? ORDER BY id ASC", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM clients ORDER BY id ASC").fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

    def add_booking(self, client_name: str, client_phone: str, service_name: str, booking_date: str, booking_time: str, client_id: int = None, status: str = "new", notes: str = "", tenant_id: int = 1, amount: float = 0.0, source: str = "ai_assistant") -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO bookings (client_id, client_name, client_phone, service_name, booking_date, booking_time, status, notes, tenant_id, amount, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (client_id, client_name, client_phone, service_name, booking_date, booking_time, status, notes, tenant_id, float(amount or 0.0), source or "ai_assistant")
            )
            conn.commit()
            return cursor.lastrowid

    def get_all_bookings(self, tenant_id: int = None) -> list:
        try:
            with self._get_conn() as conn:
                if tenant_id is not None:
                    rows = conn.execute("SELECT * FROM bookings WHERE tenant_id = ? ORDER BY booking_date DESC, booking_time ASC, id DESC", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM bookings ORDER BY booking_date DESC, booking_time ASC, id DESC").fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

    def update_booking_status(self, booking_id: int, status: str, amount: float = None) -> bool:
        try:
            with self._get_conn() as conn:
                if amount is not None:
                    conn.execute("UPDATE bookings SET status = ?, amount = ? WHERE id = ?", (status, float(amount), booking_id))
                else:
                    row = conn.execute("SELECT service_name, amount FROM bookings WHERE id = ?", (booking_id,)).fetchone()
                    if row and (row["amount"] is None or float(row["amount"]) == 0.0) and str(status).lower() in ("completed", "confirmed", "оплачено", "проведено", "завершен"):
                        from core.utils import estimate_service_price
                        auto_amount = estimate_service_price(row["service_name"] or "")
                        if auto_amount > 0:
                            conn.execute("UPDATE bookings SET status = ?, amount = ? WHERE id = ?", (status, auto_amount, booking_id))
                        else:
                            conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))
                    else:
                        conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating booking status: {e}")
            return False

    def update_booking_amount(self, booking_id: int, amount: float) -> bool:
        try:
            with self._get_conn() as conn:
                conn.execute("UPDATE bookings SET amount = ? WHERE id = ?", (float(amount or 0.0), booking_id))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating booking amount: {e}")
            return False

    def get_roi_analytics(self, month: str = None, tenant_id: int = None) -> dict:
        """
        Возвращает детальную аналитику воронки, выручки и атрибуции за указанный месяц (формат 'YYYY-MM').
        Если месяц не указан, берется текущий месяц.
        """
        if not month:
            month = datetime.now().strftime("%Y-%m")

        try:
            with self._get_conn() as conn:
                # 1. Записи за выбранный месяц (по дате записи или дате создания)
                query_bookings = """
                    SELECT * FROM bookings 
                    WHERE (booking_date LIKE ? OR created_at LIKE ?)
                """
                params = [f"{month}%", f"{month}%"]
                if tenant_id is not None:
                    query_bookings += " AND tenant_id = ?"
                    params.append(tenant_id)
                query_bookings += " ORDER BY booking_date DESC, id DESC"

                all_bookings = [dict(r) for r in conn.execute(query_bookings, params).fetchall()]

                # 2. Сессии (диалоги) за месяц
                query_sessions = "SELECT COUNT(*) as count FROM sessions WHERE updated_at LIKE ?"
                session_params = [f"{month}%"]
                if tenant_id is not None:
                    query_sessions += " AND tenant_id = ?"
                    session_params.append(tenant_id)
                session_row = conn.execute(query_sessions, session_params).fetchone()
                total_sessions = session_row["count"] if session_row else 0

                # 3. Клиенты, созданные в этом месяце
                query_clients = "SELECT * FROM clients WHERE created_at LIKE ?"
                client_params = [f"{month}%"]
                if tenant_id is not None:
                    query_clients += " AND tenant_id = ?"
                    client_params.append(tenant_id)
                month_clients = [dict(r) for r in conn.execute(query_clients, client_params).fetchall()]

                # 4. Заказы (orders) за месяц
                query_orders = "SELECT * FROM orders WHERE 1=1"
                order_params = []
                if tenant_id is not None:
                    query_orders += " AND tenant_id = ?"
                    order_params.append(tenant_id)
                all_orders = [dict(r) for r in conn.execute(query_orders, order_params).fetchall()]
                
                # Фильтрация и подсчет конверсий
                completed_bookings = [b for b in all_bookings if str(b.get("status", "")).lower() in ("completed", "confirmed", "оплачено", "завершен")]
                gross_revenue = sum(float(b.get("amount") or 0.0) for b in completed_bookings)
                
                # Также учитываем завершенные заказы
                completed_orders = [o for o in all_orders if str(o.get("status", "")).lower() in ("completed", "paid", "готово", "доставлен")]
                gross_revenue += sum(float(o.get("amount") or 0.0) for o in completed_orders)

                completed_count = len(completed_bookings) + len(completed_orders)
                total_bookings_count = len(all_bookings) + len(all_orders)
                
                aov = round(gross_revenue / completed_count, 2) if completed_count > 0 else 0.0

                return {
                    "month": month,
                    "total_sessions": total_sessions,
                    "total_clients": len(month_clients),
                    "total_bookings": total_bookings_count,
                    "completed_bookings_count": completed_count,
                    "gross_revenue": gross_revenue,
                    "average_order_value": aov,
                    "bookings": all_bookings,
                    "new_clients": month_clients
                }
        except Exception as e:
            logger.error(f"SQLiteStore: get_roi_analytics failed: {e}")
            return {
                "month": month,
                "total_sessions": 0,
                "total_clients": 0,
                "total_bookings": 0,
                "completed_bookings_count": 0,
                "gross_revenue": 0.0,
                "average_order_value": 0.0,
                "bookings": [],
                "new_clients": []
            }

    def record_journey_event(
        self,
        session_id: str,
        stage: str,
        previous_stage: str = None,
        business_type: str = "gladkaya",
        client_phone: str = "",
        turn_count: int = 1,
        tenant_id: int = 1
    ) -> bool:
        """Сохраняет событие смены этапа Customer Journey в базу данных."""
        try:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO journey_events (session_id, stage, previous_stage, business_type, client_phone, turn_count, tenant_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        stage,
                        previous_stage or "",
                        business_type or "gladkaya",
                        client_phone or "",
                        turn_count,
                        tenant_id,
                        datetime.now().isoformat()
                    )
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"SQLiteStore: record_journey_event failed: {e}")
            return False

    def get_journey_analytics(self, month: str = None, tenant_id: int = None, business_type: str = None) -> dict:
        """
        Рассчитывает детализированную конверсию Customer Journey по этапам
        (ветка процедур vs ветка косметики) и выявляет узкие места (drop-offs).
        """
        if not month:
            month = datetime.now().strftime("%Y-%m")

        try:
            with self._get_conn() as conn:
                # 1. Считываем все события за указанный месяц
                query = "SELECT * FROM journey_events WHERE created_at LIKE ?"
                params = [f"{month}%"]
                if tenant_id is not None:
                    query += " AND tenant_id = ?"
                    params.append(tenant_id)
                if business_type:
                    query += " AND business_type = ?"
                    params.append(business_type)
                query += " ORDER BY created_at ASC"

                events = [dict(r) for r in conn.execute(query, params).fetchall()]

                # Группируем максимальный пройденный этап по каждой уникальной сессии
                session_stages = {}
                session_phones = {}
                for ev in events:
                    s_id = ev["session_id"]
                    session_stages.setdefault(s_id, set()).add(ev["stage"])
                    if ev.get("client_phone"):
                        session_phones[s_id] = ev["client_phone"]

                total_sessions_count = len(session_stages)
                
                # Если в таблице journey_events мало данных (только внедрили), считываем также из sessions
                if total_sessions_count == 0:
                    sess_rows = conn.execute("SELECT session_id, session_state_json FROM sessions WHERE updated_at LIKE ?", (f"{month}%",)).fetchall()
                    for r in sess_rows:
                        s_id = r["session_id"]
                        state_val = json.loads(r["session_state_json"]) if r["session_state_json"] else {}
                        st = state_val.get("journey_stage", "GREETING")
                        session_stages.setdefault(s_id, set()).add(st)
                        total_sessions_count = len(session_stages)

                def count_reached(stage_name: str) -> int:
                    return sum(1 for st_set in session_stages.values() if stage_name in st_set)

                # Ветка А: Процедуры
                services_steps = [
                    {"id": "GREETING", "name": "1. Первое касание", "count": total_sessions_count},
                    {"id": "NEEDS_DISCOVERY", "name": "2. Квалификация", "count": max(count_reached("NEEDS_DISCOVERY"), count_reached("SERVICE_SELECTION"), count_reached("SLOT_SELECTION"), count_reached("CONTACT_COLLECTION"), count_reached("BOOKING_CONFIRMED"))},
                    {"id": "SERVICE_SELECTION", "name": "3. Подбор услуги", "count": max(count_reached("SERVICE_SELECTION"), count_reached("SLOT_SELECTION"), count_reached("CONTACT_COLLECTION"), count_reached("BOOKING_CONFIRMED"))},
                    {"id": "SLOT_SELECTION", "name": "4. Выбор слота", "count": max(count_reached("SLOT_SELECTION"), count_reached("CONTACT_COLLECTION"), count_reached("BOOKING_CONFIRMED"))},
                    {"id": "CONTACT_COLLECTION", "name": "5. Сбор контактов", "count": max(count_reached("CONTACT_COLLECTION"), count_reached("BOOKING_CONFIRMED"))},
                    {"id": "BOOKING_CONFIRMED", "name": "6. Запись в CRM", "count": count_reached("BOOKING_CONFIRMED")}
                ]

                # Ветка Б: Косметика и домашний уход
                cosmetics_steps = [
                    {"id": "GREETING", "name": "1. Первое касание", "count": total_sessions_count},
                    {"id": "NEEDS_DISCOVERY", "name": "2. Квалификация", "count": max(count_reached("NEEDS_DISCOVERY"), count_reached("PRODUCT_CONSULTATION"), count_reached("PRODUCT_OFFER"), count_reached("DELIVERY_AND_CONTACTS"), count_reached("ORDER_CONFIRMED"))},
                    {"id": "PRODUCT_CONSULTATION", "name": "3. Диагностика кожи", "count": max(count_reached("PRODUCT_CONSULTATION"), count_reached("PRODUCT_OFFER"), count_reached("DELIVERY_AND_CONTACTS"), count_reached("ORDER_CONFIRMED"))},
                    {"id": "PRODUCT_OFFER", "name": "4. Подбор крема", "count": max(count_reached("PRODUCT_OFFER"), count_reached("DELIVERY_AND_CONTACTS"), count_reached("ORDER_CONFIRMED"))},
                    {"id": "DELIVERY_AND_CONTACTS", "name": "5. Доставка и телефон", "count": max(count_reached("DELIVERY_AND_CONTACTS"), count_reached("ORDER_CONFIRMED"))},
                    {"id": "ORDER_CONFIRMED", "name": "6. Оформлен заказ", "count": count_reached("ORDER_CONFIRMED")}
                ]

                # Вычисляем конверсии между шагами и отвалы
                def calculate_funnel_metrics(steps: list) -> list:
                    for i, step in enumerate(steps):
                        prev_cnt = steps[i - 1]["count"] if i > 0 else step["count"]
                        step["conversion_from_prev"] = round((step["count"] / prev_cnt * 100.0), 1) if prev_cnt > 0 else 0.0
                        step["drop_off_count"] = max(0, prev_cnt - step["count"]) if i > 0 else 0
                        step["drop_off_rate"] = round((step["drop_off_count"] / prev_cnt * 100.0), 1) if prev_cnt > 0 and i > 0 else 0.0
                    return steps

                services_steps = calculate_funnel_metrics(services_steps)
                cosmetics_steps = calculate_funnel_metrics(cosmetics_steps)

                # Поиск главного узкого места (Top Drop-off)
                all_dropoffs = []
                for s in services_steps[1:]:
                    all_dropoffs.append({"branch": "Процедуры", "step": s["name"], "rate": s["drop_off_rate"], "count": s["drop_off_count"]})
                for s in cosmetics_steps[1:]:
                    all_dropoffs.append({"branch": "Косметика", "step": s["name"], "rate": s["drop_off_rate"], "count": s["drop_off_count"]})
                all_dropoffs.sort(key=lambda x: (x["count"], x["rate"]), reverse=True)
                top_dropoff = all_dropoffs[0] if all_dropoffs and all_dropoffs[0]["count"] > 0 else None

                # Разделение выручки (Процедуры vs Косметика)
                query_bookings = "SELECT amount, service_name, status FROM bookings WHERE (booking_date LIKE ? OR created_at LIKE ?)"
                b_rows = conn.execute(query_bookings, [f"{month}%", f"{month}%"]).fetchall()
                rev_services = sum(float(r["amount"] or 0.0) for r in b_rows if str(r["status"]).lower() in ("completed", "confirmed", "оплачено", "завершен"))

                query_orders = "SELECT amount, descr, status FROM orders WHERE 1=1"
                o_rows = conn.execute(query_orders).fetchall()
                rev_cosmetics = sum(float(r["amount"] or 0.0) for r in o_rows if str(r["status"]).lower() in ("completed", "paid", "готово", "доставлен"))

                return {
                    "month": month,
                    "total_sessions": total_sessions_count,
                    "services_funnel": services_steps,
                    "cosmetics_funnel": cosmetics_steps,
                    "top_dropoff": top_dropoff,
                    "revenue_split": {
                        "services": rev_services,
                        "cosmetics": rev_cosmetics,
                        "total": rev_services + rev_cosmetics
                    },
                    "handovers_count": count_reached("HUMAN_HANDOVER"),
                    "recent_events": events[-15:] if events else []
                }
        except Exception as e:
            logger.error(f"SQLiteStore: get_journey_analytics failed: {e}")
            return {
                "month": month,
                "total_sessions": 0,
                "services_funnel": [],
                "cosmetics_funnel": [],
                "top_dropoff": None,
                "revenue_split": {"services": 0.0, "cosmetics": 0.0, "total": 0.0},
                "handovers_count": 0,
                "recent_events": []
            }
        try:
            with self._get_conn() as conn:
                col = "reminder_sent_24h"
                conn.execute(f"UPDATE bookings SET {col} = 1 WHERE id = ?", (booking_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error marking booking reminder sent: {e}")
            return False

    def delete_booking(self, booking_id: int) -> bool:
        try:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
                conn.commit()
                return True
        except Exception:
            return False

    def delete_client(self, client_id: int) -> bool:
        try:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
                conn.commit()
                return True
        except Exception:
            return False

    def update_client(self, client_id: int, name: str = None, phone: str = None, balance: str = None, source: str = None) -> bool:
        try:
            with self._get_conn() as conn:
                updates = []
                params = []
                if name is not None:
                    updates.append("name = ?")
                    params.append(name)
                if phone is not None:
                    updates.append("phone = ?")
                    params.append(phone)
                if balance is not None:
                    updates.append("balance = ?")
                    params.append(balance)
                if source is not None:
                    updates.append("source = ?")
                    params.append(source)
                if not updates:
                    return True
                params.append(client_id)
                conn.execute(f"UPDATE clients SET {', '.join(updates)} WHERE id = ?", params)

                booking_updates = []
                b_params = []
                if name is not None:
                    booking_updates.append("client_name = ?")
                    b_params.append(name)
                if phone is not None:
                    booking_updates.append("client_phone = ?")
                    b_params.append(phone)
                if booking_updates:
                    b_params.append(client_id)
                    conn.execute(f"UPDATE bookings SET {', '.join(booking_updates)} WHERE client_id = ?", b_params)

                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating client {client_id}: {e}")
            return False

    def clear_orders(self):
        with self._get_conn() as conn:
            conn.execute("DELETE FROM orders")
            conn.execute("INSERT OR REPLACE INTO sqlite_sequence (name, seq) VALUES ('orders', 1000)")
            conn.commit()

    def delete_orders_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        norm = normalize_phone(phone)
        variants = [phone]
        if norm:
            variants.extend([
                norm,
                f"+{norm}",
                f"8{norm[1:]}" if len(norm) > 1 else norm,
                norm[1:] if len(norm) > 1 else norm
            ])
        variants = list(set(variants))
        with self._get_conn() as conn:
            placeholders = ",".join("?" for _ in variants)
            conn.execute(f"DELETE FROM orders WHERE phone IN ({placeholders})", tuple(variants))
            conn.commit()

    def _sync_order_to_cosmetic_purchase(self, order: dict, tenant_id: int = 1):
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

            if detected_items:
                today_str = datetime.now().strftime("%Y-%m-%d")
                for item in detected_items:
                    prod_type = "hair" if any(w in item.lower() for w in ("шампун", "бальзам", "волос", "ute", "myrica")) else "cream"
                    self.add_cosmetic_purchase(
                        client_name=name,
                        client_phone=phone,
                        product_name=item,
                        product_type=prod_type,
                        purchase_date=today_str,
                        lifecycle_days=45,
                        tenant_id=tenant_id
                    )
        except Exception as e:
            logger.error(f"Error syncing order to cosmetic purchase: {e}")

    def add_cosmetic_purchase(
        self,
        client_name: str,
        client_phone: str,
        product_name: str,
        product_type: str = "cream",
        purchase_date: str = None,
        lifecycle_days: int = 45,
        client_id: int = None,
        notes: str = "",
        tenant_id: int = 1
    ) -> int:
        from datetime import datetime, timedelta
        if not purchase_date:
            purchase_date = datetime.now().strftime("%Y-%m-%d")
        
        try:
            p_dt = datetime.strptime(purchase_date.strip(), "%Y-%m-%d")
        except ValueError:
            p_dt = datetime.now()
            purchase_date = p_dt.strftime("%Y-%m-%d")

        reminder_date = (p_dt + timedelta(days=lifecycle_days)).strftime("%Y-%m-%d")

        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO cosmetic_purchases 
                (client_id, client_name, client_phone, product_name, product_type, purchase_date, lifecycle_days, reminder_date, notes, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (client_id, client_name, client_phone, product_name, product_type, purchase_date, lifecycle_days, reminder_date, notes, tenant_id)
            )
            conn.commit()
            return cursor.lastrowid

    def get_due_cosmetic_purchases(self, target_date: str = None, tenant_id: int = None) -> list:
        if not target_date:
            from datetime import datetime
            target_date = datetime.now().strftime("%Y-%m-%d")

        try:
            with self._get_conn() as conn:
                if tenant_id is not None:
                    rows = conn.execute(
                        """
                        SELECT * FROM cosmetic_purchases 
                        WHERE reminder_date <= ? AND reminder_sent = 0 AND status = 'active' AND tenant_id = ?
                        ORDER BY reminder_date ASC, id ASC
                        """,
                        (target_date, tenant_id)
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT * FROM cosmetic_purchases 
                        WHERE reminder_date <= ? AND reminder_sent = 0 AND status = 'active'
                        ORDER BY reminder_date ASC, id ASC
                        """,
                        (target_date,)
                    ).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error fetching due cosmetic purchases: {e}")
            return []

    def mark_cosmetic_reminder_sent(self, purchase_id: int) -> bool:
        from datetime import datetime
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with self._get_conn() as conn:
                conn.execute(
                    "UPDATE cosmetic_purchases SET reminder_sent = 1, reminder_sent_at = ? WHERE id = ?",
                    (now_ts, purchase_id)
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error marking cosmetic reminder sent: {e}")
            return False

    def get_all_cosmetic_purchases(self, client_phone: str = None, tenant_id: int = None) -> list:
        try:
            with self._get_conn() as conn:
                query = "SELECT * FROM cosmetic_purchases"
                params = []
                clauses = []
                if client_phone:
                    from core.phone_utils import normalize_phone
                    norm = normalize_phone(client_phone)
                    p_core = norm[-10:] if len(norm) >= 10 else norm
                    clauses.append("client_phone LIKE ?")
                    params.append(f"%{p_core}%")
                if tenant_id is not None:
                    clauses.append("tenant_id = ?")
                    params.append(tenant_id)

                if clauses:
                    query += " WHERE " + " AND ".join(clauses)
                query += " ORDER BY purchase_date DESC, id DESC"

                rows = conn.execute(query, params).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error fetching all cosmetic purchases: {e}")
            return []

    def delete_cosmetic_purchase(self, purchase_id: int) -> bool:
        try:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM cosmetic_purchases WHERE id = ?", (purchase_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error deleting cosmetic purchase: {e}")
            return False

    # --------------------------------------------------------------------------
    # CALL-TO-CHAT BRIDGE (МОСТ ПЕРЕВОДА ЗВОНКОВ В ЧАТ)
    # --------------------------------------------------------------------------

    def get_call_bridge_settings(self, business_type: str = "gladkaya") -> dict:
        """Возвращает настройки моста звонков для бизнеса."""
        biz = (business_type or "gladkaya").lower().strip()
        default_settings = {
            "business_type": biz,
            "enabled": True,
            "preferred_channel": "whatsapp_first",
            "sms_provider": "mock",
            "sms_api_key": "",
            "message_template": "Здравствуйте! Не успела ответить на звонок — сейчас на процедуре. Наш ИИ-администратор на связи 24/7, готов ответить на любые вопросы и записать вас онлайн: {link}",
            "telegram_bot_username": "GladkayaBeautyBot" if biz == "gladkaya" else "AICyberSchoolBot",
            "whatsapp_phone": "79001312982" if biz == "gladkaya" else "",
            "rate_limit_minutes": 15
        }
        try:
            with self._get_conn() as conn:
                row = conn.execute("SELECT * FROM call_bridge_settings WHERE business_type = ?", (biz,)).fetchone()
                if row:
                    d = dict(row)
                    d["enabled"] = bool(d.get("enabled", 1))
                    return d
                else:
                    # Создаем дефолтную запись
                    conn.execute(
                        """
                        INSERT INTO call_bridge_settings (business_type, enabled, preferred_channel, sms_provider, sms_api_key, message_template, telegram_bot_username, whatsapp_phone, rate_limit_minutes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            biz,
                            1,
                            default_settings["preferred_channel"],
                            default_settings["sms_provider"],
                            default_settings["sms_api_key"],
                            default_settings["message_template"],
                            default_settings["telegram_bot_username"],
                            default_settings["whatsapp_phone"],
                            default_settings["rate_limit_minutes"]
                        )
                    )
                    conn.commit()
                    return default_settings
        except Exception as e:
            logger.error(f"Error fetching call bridge settings: {e}")
            return default_settings

    def update_call_bridge_settings(self, business_type: str, settings: dict) -> dict:
        """Обновляет настройки моста звонков."""
        biz = (business_type or "gladkaya").lower().strip()
        current = self.get_call_bridge_settings(biz)
        enabled = int(settings.get("enabled", current.get("enabled", True)))
        preferred_channel = settings.get("preferred_channel", current.get("preferred_channel", "whatsapp_first"))
        sms_provider = settings.get("sms_provider", current.get("sms_provider", "mock"))
        sms_api_key = settings.get("sms_api_key", current.get("sms_api_key", ""))
        message_template = settings.get("message_template", current.get("message_template", ""))
        telegram_bot_username = settings.get("telegram_bot_username", current.get("telegram_bot_username", ""))
        whatsapp_phone = settings.get("whatsapp_phone", current.get("whatsapp_phone", ""))
        rate_limit_minutes = int(settings.get("rate_limit_minutes", current.get("rate_limit_minutes", 15)))

        try:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO call_bridge_settings 
                        (business_type, enabled, preferred_channel, sms_provider, sms_api_key, message_template, telegram_bot_username, whatsapp_phone, rate_limit_minutes, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(business_type) DO UPDATE SET
                        enabled=excluded.enabled,
                        preferred_channel=excluded.preferred_channel,
                        sms_provider=excluded.sms_provider,
                        sms_api_key=excluded.sms_api_key,
                        message_template=excluded.message_template,
                        telegram_bot_username=excluded.telegram_bot_username,
                        whatsapp_phone=excluded.whatsapp_phone,
                        rate_limit_minutes=excluded.rate_limit_minutes,
                        updated_at=CURRENT_TIMESTAMP
                    """,
                    (biz, enabled, preferred_channel, sms_provider, sms_api_key, message_template, telegram_bot_username, whatsapp_phone, rate_limit_minutes)
                )
                conn.commit()
                return self.get_call_bridge_settings(biz)
        except Exception as e:
            logger.error(f"Error updating call bridge settings: {e}")
            return current

    def log_call_bridge_event(
        self,
        caller_phone: str,
        raw_phone: str = "",
        provider: str = "generic",
        call_type: str = "missed",
        status: str = "pending",
        channel_used: str = "",
        message_sent: str = "",
        business_type: str = "gladkaya",
        tenant_id: int = 1
    ) -> int:
        """Сохраняет событие перехвата звонка в журнал."""
        try:
            with self._get_conn() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO call_bridge_events 
                        (caller_phone, raw_phone, provider, call_type, status, channel_used, message_sent, business_type, tenant_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (caller_phone, raw_phone, provider, call_type, status, channel_used, message_sent, business_type, tenant_id)
                )
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            logger.error(f"Error logging call bridge event: {e}")
            return 0

    def get_recent_call_event_by_phone(self, caller_phone: str, minutes: int = 15, business_type: str = "gladkaya") -> Optional[dict]:
        """Проверяет, было ли недавнее событие по этому номеру (для защиты от дублей/спама)."""
        try:
            with self._get_conn() as conn:
                row = conn.execute(
                    """
                    SELECT * FROM call_bridge_events 
                    WHERE caller_phone = ? 
                      AND business_type = ?
                      AND created_at >= datetime('now', '-' || ? || ' minutes')
                    ORDER BY id DESC LIMIT 1
                    """,
                    (caller_phone, business_type, minutes)
                ).fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error checking recent call event: {e}")
            return None

    def get_call_bridge_events(self, business_type: str = "gladkaya", limit: int = 50) -> list:
        """Возвращает историю перехваченных звонков."""
        try:
            with self._get_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM call_bridge_events 
                    WHERE business_type = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (business_type, limit)
                ).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Error fetching call bridge events: {e}")
            return []

    def get_call_bridge_stats(self, business_type: str = "gladkaya") -> dict:
        """Возвращает агрегированную аналитику по конверсии звонков в чат."""
        try:
            with self._get_conn() as conn:
                total_calls = conn.execute("SELECT COUNT(*) FROM call_bridge_events WHERE business_type = ?", (business_type,)).fetchone()[0]
                converted_whatsapp = conn.execute("SELECT COUNT(*) FROM call_bridge_events WHERE business_type = ? AND channel_used LIKE '%whatsapp%' AND status = 'sent'", (business_type,)).fetchone()[0]
                converted_sms = conn.execute("SELECT COUNT(*) FROM call_bridge_events WHERE business_type = ? AND channel_used LIKE '%sms%' AND status = 'sent'", (business_type,)).fetchone()[0]
                rate_limited = conn.execute("SELECT COUNT(*) FROM call_bridge_events WHERE business_type = ? AND status = 'rate_limited'", (business_type,)).fetchone()[0]
                
                # Клиенты, которые записались после звонка (через source call_bridge)
                converted_bookings = conn.execute("SELECT COUNT(*) FROM bookings WHERE source IN ('call_bridge', 'missed_call')").fetchone()[0]

                return {
                    "total_calls": total_calls,
                    "converted_whatsapp": converted_whatsapp,
                    "converted_sms": converted_sms,
                    "rate_limited": rate_limited,
                    "converted_bookings": converted_bookings,
                    "conversion_rate_pct": round((converted_bookings / total_calls * 100), 1) if total_calls > 0 else 0.0
                }
        except Exception as e:
            logger.error(f"Error calculating call bridge stats: {e}")
            return {
                "total_calls": 0,
                "converted_whatsapp": 0,
                "converted_sms": 0,
                "rate_limited": 0,
                "converted_bookings": 0,
                "conversion_rate_pct": 0.0
            }


class YDBStore:
    def __init__(self, endpoint: str, database: str, token: str = None):
        self.endpoint = endpoint
        self.database = database
        self.token = token
        
        # Разрешаем учетные данные
        if self.token:
            credentials = ydb.credentials.AuthTokenCredentials(self.token)
        else:
            # Metadata Service (для Serverless Containers)
            try:
                credentials = ydb.iam.MetadataUrlCredentials()
            except Exception:
                credentials = ydb.construct_credentials_from_environ()
                
        driver_config = ydb.DriverConfig(
            endpoint=self.endpoint,
            database=self.database,
            credentials=credentials
        )
        self.driver = ydb.Driver(driver_config)
        self.pool = ydb.SessionPool(self.driver)
        logger.info("YDBStore: Драйвер инициализирован (подключение будет установлено лениво).")
        # self._init_db()

    def _init_db(self):
        def create_tables(session):
            try:
                session.execute_scheme("""
                    CREATE TABLE sessions (
                        session_id Utf8,
                        messages_json Utf8,
                        session_state_json Utf8,
                        updated_at Utf8,
                        PRIMARY KEY (session_id)
                    )
                """)
                logger.info("YDBStore: Таблица 'sessions' создана.")
            except ydb.SchemeError:
                pass
            
            try:
                session.execute_scheme("""
                    CREATE TABLE orders (
                        id Uint64,
                        business_type Utf8,
                        name Utf8,
                        phone Utf8,
                        address Utf8,
                        products_json Utf8,
                        descr Utf8,
                        status Utf8,
                        PRIMARY KEY (id)
                    )
                """)
                logger.info("YDBStore: Таблица 'orders' создана.")
            except ydb.SchemeError:
                pass

        try:
            self.pool.retry_operation_sync(create_tables)
        except Exception as e:
            logger.error(f"YDBStore: Ошибка при инициализации таблиц: {e}")

    def get_session_messages(self, session_id: str) -> list:
        query = """
            DECLARE $session_id AS Utf8;
            SELECT messages_json FROM sessions WHERE session_id = $session_id;
        """
        def callee(session):
            prepared = session.prepare(query)
            return session.transaction().execute(
                prepared,
                {"$session_id": session_id},
                commit_tx=True
            )
        try:
            result_sets = self.pool.retry_operation_sync(callee)
            if result_sets and result_sets[0].rows:
                val = result_sets[0].rows[0].messages_json
                if val:
                    return json.loads(val)
            return []
        except Exception as e:
            logger.error(f"YDBStore: get_session_messages failed: {e}")
            return []

    def save_session_messages(self, session_id: str, messages: list):
        # Получаем текущее состояние сессии, чтобы не стереть его при UPSERT в YDB
        current_state = self.get_session_state(session_id)
        current_state_json = json.dumps(current_state, ensure_ascii=False) if current_state else None
        
        query = """
            DECLARE $session_id AS Utf8;
            DECLARE $messages_json AS Utf8;
            DECLARE $session_state_json AS Utf8;
            DECLARE $updated_at AS Utf8;
            UPSERT INTO sessions (session_id, messages_json, session_state_json, updated_at)
            VALUES ($session_id, $messages_json, $session_state_json, $updated_at);
        """
        messages_json = json.dumps(messages, ensure_ascii=False)
        updated_at = datetime.now().isoformat()
        
        def callee(session):
            prepared = session.prepare(query)
            session.transaction().execute(
                prepared,
                {
                    "$session_id": session_id,
                    "$messages_json": messages_json,
                    "$session_state_json": current_state_json,
                    "$updated_at": updated_at
                },
                commit_tx=True
            )
        try:
            self.pool.retry_operation_sync(callee)
        except Exception as e:
            logger.error(f"YDBStore: save_session_messages failed: {e}")

    def get_session_state(self, session_id: str) -> dict:
        query = """
            DECLARE $session_id AS Utf8;
            SELECT session_state_json FROM sessions WHERE session_id = $session_id;
        """
        def callee(session):
            prepared = session.prepare(query)
            return session.transaction().execute(
                prepared,
                {"$session_id": session_id},
                commit_tx=True
            )
        try:
            result_sets = self.pool.retry_operation_sync(callee)
            if result_sets and result_sets[0].rows:
                val = result_sets[0].rows[0].session_state_json
                if val:
                    return json.loads(val)
            return {}
        except Exception as e:
            logger.error(f"YDBStore: get_session_state failed: {e}")
            return {}

    def save_session_state(self, session_id: str, state: dict):
        # Получаем текущую историю сообщений, чтобы не стереть её при UPSERT в YDB
        current_messages = self.get_session_messages(session_id)
        current_messages_json = json.dumps(current_messages, ensure_ascii=False) if current_messages else json.dumps([])
        
        query = """
            DECLARE $session_id AS Utf8;
            DECLARE $messages_json AS Utf8;
            DECLARE $session_state_json AS Utf8;
            DECLARE $updated_at AS Utf8;
            UPSERT INTO sessions (session_id, messages_json, session_state_json, updated_at)
            VALUES ($session_id, $messages_json, $session_state_json, $updated_at);
        """
        state_json = json.dumps(state, ensure_ascii=False)
        updated_at = datetime.now().isoformat()
        
        def callee(session):
            prepared = session.prepare(query)
            session.transaction().execute(
                prepared,
                {
                    "$session_id": session_id,
                    "$messages_json": current_messages_json,
                    "$session_state_json": state_json,
                    "$updated_at": updated_at
                },
                commit_tx=True
            )
        try:
            self.pool.retry_operation_sync(callee)
        except Exception as e:
            logger.error(f"YDBStore: save_session_state failed: {e}")

    def log_dialog_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        # SQLite или локальный лог-архив fallback
        pass

    def get_dialog_logs(self, session_id: str = None, client_phone: str = None, limit: int = 100) -> list:
        return []

    def append_session_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        self.log_dialog_message(session_id=session_id, role=role, text=text, client_phone=client_phone, channel=channel, business_type=business_type)
        messages = self.get_session_messages(session_id)
        messages.append({"role": role, "text": text})
        messages = messages[-15:]
        self.save_session_messages(session_id, messages)

    def clear_session(self, session_id: str):
        query = """
            DECLARE $session_id AS Utf8;
            DELETE FROM sessions WHERE session_id = $session_id;
        """
        def callee(session):
            prepared = session.prepare(query)
            session.transaction().execute(
                prepared,
                {"$session_id": session_id},
                commit_tx=True
            )
        try:
            self.pool.retry_operation_sync(callee)
        except Exception as e:
            logger.error(f"YDBStore: clear_session failed: {e}")

    def clear_session_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        target = normalize_phone(phone)
        if not target:
            return
        query = "SELECT session_id, session_state_json FROM sessions;"
        def callee(session):
            return session.transaction().execute(query, commit_tx=True)
        try:
            result_sets = self.pool.retry_operation_sync(callee)
            if result_sets and result_sets[0].rows:
                sids_to_delete = []
                for row in result_sets[0].rows:
                    state_json = row.session_state_json
                    if state_json:
                        try:
                            state = json.loads(state_json)
                            s_phone = state.get("phone")
                            if s_phone and normalize_phone(s_phone) == target:
                                sids_to_delete.append(row.session_id)
                        except Exception:
                            pass
                if sids_to_delete:
                    def delete_callee(session):
                        for sid in sids_to_delete:
                            del_query = "DECLARE $session_id AS Utf8; DELETE FROM sessions WHERE session_id = $session_id;"
                            session.transaction().execute(
                                del_query,
                                {"$session_id": sid},
                                commit_tx=True
                            )
                    self.pool.retry_operation_sync(delete_callee)
        except Exception as e:
            logger.error(f"YDBStore: clear_session_by_phone failed: {e}")

    def get_all_sessions(self) -> dict:
        query = """
            SELECT session_id, messages_json FROM sessions;
        """
        def callee(session):
            return session.transaction().execute(query, commit_tx=True)
        try:
            result_sets = self.pool.retry_operation_sync(callee)
            sessions = {}
            if result_sets and result_sets[0].rows:
                for row in result_sets[0].rows:
                    if row.messages_json:
                        sessions[row.session_id] = json.loads(row.messages_json)
                    else:
                        sessions[row.session_id] = []
            return sessions
        except Exception as e:
            logger.error(f"YDBStore: get_all_sessions failed: {e}")
            return {}

    def get_all_orders(self) -> list:
        query = """
            SELECT id, business_type, name, phone, address, products_json, descr, status FROM orders ORDER BY id DESC;
        """
        def callee(session):
            return session.transaction().execute(query, commit_tx=True)
        try:
            result_sets = self.pool.retry_operation_sync(callee)
            orders = []
            if result_sets and result_sets[0].rows:
                for row in result_sets[0].rows:
                    orders.append({
                        "id": row.id,
                        "business_type": row.business_type,
                        "name": row.name,
                        "phone": row.phone,
                        "address": row.address,
                        "products": json.loads(row.products_json) if row.products_json else [],
                        "descr": row.descr,
                        "status": row.status
                    })
            return orders
        except Exception as e:
            logger.error(f"YDBStore: get_all_orders failed: {e}")
            return []

    def add_order(self, order: dict) -> int:
        order_id = int(time.time() * 1000)
        query = """
            DECLARE $id AS Uint64;
            DECLARE $business_type AS Utf8;
            DECLARE $name AS Utf8;
            DECLARE $phone AS Utf8;
            DECLARE $address AS Utf8;
            DECLARE $products_json AS Utf8;
            DECLARE $descr AS Utf8;
            DECLARE $status AS Utf8;
            
            UPSERT INTO orders (id, business_type, name, phone, address, products_json, descr, status)
            VALUES ($id, $business_type, $name, $phone, $address, $products_json, $descr, $status);
        """
        def callee(session):
            prepared = session.prepare(query)
            session.transaction().execute(
                prepared,
                {
                    "$id": order_id,
                    "$business_type": order.get("business_type", ""),
                    "$name": order.get("name", ""),
                    "$phone": order.get("phone", ""),
                    "$address": order.get("address", ""),
                    "$products_json": json.dumps(order.get("products", []), ensure_ascii=False),
                    "$descr": order.get("descr", ""),
                    "$status": order.get("status", "")
                },
                commit_tx=True
            )
        try:
            self.pool.retry_operation_sync(callee)
            return order_id
        except Exception as e:
            logger.error(f"YDBStore: add_order failed: {e}")
            return 9999

    def clear_orders(self):
        query = "DELETE FROM orders;"
        def callee(session):
            session.transaction().execute(query, commit_tx=True)
        try:
            self.pool.retry_operation_sync(callee)
        except Exception as e:
            logger.error(f"YDBStore: clear_orders failed: {e}")

    def delete_orders_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        norm = normalize_phone(phone)
        variants = [phone]
        if norm:
            variants.extend([
                norm,
                f"+{norm}",
                f"8{norm[1:]}" if len(norm) > 1 else norm,
                norm[1:] if len(norm) > 1 else norm
            ])
        variants = list(set(variants))
        def callee(session):
            for v in variants:
                query = "DECLARE $phone AS Utf8; DELETE FROM orders WHERE phone = $phone;"
                session.transaction().execute(
                    query,
                    {"$phone": v},
                    commit_tx=True
                )
        try:
            self.pool.retry_operation_sync(callee)
        except Exception as e:
            logger.error(f"YDBStore: delete_orders_by_phone failed: {e}")



class RedisStore:
    def __init__(self, redis_url: str):
        self.client = redis.from_url(redis_url, decode_responses=True)
        self.ttl = 86400  # TTL 24 часа для сессий (автоочистка)

    def get_session_messages(self, session_id: str) -> list:
        try:
            val = self.client.get(f"session:{session_id}")
            if val:
                return json.loads(val)
            return []
        except Exception:
            return []

    def save_session_messages(self, session_id: str, messages: list):
        try:
            self.client.setex(
                f"session:{session_id}",
                self.ttl,
                json.dumps(messages, ensure_ascii=False)
            )
        except Exception:
            pass

    def log_dialog_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        pass

    def get_dialog_logs(self, session_id: str = None, client_phone: str = None, limit: int = 100) -> list:
        return []

    def append_session_message(self, session_id: str, role: str, text: str, client_phone: str = "", channel: str = "", business_type: str = ""):
        self.log_dialog_message(session_id=session_id, role=role, text=text, client_phone=client_phone, channel=channel, business_type=business_type)
        messages = self.get_session_messages(session_id)
        messages.append({"role": role, "text": text})
        messages = messages[-15:]
        self.save_session_messages(session_id, messages)

    def get_session_state(self, session_id: str) -> dict:
        try:
            val = self.client.get(f"session_state:{session_id}")
            if val:
                return json.loads(val)
            return {}
        except Exception:
            return {}

    def save_session_state(self, session_id: str, state: dict):
        try:
            self.client.setex(
                f"session_state:{session_id}",
                self.ttl,
                json.dumps(state, ensure_ascii=False)
            )
        except Exception:
            pass

    def clear_session(self, session_id: str):
        try:
            self.client.delete(f"session:{session_id}")
            self.client.delete(f"session_state:{session_id}")
        except Exception:
            pass

    def clear_session_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        target = normalize_phone(phone)
        if not target:
            return
        try:
            keys = self.client.keys("session_state:*")
            for key in keys:
                val = self.client.get(key)
                if val:
                    try:
                        state = json.loads(val)
                        s_phone = state.get("phone")
                        if s_phone and normalize_phone(s_phone) == target:
                            session_id = key.split("session_state:", 1)[1]
                            self.client.delete(f"session:{session_id}")
                            self.client.delete(f"session_state:{session_id}")
                    except Exception:
                        pass
        except Exception as e:
            logger.error(f"RedisStore: clear_session_by_phone failed: {e}")

    def get_all_sessions(self) -> dict:
        try:
            keys = self.client.keys("session:*")
            if not keys:
                return {}
            vals = self.client.mget(keys)
            sessions = {}
            for key, val in zip(keys, vals):
                if val:
                    session_id = key.split("session:", 1)[1]
                    sessions[session_id] = json.loads(val)
            return sessions
        except Exception:
            return {}

    def get_all_orders(self) -> list:
        try:
            vals = self.client.lrange("orders", 0, -1)
            orders = []
            for val in vals:
                orders.append(json.loads(val))
            # Возвращаем в обратном порядке (новые сверху)
            return list(reversed(orders))
        except Exception:
            return []

    def add_order(self, order: dict) -> int:
        try:
            # Инициализация и автоинкремент ID
            order_id = self.client.incr("order_id_counter")
            if order_id < 1001:
                self.client.set("order_id_counter", 1001)
                order_id = 1001
            
            order["id"] = order_id
            self.client.rpush("orders", json.dumps(order, ensure_ascii=False))
            return order_id
        except Exception:
            return 9999

    def clear_orders(self):
        try:
            self.client.delete("orders")
            self.client.delete("order_id_counter")
        except Exception:
            pass

    def delete_orders_by_phone(self, phone: str):
        from services.order_service import normalize_phone
        norm = normalize_phone(phone)
        variants = {phone}
        if norm:
            variants.add(norm)
            variants.add(f"+{norm}")
            variants.add(f"8{norm[1:]}" if len(norm) > 1 else norm)
            variants.add(norm[1:] if len(norm) > 1 else norm)
        try:
            vals = self.client.lrange("orders", 0, -1)
            self.client.delete("orders")
            for val in vals:
                order = json.loads(val)
                if order.get("phone") not in variants:
                    self.client.rpush("orders", val)
        except Exception as e:
            logger.error(f"RedisStore: delete_orders_by_phone failed: {e}")


# Кэш экземпляров хранилищ для 3 изолированных баз данных (ADK Bounded Contexts)
_STORES_CACHE = {}

def get_store(business_type: str = None):
    """
    Фабрика хранилища по стандарту ADK (Domain Bounded Context).
    Возвращает изолированный экземпляр базы данных для соответствующего бизнеса:
    - 'gladkaya' / 'cosmetology' -> gladkaya.db
    - 'forma' / 'salon' / 'potapova' -> forma.db
    - 'it_school' / 'new_generation' / 'cyberschool' -> it_school.db
    """
    # Проверяем YDB
    if DATABASE_URL == "ydb":
        ydb_endpoint = os.getenv("YDB_ENDPOINT", "")
        ydb_database = os.getenv("YDB_DATABASE", "")
        ydb_token = os.getenv("YDB_TOKEN", "")
        if ydb_endpoint and ydb_database:
            try:
                logger.info(f"Database: Using YDB store at {ydb_endpoint} (DB: {ydb_database})")
                return YDBStore(ydb_endpoint, ydb_database, ydb_token)
            except Exception as e:
                logger.error(f"Database: Failed to connect to YDB ({e}). Falling back to SQLite.")

    if REDIS_URL:
        try:
            client = redis.from_url(REDIS_URL, decode_responses=True)
            client.ping()
            logger.info(f"Database: Using Redis store at {REDIS_URL}")
            return RedisStore(REDIS_URL)
        except Exception as e:
            logger.warning(f"Database: Failed to connect to Redis ({e}). Falling back to SQLite.")

    biz = (business_type or os.getenv("DEFAULT_BUSINESS_TYPE", "gladkaya")).lower().strip()
    
    if biz in ("forma", "salon", "potapova", "forma_potapova"):
        target_db = "forma.db"
    elif biz in ("it_school", "new_generation", "cyberschool", "school"):
        target_db = "it_school.db"
    elif biz in ("gladkaya", "cosmetology"):
        target_db = "gladkaya.db"
    else:
        # Если передан явный путь к файлу .db
        if biz.endswith(".db"):
            target_db = biz
        else:
            target_db = "gladkaya.db"

    if target_db not in _STORES_CACHE:
        logger.info(f"Database: Initializing isolated SQLite store for '{biz}' at {target_db}")
        _STORES_CACHE[target_db] = SQLiteStore(target_db)

    return _STORES_CACHE[target_db]


# Готовые именованные инстансы для прямого импорта
gladkaya_store = get_store("gladkaya")
forma_store = get_store("forma")
it_school_store = get_store("it_school")

# Основной store по умолчанию (обратная совместимость)
store = gladkaya_store

