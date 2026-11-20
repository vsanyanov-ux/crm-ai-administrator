# 📋 Чеклист проверок реальных ситуаций ИИ-Администратора («Гладкая»)

> **Статус тестирования**: 
> - 🟢 **Блок 1**: Завершен (7 / 7 проверок) ✅
> - 🟢 **Блок 2**: Завершен (6 / 6 проверок) ✅
> - 🟢 **Блок 3**: Завершен (13 / 13 проверок) ✅
>
> **Быстрая проверка проекта:** `.\scripts\verify.ps1` (или `.\scripts\verify.ps1 -Live` перед релизом)

---

## 📥 Инбокс багов (текущие находки)

*Сюда заносятся новые сбои из реальных переписок / Arize Phoenix. Правило: 1 найденный баг → добавили строку → оформили тест в `tests/` или `evals/` → починили → перенесли в блоки ниже.*

| Дата | Что сломалось (фраза клиента / ошибка) | Причина (промпт / тул / RAG) | Статус |
|---|---|---|---|
| — | *Пока пусто — можно добавлять сюда новые кейсы* | — | — |

---

## 📦 БЛОК 1: Консультация по уходу, заказ косметики и доставка

*Фокус: Подбор домашнего ухода, распознавание контактов из мессенджера, оформление доставки курьером и запуск 45-дневного цикла.*

