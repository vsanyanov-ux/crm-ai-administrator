import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from core.db.base import DatabaseConnection
from core.phone_utils import normalize_phone

logger = logging.getLogger(__name__)

DEFAULT_GLADKAYA_COSMETICS_CATALOG = [
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Sebum Control Cream (Zinc PCA & 4-Terpineol)",
        "product_type": "cream",
        "volume": "30 мл",
        "price": 1700.0,
        "skin_types": "Жирная, Комбинированная, Проблемная, Акне",
        "active_ingredients": "Propionibacterium ferment (баланс микробиома), NMF + глицерин, Цинк PCA, Терпинеол-4",
        "description": "Матирующий и увлажняющий себорегулирующий крем для жирной и проблемной кожи. Уменьшает выработку кожного сала без пересушивания. Безопасен при беременности и ГВ.",
        "usage_protocol": "Наносить утром и/или вечером на очищенную кожу лица легкими массажными движениями.",
        "lifecycle_days": 45
    },
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Sensitive + Serum (Dipotassium Glycyrrhizinate & Panthenol)",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 2890.0,
        "skin_types": "Чувствительная, Реактивная, Розацеа, Купероз, После пилингов",
        "active_ingredients": "Дикалий глицирризинат, Пантенол, Успокаивающий фито-комплекс",
        "description": "Сыворотка быстрого успокаивающего действия. Снимает реактивность, эритему, после пилингов, ретиноидов и агрессивных процедур.",
        "usage_protocol": "2-3 капли нанести на очищенную кожу перед нанесением базового крема утром и вечером.",
        "lifecycle_days": 40
    },
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Balance Serum Azeloglicina 20%",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 2890.0,
        "skin_types": "Розацеа, Предрозацеа, Акне, Покраснения, Неровный тон",
        "active_ingredients": "Азелоглицин 20% (Azeloglicina), Ниацинамид, Экстракт центеллы",
        "description": "Мощная себорегуляция, выравнивание тона, уменьшение красноты и папул, борьба с воспалениями и предрозацеа без раздражения кожи.",
        "usage_protocol": "Наносить курсом 1-2 раза в день на зоны покраснений или всё лицо. Закрывать базовым увлажняющим кремом.",
        "lifecycle_days": 40
    },
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Blackhead Remover Toner (Salicylic & Mandelic Acids)",
        "product_type": "toner",
        "volume": "100 мл",
        "price": 1650.0,
        "skin_types": "Комбинированная, Пористая, Сальные нити, Черные точки",
        "active_ingredients": "Салициловая кислота 2%, Миндальная кислота, Феруловая кислота",
        "description": "Кислотный тонер для растворения сальных пробок, осветления черных точек и мягкого выравнивания микрорельефа.",
        "usage_protocol": "Протирать Т-зону ватным диском 2-3 раза в неделю в вечернем уходе.",
        "lifecycle_days": 60
    },
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Redness Control Serum (Neutrazen & Telangyn)",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 2950.0,
        "skin_types": "Купероз, Розацеа, Сосудистая сетка, Эритема",
        "active_ingredients": "Пептиды Neutrazen & Telangyn, Экстракт иглицы",
        "description": "Уменьшает проницаемость капилляров, снижает гиперемию и чувствительность кожи к перепадам температур.",
        "usage_protocol": "Утром и вечером под крем на область щек и крыльев носа.",
        "lifecycle_days": 40
    },
    {
        "brand": "AIVA Cosmetics",
        "name": "AIVA Lymph Boost Serum (Acetyl Tetrapeptide-5)",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 3100.0,
        "skin_types": "Отечная, Деформационный морфотип, Возрастная, Уставшая",
        "active_ingredients": "Acetyl Tetrapeptide-5, Dermochlorella, Кофеин",
        "description": "Лимфодренажная сыворотка от отеков лица и век. Улучшает микроциркуляцию, выводит застойную жидкость, подтягивает контур.",
        "usage_protocol": "Наносить утром легкими похлопывающими движениями по массажным линиям.",
        "lifecycle_days": 45
    },
    {
        "brand": "Angiopharm",
        "name": "ANGIOPHARM Lamellar Cream for Combination Skin (CT 01)",
        "product_type": "cream",
        "volume": "50 мл",
        "price": 2970.0,
        "skin_types": "Комбинированная, Нормальная, Обезвоженная, Нарушенный барьер",
        "active_ingredients": "Церамид NP, Фитостеролы, Масло рисовых зародышей, Витамин E",
        "description": "Физиологический ламеллярный крем. Восстанавливает липидный барьер и препятствует потере влаги из глубоких слоев.",
        "usage_protocol": "Ежедневно утро/вечер на чистую кожу лица и шеи.",
        "lifecycle_days": 45
    },
    {
        "brand": "Angiopharm",
        "name": "ANGIOPHARM Copper Peptide Serum (AG 17 Anti Age)",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 3720.0,
        "skin_types": "Возрастная, Снижение тургора, Морщины, Постакне",
        "active_ingredients": "Angiogenin, Copper Tripeptide-1 (5000 ppm), Гиалуронат натрия, Центелла азиатская",
        "description": "Омолаживающая сыворотка с пептидом меди. Стимулирует синтез коллагена I и III типа, разглаживает морщины и ускоряет регенерацию.",
        "usage_protocol": "Наносить курсом 2-3 месяца под крем утром и вечером.",
        "lifecycle_days": 40
    },
    {
        "brand": "Angiopharm",
        "name": "ANGIOPHARM Salicylic Toner 2% (AA 02 Anti Acne)",
        "product_type": "toner",
        "volume": "100 мл",
        "price": 1980.0,
        "skin_types": "Жирная, Проблемная, Комедоны, Воспаления",
        "active_ingredients": "Salicylic Acid 2%, Zinc PCA, Biotic Complex, Алоэ Вера",
        "description": "Глубокое очищение пор, себорегуляция и противовоспалительный эффект без пересушивания.",
        "usage_protocol": "Применять вечером после умывания 2-4 раза в неделю.",
        "lifecycle_days": 60
    },
    {
        "brand": "Angiopharm",
        "name": "ANGIOPHARM Niacinamide Serum (AA 04)",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 2610.0,
        "skin_types": "Постакне, Пигментация, Неровный рельеф, Жирный блеск",
        "active_ingredients": "Angiogenin, Ниацинамид 5%, Азелаиновая кислота, Витамин C",
        "description": "Осветляет постакне, сужает поры, регулирует себум и придает коже сияние.",
        "usage_protocol": "Утром и вечером под увлажняющий крем.",
        "lifecycle_days": 40
    },
    {
        "brand": "Angiopharm",
        "name": "ANGIOPHARM Lymphatic Drainage Lotion (DR 01)",
        "product_type": "toner",
        "volume": "200 мл",
        "price": 2280.0,
        "skin_types": "Отечная, Птоз, Уставшая кожа, Купероз",
        "active_ingredients": "Спирулина, Алоэ Вера, Дренажный фито-комплекс",
        "description": "Дренажный лосьон-тоник для лица. Снимает утреннюю отечность и укрепляет стенки капилляров.",
        "usage_protocol": "Утром протирать лицо или делать компрессы на зону век на 5-7 минут.",
        "lifecycle_days": 60
    },
    {
        "brand": "M.AKLIVE",
        "name": "M.AKLIVE Gentle Mousse Sebum Control",
        "product_type": "cleanser",
        "volume": "150 мл",
        "price": 1300.0,
        "skin_types": "Жирная, Комбинированная, Чувствительная с акне",
        "active_ingredients": "Дикалий глицирризинат, Комплекс экстрактов, Фактор H.GL.-M.S.",
        "description": "Мягкая физиологическая пенка для ежедневного умывания. Бережно очищает поры, не повреждая гидролипидную мантию.",
        "usage_protocol": "1-2 нажатия вспенить с водой, умыться утром и вечером.",
        "lifecycle_days": 50
    },
    {
        "brand": "M.AKLIVE",
        "name": "M.AKLIVE Active Serum Rosacea Therapy",
        "product_type": "serum",
        "volume": "30 мл",
        "price": 2800.0,
        "skin_types": "Розацеа, Купероз, Острая реактивность, После ретинола",
        "active_ingredients": "Комплекс биофлавоноидов, Троксерутин, Экстракт центеллы",
        "description": "Терапия розацеа и гиперреактивности кожи. Быстро снимает «горение» щек и выравнивает тон лица.",
        "usage_protocol": "Наносить 2 раза в день до полного купирования гиперемии.",
        "lifecycle_days": 40
    },
    {
        "brand": "Celimax",
        "name": "Celimax Dual Barrier Skin Soothing Cream",
        "product_type": "cream",
        "volume": "50 мл",
        "price": 2400.0,
        "skin_types": "Сухая, Обезвоженная, Поврежденная, Шелушения",
        "active_ingredients": "5 видов церамидов, Аквапорины, Пептидный комплекс",
        "description": "Глубокое восстановление кожного барьера при шелушениях, после кислотных пилингов или ретинолового дерматита.",
        "usage_protocol": "Наносить толстым слоем на ночь или тонким слоем днем.",
        "lifecycle_days": 45
    },
    {
        "brand": "Bioderma",
        "name": "Bioderma Sensibio Gel Moussant",
        "product_type": "cleanser",
        "volume": "200 мл",
        "price": 1650.0,
        "skin_types": "Сверхчувствительная, Атопичная, Розацеа",
        "active_ingredients": "DAF комплекс, Кокоглюкозид, Глицерил олеат",
        "description": "Абсолютно нейтральный успокаивающий гель для ежедневного умывания без мыла и отдушек.",
        "usage_protocol": "Нанести на влажную кожу, вспенить и смыть теплой водой.",
        "lifecycle_days": 60
    }
]


