import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from core.db.base import DatabaseConnection
from core.phone_utils import normalize_phone

logger = logging.getLogger(__name__)


class CosmeticsRepository:
    """Репозиторий для учета купленной косметики и циклов пополнения."""

    def __init__(self, db: DatabaseConnection):
        self.db = db

    def add_cosmetic_purchase(
        self,
        client_name: str,
        client_phone: str,
        product_name: str,
        product_type: str = "cream",
        purchase_date: Optional[str] = None,
        lifecycle_days: int = 45,
        client_id: Optional[int] = None,
        notes: str = "",
        tenant_id: int = 1
    ) -> int:
        """Регистрирует покупку косметического средства и рассчитывает дату напоминания."""
        if not purchase_date:
            purchase_date = datetime.now().strftime("%Y-%m-%d")

        try:
            p_dt = datetime.strptime(purchase_date.strip(), "%Y-%m-%d")
        except ValueError:
            p_dt = datetime.now()
            purchase_date = p_dt.strftime("%Y-%m-%d")

        reminder_date = (p_dt + timedelta(days=lifecycle_days)).strftime("%Y-%m-%d")

        with self.db.connect() as conn:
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

    def get_due_cosmetic_purchases(self, target_date: Optional[str] = None, tenant_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Возвращает список покупок, по которым подошел срок напоминания."""
        if not target_date:
            target_date = datetime.now().strftime("%Y-%m-%d")

        try:
            with self.db.connect() as conn:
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
            logger.error(f"[CosmeticsRepository] get_due_cosmetic_purchases failed: {e}")
            return []

    def mark_cosmetic_reminder_sent(self, purchase_id: int) -> bool:
        """Отмечает, что напоминание о косметике отправлено клиенту."""
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE cosmetic_purchases SET reminder_sent = 1, reminder_sent_at = ? WHERE id = ?",
                    (now_ts, purchase_id)
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[CosmeticsRepository] mark_cosmetic_reminder_sent failed: {e}")
            return False

    def get_all_cosmetic_purchases(self, client_phone: Optional[str] = None, tenant_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Возвращает историю всех покупок косметики."""
        try:
            with self.db.connect() as conn:
                query = "SELECT * FROM cosmetic_purchases"
                params = []
                clauses = []
                if client_phone:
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
            logger.error(f"[CosmeticsRepository] get_all_cosmetic_purchases failed: {e}")
            return []

    def delete_cosmetic_purchase(self, purchase_id: int) -> bool:
        """Удаляет запись о покупке косметики."""
        try:
            with self.db.connect() as conn:
                conn.execute("DELETE FROM cosmetic_purchases WHERE id = ?", (purchase_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[CosmeticsRepository] delete_cosmetic_purchase failed: {e}")
            return False
