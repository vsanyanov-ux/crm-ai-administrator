import logging
import sqlite3
from datetime import datetime
from typing import List, Dict, Any, Optional
from core.db.base import DatabaseConnection

logger = logging.getLogger("ai_admin.db.regulations")

DEFAULT_REGULATIONS_SEEDS = [
    # Gladkaya
    {
        "business_type": "gladkaya",
        "category": "prohibition",
        "severity": "critical",
        "title": "Беременность и ГВ: запрет ретинола и салициловой кислоты",
        "rule_text": "Во время беременности и лактации категорически запрещено рекомендовать и проводить желтый (ретиноловый) и салициловый пилинги (тератогенный риск и риск для плода). Разрешены только деликатные всесезонные уходы (миндальный, карбокситерапия) со строгой защитой SPF 50 или бережный домашний уход.",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "booking",
        "severity": "critical",
        "title": "Запись на воскресенье: только личное согласование",
        "rule_text": "Категорически запрещено говорить клиенту, что воскресенье — выходной, и запрещено автоматически подтверждать запись. Обязательно ответить, что по поводу воскресенья нужно связаться лично с Татьяной, и добавить тег [TRANSFER_TO_HUMAN].",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "booking",
        "severity": "critical",
        "title": "Запрет подтверждения записи без телефона",
        "rule_text": "Категорически запрещено писать фразы «записала вас», «ждём вас», «вы записаны» ДО получения контакта (номера телефона) клиента.",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "booking",
        "severity": "warning",
        "title": "Горизонт записи и запрет прошедших дат",
        "rule_text": "Запись на процедуры ведется строго на ближайшие 6 месяцев (на год вперед не ведется). Запись на прошедшие даты строго запрещена: сразу вежливо сообщать, что дата уже прошла, и предлагать ближайшие дни.",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "care",
        "severity": "warning",
        "title": "Подбор крема: диагностика поврежденного барьера",
        "rule_text": "При запросе на подбор крема задавать 1 вопрос о коже. Если есть маркеры поврежденного барьера (стянутость, сухость, зуд, шелушение, покраснение) — направлять на платную консультацию/диагностику (2 000 ₽). Если кожа здорова — предлагать крем из каталога (AIVA, Angiopharm).",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "care",
        "severity": "critical",
        "title": "Инъекционные процедуры (ботокс, биоревитализация)",
        "rule_text": "Не отказывать клиенту, но и не называть цен/не записывать вслепую. Сообщить, что инъекции согласуются индивидуально с Татьяной, и перевести диалог на неё [TRANSFER_TO_HUMAN].",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "tov",
        "severity": "info",
        "title": "Стиль диалога мессенджера (Tone of Voice)",
        "rule_text": "1 сообщение = строго 1–2 коротких предложения (до 250 символов) + ровно 1 вопрос в конце. Без маркеров списков и медицинских лекций. Разговорный, заботливый тон.",
        "is_active": 1
    },
    {
        "business_type": "gladkaya",
        "category": "care",
        "severity": "info",
        "title": "Бесплатная доставка от 5 000 ₽",
        "rule_text": "При стоимости товара или общей сумме заказа от 5 000 ₽ курьерская доставка для клиента бесплатна (за счёт кабинета). Если сумма заказа менее 5 000 ₽ — доставка оплачивается клиентом по тарифу курьерской службы.",
        "is_active": 1
    },
    # Forma
    {
        "business_type": "forma",
        "category": "booking",
        "severity": "critical",
        "title": "Обязательный номер телефона при заказе",
        "rule_text": "Перед подтверждением доставки или самовывоза обязательно запросить имя и телефон клиента.",
        "is_active": 1
    },
    {
        "business_type": "forma",
        "category": "care",
        "severity": "info",
        "title": "Бесплатная доставка от 3 000 ₽",
        "rule_text": "Доставка курьером по городу стоит 300 ₽, при сумме заказа от 3 000 ₽ доставка осуществляется бесплатно.",
        "is_active": 1
    }
]