class CosmeticsRepository:
    """Репозиторий для каталога косметики, учета покупок и автоматического контроля пополнений."""

    def __init__(self, db: DatabaseConnection):
        self.db = db
        self._ensure_catalog_seeded()

    def _ensure_catalog_seeded(self):
        """Гарантирует стартовое наполнение каталога профессиональной косметики."""
        try:
            with self.db.connect() as conn:
                count = conn.execute("SELECT COUNT(*) FROM cosmetics_catalog WHERE business_type = 'gladkaya'").fetchone()[0]
                if count == 0:
                    for item in DEFAULT_GLADKAYA_COSMETICS_CATALOG:
                        conn.execute(
                            """
                            INSERT INTO cosmetics_catalog 
                            (business_type, brand, name, product_type, volume, price, skin_types, active_ingredients, description, usage_protocol, lifecycle_days, in_stock, tenant_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                "gladkaya",
                                item["brand"],
                                item["name"],
                                item.get("product_type", "cream"),
                                item.get("volume", "30 мл"),
                                float(item["price"]),
                                item.get("skin_types", ""),
                                item.get("active_ingredients", ""),
                                item.get("description", ""),
                                item.get("usage_protocol", ""),
                                int(item.get("lifecycle_days", 45)),
                                1,
                                1
                            )
                        )
                    conn.commit()
                    logger.info(f"[CosmeticsRepository] Успешно загружен каталог косметики ({len(DEFAULT_GLADKAYA_COSMETICS_CATALOG)} позиций).")
        except Exception as e:
            logger.debug(f"[CosmeticsRepository] _ensure_catalog_seeded exception: {e}")

    # =========================================================================
    # МЕТОДЫ КАТАЛОГА ТОВАРОВ
    # =========================================================================
    def get_catalog(
        self,
        business_type: str = "gladkaya",
        brand: Optional[str] = None,
        product_type: Optional[str] = None,
        skin_type: Optional[str] = None,
        search: Optional[str] = None,
        in_stock_only: bool = False,
        tenant_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Возвращает каталог косметических средств с расширенной фильтрацией."""
        try:
            with self.db.connect() as conn:
                query = "SELECT * FROM cosmetics_catalog WHERE 1=1"
                params: List[Any] = []

                if business_type:
                    query += " AND business_type = ?"
                    params.append(business_type)

                if in_stock_only:
                    query += " AND in_stock = 1"

                if brand and brand.lower() != "all":
                    query += " AND brand = ?"
                    params.append(brand)

                if product_type and product_type.lower() != "all":
                    query += " AND product_type = ?"
                    params.append(product_type)

                if skin_type and skin_type.lower() != "all":
                    term = f"%{skin_type.strip().lower()}%"
                    query += " AND LOWER(skin_types) LIKE ?"
                    params.append(term)

                if search and search.strip():
                    term = f"%{search.strip().lower()}%"
                    query += " AND (LOWER(name) LIKE ? OR LOWER(brand) LIKE ? OR LOWER(active_ingredients) LIKE ? OR LOWER(description) LIKE ?)"
                    params.extend([term, term, term, term])

                if tenant_id is not None:
                    query += " AND tenant_id = ?"
                    params.append(tenant_id)

                query += " ORDER BY brand ASC, name ASC"

                rows = conn.execute(query, tuple(params)).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"[CosmeticsRepository] get_catalog failed: {e}")
            return []

    def get_catalog_item(self, item_id: int) -> Optional[Dict[str, Any]]:
        """Возвращает товар по ID."""
        try:
            with self.db.connect() as conn:
                row = conn.execute("SELECT * FROM cosmetics_catalog WHERE id = ?", (item_id,)).fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"[CosmeticsRepository] get_catalog_item failed for {item_id}: {e}")
            return None

    def add_catalog_item(
        self,
        brand: str,
        name: str,
        price: float,
        product_type: str = "cream",
        volume: str = "",
        skin_types: str = "",
        active_ingredients: str = "",
        description: str = "",
        usage_protocol: str = "",
        lifecycle_days: int = 45,
        image_url: str = "",
        in_stock: int = 1,
        business_type: str = "gladkaya",
        tenant_id: int = 1
    ) -> int:
        """Добавляет новый товар в каталог."""
        with self.db.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO cosmetics_catalog 
                (business_type, brand, name, product_type, volume, price, skin_types, active_ingredients, description, usage_protocol, lifecycle_days, image_url, in_stock, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_type, brand.strip(), name.strip(), product_type.strip(), volume.strip(), float(price), skin_types.strip(), active_ingredients.strip(), description.strip(), usage_protocol.strip(), int(lifecycle_days), (image_url or "").strip(), int(in_stock), tenant_id)
            )
            conn.commit()
            return cursor.lastrowid

    def update_catalog_item(self, item_id: int, **kwargs) -> bool:
        """Обновляет параметры товара в каталоге."""
        allowed_fields = {"brand", "name", "product_type", "volume", "price", "skin_types", "active_ingredients", "description", "usage_protocol", "lifecycle_days", "image_url", "in_stock", "business_type"}
        updates = []
        params = []
        for k, v in kwargs.items():
            if k in allowed_fields and v is not None:
                updates.append(f"{k} = ?")
                params.append(v)

        if not updates:
            return False

        params.append(item_id)
        try:
            with self.db.connect() as conn:
                conn.execute(f"UPDATE cosmetics_catalog SET {', '.join(updates)} WHERE id = ?", tuple(params))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[CosmeticsRepository] update_catalog_item failed for {item_id}: {e}")
            return False

    def delete_catalog_item(self, item_id: int) -> bool:
        """Удаляет товар из каталога."""
        try:
            with self.db.connect() as conn:
                conn.execute("DELETE FROM cosmetics_catalog WHERE id = ?", (item_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"[CosmeticsRepository] delete_catalog_item failed for {item_id}: {e}")
            return False

    def get_brands(self, business_type: str = "gladkaya") -> List[str]:
        """Возвращает список доступных брендов косметики."""
        try:
            with self.db.connect() as conn:
                rows = conn.execute("SELECT DISTINCT brand FROM cosmetics_catalog WHERE business_type = ? ORDER BY brand ASC", (business_type,)).fetchall()
                return [r["brand"] for r in rows if r["brand"]]
        except Exception as e:
            logger.error(f"[CosmeticsRepository] get_brands failed: {e}")
            return []

    # =========================================================================
    # МЕТОДЫ УЧЕТА ПОКУПОК И КОНТРОЛЯ ПОПОЛНЕНИЙ КЛИЕНТОВ
    # =========================================================================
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
        price: float = 0.0,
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
                (client_id, client_name, client_phone, product_name, product_type, purchase_date, lifecycle_days, reminder_date, notes, price, tenant_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (client_id, client_name.strip(), client_phone.strip(), product_name.strip(), product_type, purchase_date, lifecycle_days, reminder_date, notes, float(price), tenant_id)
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

    def get_all_cosmetic_purchases(self, client_phone: Optional[str] = None, client_id: Optional[int] = None, tenant_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Возвращает историю всех покупок косметики."""
        try:
            with self.db.connect() as conn:
                query = "SELECT * FROM cosmetic_purchases"
                params = []
                clauses = []
                if client_id is not None:
                    clauses.append("client_id = ?")
                    params.append(client_id)
                elif client_phone:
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
                res = []
                today_dt = datetime.now().date()
                for r in rows:
                    d = dict(r)
                    # Расчет оставшихся дней и прогресса расхода
                    try:
                        p_dt = datetime.strptime(d.get("purchase_date", "").strip(), "%Y-%m-%d").date()
                        days_passed = (today_dt - p_dt).days
                        lifecycle = d.get("lifecycle_days") or 45
                        days_left = max(0, lifecycle - days_passed)
                        percent_used = min(100, int((days_passed / lifecycle) * 100)) if lifecycle > 0 else 100
                        d["days_passed"] = days_passed
                        d["days_left"] = days_left
                        d["percent_used"] = percent_used
                        d["is_due"] = days_passed >= lifecycle
                    except Exception:
                        d["days_passed"] = 0
                        d["days_left"] = 45
                        d["percent_used"] = 0
                        d["is_due"] = False
                    res.append(d)
                return res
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