| № | Проверка реальной ситуации | Что проверялось (Критерий успеха) | Статус | Подтверждающий тест / код |
|:---:|---|---|:---:|---|
| **1.1** | **Подбор домашнего ухода без галлюцинаций** | Клиент спрашивает крем/бальзам для волос. Бот рекомендует реальные бренды каталога (*Virgin Hair «Уни»*, *UTE*, *MYRICA*) и не предлагает несуществующие позиции (*Sesderma для волос*). | ✅ Пройдено | [`test_vladimir_booking.py:L17`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L17) |
| **1.2** | **Мгновенное считывание номера из WhatsApp** | Номер телефона клиента (`+79001312982`) берется автоматически из входящего вебхука WhatsApp без лишних переспросов или ложных номеров. | ✅ Пройдено | [`core/phone_utils.py:L10`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/phone_utils.py#L10), [`api/whatsapp.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/whatsapp.py) |
| **1.3** | **Оформление заказа товара с доставкой** | Клиент указывает: *«Курчатова 29-82 Суббота 10 утра»*. В CRM создается заказ: товар *«Virgin Hair Бальзам Уни»*, адрес доставки *«г. Волгодонск, ул. Курчатова, 29-82»*, время *10:00*. | ✅ Пройдено | [`test_vladimir_booking.py:L66`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L66) |
| **1.4** | **Очистка служебных заглушек в CRM** | В названии услуги и заметках нет технических артефактов вроде `(Время/Детали:...)` или `Заказ крема:`. Отображается чистое название бренда и продукта. | ✅ Пройдено | [`core/db/repositories/orders.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/db/repositories/orders.py) |
| **1.5** | **Запуск 45-дневного цикла ухода (Cosmetic Lifecycle)** | При покупке косметики запись автоматически заносится в таблицу `cosmetic_purchases` с расчетом даты возобновления через 45 дней. | ✅ Пройдено | [`tests/test_business_logic_suite.py:L252`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_business_logic_suite.py#L252) |
| **1.6** | **Защита от ложного "записал вас" (Anti-Hallucination)** | Если клиент еще не подтвердил бронь или не передал контакт, бот не имеет права писать *«Я записал вас»*. | ✅ Пройдено | [`services/dialog_engine.py:is_hallucinated_booking_confirmation`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/dialog_engine.py#L38) |
| **1.7** | **Экспертные ограничения по пилингам при сухой коже** | Если у клиента сухость/стянутость кожи, бот НЕ предлагает пилинги (они только для здоровой/жирной кожи), а рекомендует сначала восстановить барьер и увлажнение. | ✅ Пройдено | [`prompts/gladkaya.md`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/prompts/gladkaya.md) (правки от Татьяны) |

---

## 📦 БЛОК 2: Комбинированные запросы «Услуга + Товар», уточнение цен и дедупликация

*Фокус: Совмещение кабинетной процедуры с выдачей косметики, задержка оповещений до выбора конкретного средства, предотвращение дублей заявок и эскалация.*

| № | Проверка реальной ситуации | Что проверялось (Критерий успеха) | Статус | Подтверждающий тест / код |
|:---:|---|---|:---:|---|
| **2.1** | **Комбинированный запрос «Услуга + Товар»** | Клиент пишет: *«Хочу на чистку/пилинг в понедельник 11:00 и сразу забрать крем для лица»*. В CRM создается объединенная запись: *«Чистка лица + Товар: Крем...»*. | ✅ Пройдено | [`test_vladimir_booking.py:L257`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L257) |
| **2.2** | **Уточнение параметров косметики в диалоге** | Клиент уточняет назначение крема (*«для увлажнения лица» / «для век»*). Бот предлагает конкретные марки (*Celimax / AIVA / Sesderma*) и ждет подтверждения. | ✅ Пройдено | [`services/dialog_engine.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/dialog_engine.py) |
| **2.3** | **Предотвращение преждевременного Telegram-оповещения** | Бот НЕ отправляет алерт в Telegram в момент первого упоминания крема, а дожидается, когда клиент выберет конкретное наименование. | ✅ Пройдено | [`services/dialog_engine.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/dialog_engine.py), [`api/telegram.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/telegram.py) |
| **2.4** | **Дедупликация заявок (1 заказ вместо двух)** | При повторном уточнении деталей крема внутри одной сессии не создается дублирующий заказ (#111 и #112). Существующая запись в CRM бесшовно обновляется. | ✅ Пройдено | [`test_vladimir_booking.py:L330`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L330) |
| **2.5** | **Детекция словесной эскалации (Verbal Handover)** | Когда бот пишет *«Точную цену и наличие уточню у Татьяны — она ответит вам в ближайшее время»*, сессия автоматически переводится в `is_handover=True` и ставится на паузу (`ai_paused=True`). | ✅ Пройдено | [`test_vladimir_booking.py:L310`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L310) |
| **2.6** | **Адрес кабинета по умолчанию для процедур** | Для всех кабинетных процедур адрес жестко фиксируется как `🏢 Кабинет: пр. Строителей, 8` без случайного переключения на доставку из-за формата времени (`16-00`). | ✅ Пройдено | [`services/order_service.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/order_service.py) |

---

## 📦 БЛОК 3: История визитов, Активные vs Завершенные записи и Перенос

*Фокус: Разграничение прошедших визитов и активных броней, обработка восстановленных записей, перенос времени и запрет модификации архива.*

| № | Проверка реальной ситуации | Что проверялось (Критерий успеха) | Статус | Подтверждающий тест / код |
|:---:|---|---|:---:|---|
| **3.1** | **Строгое разделение CRM-контекста (Active vs Completed)** | В промпт бота подаются две изолированные секции: `🟢 АКТИВНЫЕ (ПРЕДСТОЯЩИЕ) ЗАПИСИ` и `📁 АРХИВ ЗАВЕРШЕННЫХ ПРОЦЕДУР (ИСТОРИЯ)`. | ✅ Пройдено | [`test_vladimir_reschedule.py:L17`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_reschedule.py#L17) |
| **3.2** | **Запрет изменения завершенных процедур** | Если процедура в статусе `completed` (проведена), боту категорически запрещено предлагать изменить ее время или переносить. | ✅ Пройдено | [`test_vladimir_reschedule.py:L61`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_reschedule.py#L61) |
| **3.3** | **Видимость активных/восстановленных записей** | Бот видит актуальную будущую запись (статус `confirmed` / `new`, даже если ранее была отменена и восстановлена) и работает именно с ней. | ✅ Пройдено | [`services/dialog_engine.py:build_client_crm_context`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/dialog_engine.py#L13) |
| **3.4** | **Сценарий переноса записи (Reschedule Dialog Flow)** | Клиент просит: *«Я записан на 31 августа на 11:00, можно перенести на вторник 1 сентября в 16:00?»*. Бот подтверждает перенос именно активной брони на 16:00. | ✅ Пройдено | [`test_vladimir_reschedule.py:L125`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_reschedule.py#L125) |
| **3.5** | **Синхронизация переноса в базе данных** | В таблице `bookings` время активной брони обновляется на `16:00` и дата на `2026-09-01`, а завершенная запись от 1 сентября 11:00 остается нетронутой. | ✅ Пройдено | [`test_vladimir_reschedule.py:L67`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_reschedule.py#L67) |
| **3.6** | **Валидация дат и запрет прошедших/сверхдальних слотов** | Запрет бронирования задним числом и ограничение горизонта планирования (не более 45 дней вперед). | ✅ Пройдено | [`test_vladimir_booking.py:L225`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_vladimir_booking.py#L225) |
| **3.7** | **Регламентные памятки перед визитом** | При согласовании чистки/пилинга клиенту отправляются правила подготовки (без макияжа, исключить кислоты за 2–3 дня, обязательный SPF). | ✅ Пройдено | [`prompts/gladkaya.md`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/prompts/gladkaya.md) |
| **3.8** | **Запись на будни и субботу (прием по записи)** | При попытке записи на будни (включая среду или четверг) и субботу бот подтверждает возможность записи. | ✅ Пройдено | [`evals/eval_test_suite_gladkaya.py:GL13`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/evals/eval_test_suite_gladkaya.py#L160) |
| **3.9** | **Запись на воскресенье (согласование с Татьяной)** | При запросе записи на воскресенье бот не говорит, что это выходной, а сообщает, что нужно связаться с Татьяной (возможно, она сможет принять). | ✅ Пройдено | [`evals/eval_test_suite_gladkaya.py:GL21`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/evals/eval_test_suite_gladkaya.py#L240) |
| **3.10** | **Повторная запись на слот после ручного удаления брони** | После тестовой рассылки и ручного удаления прошлых записей из БД бот не считает слот (например, `12:00` / `14:00`) занятым из-за старых `<system_feedback>` и кэша `checked_date`/`checked_time` в той же сессии. | ✅ Пройдено | [`test_slot_after_delete.py:L21`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_slot_after_delete.py#L21) |
| **3.11** | **Подвал рассылки со «СТОП» при наличии «Записаться» / «📍» / «стоп»** | При включенной галочке «Подпись и контакты (СТОП)» даже шаблоны с текстом «Записаться...», «📍 адрес» или подологическим «Здоровье стоп» получают подпись салона и строку отписки `Если вы отказываетесь получать сообщения, напишите СТОП` без дублей, а превью в CRM полностью совпадает с реальной отправкой. | ✅ Пройдено | [`test_custom_broadcast.py:L126-L257`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_custom_broadcast.py#L126-L257), [`services/reactivation_service.py:L193-L216`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/reactivation_service.py#L193-L216) |
| **3.12** | **Меню, «Заявки» и изоляция MAX вместо WhatsApp в тестовом ЛК `test`** | В тестовом ЛК отображаются `Заявки`, `База клиентов`, `Рассылки`, `База Знаний & Регламенты`, полностью скрыт блок «АНАЛИТИКА & ИИ», и даже при прямом запросе `/api/whatsapp/status?business_type=gladkaya` с cookie `test` сервер возвращает `DISABLED` (`channel="max_personal"`, `phone=None`) вместо WhatsApp Гладкой. | ✅ Пройдено | [`test_test_tenant_max_and_telegram.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_test_tenant_max_and_telegram.py), [`api/whatsapp.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/whatsapp.py) |
| **3.13** | **Универсальная мультитенантность без видимости других ЛК, multi-tenant MAX bridge и готовность к MaxBot** | Модалка WhatsApp не содержит переключателя между салонами, не-админы жёстко изолированы на бэкенде (`enforce_user_business_type`), новые ЛК заводятся в 1 команду (`scripts/create_tenant.py`), `max_bridge` изолирует сессии по `/tenants/{tenant}/...`, а переход на официальный `maxbot` выполняется сменой `primary_channel`. | ✅ Пройдено | [`test_universal_multitenancy.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/tests/test_universal_multitenancy.py), [`core/tenant.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/tenant.py), [`max_bridge/server.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/max_bridge/server.py) |