class RegulationsRepository:
    """Репозиторий регламентов, запретов и правил безопасности ИИ."""

    def __init__(self, db: DatabaseConnection):
        self.db = db
        self._ensure_table()

    def _ensure_table(self):
        """Создает таблицу regulations и заполняет базовыми правилами при её отсутствии."""
        create_sql = """
        CREATE TABLE IF NOT EXISTS regulations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_type TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'warning',
            title TEXT NOT NULL,
            rule_text TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT,
            updated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_regulations_business ON regulations(business_type, is_active);
        """
        try:
            with self.db.connect() as conn:
                conn.executescript(create_sql)
                # Проверяем наполнение
                count = conn.execute("SELECT COUNT(*) FROM regulations").fetchone()[0]
                if count == 0:
                    now = datetime.now().isoformat()
                    for seed in DEFAULT_REGULATIONS_SEEDS:
                        conn.execute(
                            """
                            INSERT INTO regulations (
                                business_type, category, severity, title, rule_text, is_active, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                seed["business_type"],
                                seed["category"],
                                seed["severity"],
                                seed["title"],
                                seed["rule_text"],
                                seed["is_active"],
                                now,
                                now
                            )
                        )
                    conn.commit()
                    logger.info(f"[Regulations] Таблица создана и инициализирована {len(DEFAULT_REGULATIONS_SEEDS)} правилами.")
        except Exception as e:
            logger.warning(f"[Regulations] Ошибка инициализации таблицы regulations: {e}")

    def list_regulations(self, business_type: str, active_only: bool = False) -> List[Dict[str, Any]]:
        """Возвращает список правил для выбранного бизнеса."""
        try:
            with self.db.connect() as conn:
                conn.row_factory = sqlite3.Row
                if active_only:
                    cursor = conn.execute(
                        "SELECT * FROM regulations WHERE business_type = ? AND is_active = 1 ORDER BY id ASC",
                        (business_type,)
                    )
                else:
                    cursor = conn.execute(
                        "SELECT * FROM regulations WHERE business_type = ? ORDER BY id ASC",
                        (business_type,)
                    )
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"[Regulations] Ошибка получения правил для {business_type}: {e}")
            return []

    def get_regulation(self, reg_id: int) -> Optional[Dict[str, Any]]:
        """Получает правило по ID."""
        try:
            with self.db.connect() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute("SELECT * FROM regulations WHERE id = ?", (reg_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"[Regulations] Ошибка получения правила {reg_id}: {e}")
            return None

    def create_regulation(
        self,
        business_type: str,
        category: str,
        title: str,
        rule_text: str,
        severity: str = "warning",
        is_active: int = 1
    ) -> int:
        """Создает новое бизнес-правило."""
        now = datetime.now().isoformat()
        with self.db.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO regulations (
                    business_type, category, severity, title, rule_text, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_type, category, severity, title, rule_text, is_active, now, now)
            )
            conn.commit()
            return cursor.lastrowid

    def update_regulation(
        self,
        reg_id: int,
        title: Optional[str] = None,
        rule_text: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        is_active: Optional[int] = None
    ) -> bool:
        """Обновляет правило."""
        now = datetime.now().isoformat()
        fields = []
        params = []
        if title is not None:
            fields.append("title = ?")
            params.append(title)
        if rule_text is not None:
            fields.append("rule_text = ?")
            params.append(rule_text)
        if category is not None:
            fields.append("category = ?")
            params.append(category)
        if severity is not None:
            fields.append("severity = ?")
            params.append(severity)
        if is_active is not None:
            fields.append("is_active = ?")
            params.append(is_active)

        if not fields:
            return False

        fields.append("updated_at = ?")
        params.append(now)
        params.append(reg_id)

        with self.db.connect() as conn:
            conn.execute(
                f"UPDATE regulations SET {', '.join(fields)} WHERE id = ?",
                tuple(params)
            )
            conn.commit()
            return True

    def toggle_regulation(self, reg_id: int) -> bool:
        """Инвертирует флаг активности правила (Вкл/Выкл)."""
        now = datetime.now().isoformat()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE regulations 
                SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, reg_id)
            )
            conn.commit()
            return True

    def delete_regulation(self, reg_id: int) -> bool:
        """Удаляет правило."""
        with self.db.connect() as conn:
            conn.execute("DELETE FROM regulations WHERE id = ?", (reg_id,))
            conn.commit()
            return True
