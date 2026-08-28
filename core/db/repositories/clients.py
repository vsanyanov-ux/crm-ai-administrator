import logging
from typing import Optional, List, Dict, Any
from core.db.base import DatabaseConnection
from core.phone_utils import normalize_phone, get_phone_variants

logger = logging.getLogger(__name__)


class ClientsRepository:
    """Репозиторий для управления клиентами салона/клиники."""

    def __init__(self, db: DatabaseConnection):
        self.db = db

    def add_client(
        self,
        name: str,
        phone: str,
        balance: str = "0.00",
        source: str = "direct",
        tenant_id: int = 1
    ) -> int:
        """
        Создает или обновляет запись клиента по номеру телефона (UPSERT).
        Автоматически нормализует телефон к каноническому формату 7XXXXXXXXXX.
        """
        clean_phone = normalize_phone(phone) if phone else ""
        with self.db.connect() as conn:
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
                (name.strip() if name else "", clean_phone, str(balance or "0.00"), source or "direct", tenant_id)
            )
            conn.commit()
            client_id = cursor.lastrowid
            if not client_id and clean_phone:
                row = conn.execute("SELECT id FROM clients WHERE phone = ?", (clean_phone,)).fetchone()
                if row:
                    client_id = row["id"]
            return client_id or 0

    def get_client_by_phone(self, phone: str, tenant_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """
        Находит клиента по номеру телефона со всесторонней поддержкой всех форматов
        (+7..., 8..., 7..., без +).
        """
        if not phone:
            return None
        variants = list(get_phone_variants(phone))
        if not variants:
            variants = [str(phone).strip()]

        placeholders = " OR ".join("phone = ?" for _ in variants)
        try:
            with self.db.connect() as conn:
                if tenant_id is not None:
                    query = f"SELECT * FROM clients WHERE ({placeholders}) AND tenant_id = ?"
                    params = (*variants, tenant_id)
                else:
                    query = f"SELECT * FROM clients WHERE {placeholders}"
                    params = tuple(variants)

                row = conn.execute(query, params).fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"[ClientsRepository] get_client_by_phone failed for '{phone}': {e}")
            return None

    def get_client_by_id(self, client_id: int) -> Optional[Dict[str, Any]]:
        """Возвращает клиента по первичному ключу ID."""
        try:
            with self.db.connect() as conn:
                row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"[ClientsRepository] get_client_by_id failed for ID {client_id}: {e}")
            return None

    def get_all_clients(self, tenant_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Возвращает полный список клиентов."""
        try:
            with self.db.connect() as conn:
                if tenant_id is not None:
                    rows = conn.execute("SELECT * FROM clients WHERE tenant_id = ? ORDER BY id ASC", (tenant_id,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM clients ORDER BY id ASC").fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"[ClientsRepository] get_all_clients failed: {e}")
            return []

    def update_client(
        self,
        client_id: int,
        name: Optional[str] = None,
        phone: Optional[str] = None,
        balance: Optional[str] = None,
        source: Optional[str] = None
    ) -> bool:
        """
        Обновляет поля клиента и каскадно синхронизирует имя/телефон в связанных бронированиях.
        """
        try:
            with self.db.connect() as conn:
                updates = []
                params = []
                if name is not None:
                    updates.append("name = ?")
                    params.append(name.strip())
                if phone is not None:
                    clean_phone = normalize_phone(phone)
                    updates.append("phone = ?")
                    params.append(clean_phone)
                if balance is not None:
                    updates.append("balance = ?")
                    params.append(str(balance))
                if source is not None:
                    updates.append("source = ?")
                    params.append(source)

                if not updates:
                    return True

                params.append(client_id)
                conn.execute(f"UPDATE clients SET {', '.join(updates)} WHERE id = ?", params)

                # Каскадное обновление в таблице бронирований
                booking_updates = []
                b_params = []
                if name is not None:
                    booking_updates.append("client_name = ?")
                    b_params.append(name.strip())
                if phone is not None:
                    clean_phone = normalize_phone(phone)
                    booking_updates.append("client_phone = ?")
                    b_params.append(clean_phone)

                if booking_updates:
                    b_params.append(client_id)
                    conn.execute(f"UPDATE bookings SET {', '.join(booking_updates)} WHERE client_id = ?", b_params)

                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[ClientsRepository] update_client failed for ID {client_id}: {e}")
            return False

    def delete_client(self, client_id: int) -> bool:
        """Удаляет клиента из базы данных."""
        try:
            with self.db.connect() as conn:
                conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[ClientsRepository] delete_client failed for ID {client_id}: {e}")
            return False

    def search_clients(self, query_str: str, tenant_id: Optional[int] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Быстрый полнотекстовый поиск по имени или телефону."""
        if not query_str:
            return self.get_all_clients(tenant_id)[:limit]
        
        q = f"%{query_str.strip()}%"
        try:
            with self.db.connect() as conn:
                if tenant_id is not None:
                    query = "SELECT * FROM clients WHERE (name LIKE ? OR phone LIKE ?) AND tenant_id = ? ORDER BY id DESC LIMIT ?"
                    params = (q, q, tenant_id, limit)
                else:
                    query = "SELECT * FROM clients WHERE name LIKE ? OR phone LIKE ? ORDER BY id DESC LIMIT ?"
                    params = (q, q, limit)
                rows = conn.execute(query, params).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"[ClientsRepository] search_clients failed: {e}")
            return []

    def bulk_import(self, clients_data: List[Dict[str, Any]], tenant_id: int = 1) -> int:
        """Массовый безопасный импорт клиентов с дедупликацией по телефону."""
        imported_count = 0
        for item in clients_data:
            name = item.get("name") or item.get("full_name") or ""
            phone = item.get("phone") or ""
            balance = item.get("balance") or "0.00"
            source = item.get("source") or "bulk_import"
            if name or phone:
                self.add_client(name=name, phone=phone, balance=balance, source=source, tenant_id=tenant_id)
                imported_count += 1
        return imported_count
