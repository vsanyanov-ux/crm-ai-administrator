import sqlite3
import json
import os
import redis
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# Чтение конфигурации из переменных окружения
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./crm.db")
REDIS_URL = os.getenv("REDIS_URL", "")


class SQLiteStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    messages_json TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Схема миграции для добавления session_state_json
            try:
                conn.execute("ALTER TABLE sessions ADD COLUMN session_state_json TEXT")
            except sqlite3.OperationalError:
                # Колонка уже существует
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
                    status TEXT
                )
            """)
            # Задаем начальное значение автоинкремента для заказов (1001)
            conn.execute("INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('orders', 1000)")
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

    def append_session_message(self, session_id: str, role: str, text: str):
        messages = self.get_session_messages(session_id)
        messages.append({"role": role, "text": text})
        # Храним последние 15 сообщений для контекста ИИ (будет оптимизировано через токеновое окно)
        messages = messages[-15:]
        self.save_session_messages(session_id, messages)

    def clear_session(self, session_id: str):
        with self._get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            conn.commit()

    def get_all_sessions(self) -> dict:
        try:
            with self._get_conn() as conn:
                rows = conn.execute("SELECT session_id, messages_json FROM sessions").fetchall()
                return {row["session_id"]: json.loads(row["messages_json"]) for row in rows}
        except Exception:
            return {}

    def get_all_orders(self) -> list:
        try:
            with self._get_conn() as conn:
                rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
                orders = []
                for row in rows:
                    orders.append({
                        "id": row["id"],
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

    def add_order(self, order: dict) -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO orders (business_type, name, phone, address, products_json, descr, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order.get("business_type", ""),
                    order.get("name", ""),
                    order.get("phone", ""),
                    order.get("address", ""),
                    json.dumps(order.get("products", []), ensure_ascii=False),
                    order.get("descr", ""),
                    order.get("status", "")
                )
            )
            conn.commit()
            return cursor.lastrowid
    def clear_orders(self):
        with self._get_conn() as conn:
            conn.execute("DELETE FROM orders")
            conn.execute("INSERT OR REPLACE INTO sqlite_sequence (name, seq) VALUES ('orders', 1000)")
            conn.commit()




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

    def append_session_message(self, session_id: str, role: str, text: str):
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

# Фабрика для получения объекта хранилища
def get_store():
    if REDIS_URL:
        try:
            # Проверяем доступность Redis
            client = redis.from_url(REDIS_URL, decode_responses=True)
            client.ping()
            logger.info(f"Database: Using Redis store at {REDIS_URL}")
            return RedisStore(REDIS_URL)
        except Exception as e:
            logger.warning(f"Database: Failed to connect to Redis ({e}). Falling back to SQLite.")
    
    # Парсинг пути к SQLite
    db_path = "./crm.db"
    if DATABASE_URL.startswith("sqlite:///"):
        db_path = DATABASE_URL.replace("sqlite:///", "")
    logger.info(f"Database: Using SQLite store at {db_path}")
    return SQLiteStore(db_path)


store = get_store()
