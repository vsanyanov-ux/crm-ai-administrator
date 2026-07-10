let sessionId = localStorage.getItem('demo_session_id');
if (!sessionId) {
    sessionId = 'session_' + Math.random().toString(36).substr(2, 9);
    localStorage.setItem('demo_session_id', sessionId);
}

// Текущий активный бизнес
let currentBusiness = 'pizza';

// Массив выбранных элементов (корзины)
let cart = [];

// Глобальная база данных по бизнесам
const businessesDatabase = {
    pizza: {
        title: "Pizza Bella — Доставка итальянской пиццы",
        address: "ул. Карла Маркса, 21",
        time: "ежедневно, 10:00–22:00",
        currency: "₽",
        cartLabel: "Корзина",
        cartIcon: "fa-basket-shopping",
        cartTitle: "Ваша корзина",
        cartEmpty: "Ваша корзина пуста.<br>Добавьте вкусные блюда из меню!",
        cartTotalLabel: "Итого к оплате:",
        checkoutText: "Оформить через ИИ-ассистента",
        sectionTitle: "Наше меню",
        sectionDesc: "Традиционные рецепты итальянской кухни",
        botName: "ИИ-Консультант",
        botSubtitle: "Оформление заказа 24/7",
        botIcon: "fa-robot",
        welcomeMessage: "Здравствуйте! Вас приветствует цифровой администратор пиццерии 'Pizza Bella'. 🍕 Что бы вы хотели заказать? У нас есть легендарные Маргарита (600р) и Пепперони (700р)!",
        logoHtml: `<img src="https://static.tildacdn.com/tild6162-6534-4362-b766-346130356361/pizza-logo.png" alt="Pizza Bella" class="header-logo-img">`,
        navLinks: [
            { text: "Пицца", active: true },
            { text: "Блины", active: false },
            { text: "Снеки", active: false },
            { text: "Напитки", active: false },
            { text: "Соусы", active: false }
        ],
        menu: {
            101: { name: "Маргарита (30см)", price: 600, desc: "Томатный соус, нежная моцарелла, свежий базилик, итальянские травы.", img: "images/margherita.png", icon: "fa-pizza-slice", gradient: "linear-gradient(135deg, #ff9d00 0%, #ff5100 100%)" },
            102: { name: "Пепперони (30см)", price: 700, desc: "Томатный соус, моцарелла, пикантные колбаски пепперони, орегано.", img: "images/pepperoni.png", icon: "fa-pizza-slice", gradient: "linear-gradient(135deg, #ff2a00 0%, #990000 100%)" },
            501: { name: "Блины с ветчиной и сыром", price: 250, desc: "Тонкие домашние блины с начинкой из сочной ветчины и плавленного сыра.", img: "images/bliny.png", icon: "fa-stroopwafel", gradient: "linear-gradient(135deg, #ffc048 0%, #ffdd59 100%)" },
            601: { name: "Сырные палочки (снеки)", price: 200, desc: "Хрустящие палочки из моцареллы в панировке, обжаренные до золотистой корочки.", img: "images/cheese_sticks.png", icon: "fa-cheese", gradient: "linear-gradient(135deg, #ffd32a 0%, #ffc048 100%)" },
            301: { name: "Кока-Кола (0.5л)", price: 150, desc: "Классический газированный освежающий напиток в пластиковой бутылке.", img: "images/cola.png", icon: "fa-bottle-water", gradient: "linear-gradient(135deg, #ff4d4d 0%, #c30000 100%)" },
            202: { name: "Чесночный соус", price: 50, desc: "Фирменный белый соус с чесноком и свежей зеленью для пышных бортиков пиццы.", img: "images/garlic_sauce.png", icon: "fa-jar", gradient: "linear-gradient(135deg, #d2dae2 0%, #808e9b 100%)" }
        }
    },
    cyberschool: {
        title: "Новое поколение — Детская международная школа программирования",
        address: "пр-т Строителей, 2Б (IT-Центр)",
        time: "Сб-Вс, 09:00–19:00",
        currency: "₽",
        cartLabel: "Выбрать",
        cartIcon: "fa-rocket",
        cartTitle: "Выбранные направления",
        cartEmpty: "Вы не выбрали курсы.<br>Добавьте направления для записи на пробный урок!",
        cartTotalLabel: "Курсов выбрано:",
        checkoutText: "Записаться на пробный урок через ИИ",
        sectionTitle: "Программы обучения",
        sectionDesc: "Развивающие курсы программирования и цифрового творчества для детей от 7 до 16 лет",
        botName: "Кибер-Ассистент",
        botSubtitle: "Запись на пробный урок 24/7",
        botIcon: "fa-user-astronaut",
        welcomeMessage: "Здравствуйте! Вас приветствует ИИ-ассистент кибершколы 'Новое поколение'. 🚀 Я помогу вам подобрать подходящий курс программирования для вашего ребенка, отвечу на вопросы о занятиях и запишу на бесплатный пробный урок! Какой курс вас интересует или сколько лет вашему ребенку?",
        logoHtml: `<div class="header-logo-text-cyber"><i class="fa-solid fa-terminal"></i> Новое<strong class="neon-cyan-text"> поколение</strong></div>`,
        navLinks: [
            { text: "Курсы", active: true },
            { text: "Расписание", active: false },
            { text: "О школе", active: false },
            { text: "Контакты", active: false }
        ],
        menu: {
            101: { name: "Scratch-программирование (7-9 лет)", price: 3800, desc: "Основы программирования в игровой визуальной среде. Создание первых игр и анимаций.", img: "images/scratch.png", icon: "fa-cat", gradient: "linear-gradient(135deg, #4a69bd 0%, #1e3799 100%)" },
            102: { name: "Логика в Minecraft (8-10 лет)", price: 4000, desc: "Изучение алгоритмов, циклов и логических блоков внутри популярной игры Minecraft Education.", img: "images/minecraft.png", icon: "fa-cube", gradient: "linear-gradient(135deg, #78e08f 0%, #38ef7d 100%)" },
            103: { name: "Робототехника и Arduino (9-12 лет)", price: 4500, desc: "Конструирование роботов, основы схемотехники, пайка и программирование микросхем.", img: "images/robotics.png" , icon: "fa-microchip", gradient: "linear-gradient(135deg, #079992 0%, #38ada9 100%)" },
            104: { name: "Программирование Python (10-14 лет)", price: 4800, desc: "Изучение синтаксиса Python, переменных, структур данных. Разработка текстовых чат-ботов.", img: "images/python.png" , icon: "fa-brands fa-python", gradient: "linear-gradient(135deg, #f8c291 0%, #e55039 100%)" },
            105: { name: "Web-дизайн HTML/CSS (11-15 лет)", price: 4200, desc: "Создание собственных веб-страниц, основы адаптивной верстки и UX/UI дизайна сайтов.", img: "images/web.png" , icon: "fa-globe", gradient: "linear-gradient(135deg, #60a3bc 0%, #0a3d62 100%)" },
            106: { name: "Создание игр на Unity 3D (12-16 лет)", price: 5200, desc: "Разработка трехмерных игр на профессиональном движке Unity с написанием кода на C#.", img: "images/unity.png" , icon: "fa-gamepad", gradient: "linear-gradient(135deg, #82589f 0%, #5f27cd 100%)" }
        }
    },
    realty: {
        title: "Салита — Центр недвижимости",
        address: "ул. Ленина, 65",
        time: "Пн-Пт 09:00–17:30",
        currency: "₽",
        cartLabel: "Выбрать",
        cartIcon: "fa-building",
        cartTitle: "Выбранные объекты",
        cartEmpty: "Вы не выбрали объекты или услуги.<br>Добавьте варианты, чтобы записаться на просмотр или консультацию!",
        cartTotalLabel: "Выбрано позиций:",
        checkoutText: "Записаться на просмотр / встречу через ИИ",
        sectionTitle: "Каталог недвижимости и услуг",
        sectionDesc: "Профессиональный подбор жилья, одобрение ипотеки, срочный выкуп и юридическое сопровождение сделок в Волгодонске",
        botName: "ИИ-Брокер Салита",
        botSubtitle: "Брокер по недвижимости 24/7",
        botIcon: "fa-house-chimney",
        welcomeMessage: "Здравствуйте! Вас приветствует ИИ-брокер Центра недвижимости «Салита». 🏢 Расскажите, какой объект или услуга вас интересует? Каковы ваши пожелания по бюджету, цель покупки (для себя или инвестиции) и планируете ли вы ипотеку? Я с удовольствием отвечу на все вопросы и мгновенно передам ваши пожелания дежурному брокеру!",

        logoHtml: `<div class="header-logo-text-realty" style="font-family: 'Montserrat', sans-serif; display: flex; flex-direction: column; line-height: 0.95;"><span style="color: #1e3d59; font-weight: 900; font-size: 1.5rem; letter-spacing: 1px;">САЛИТА</span><span style="color: #c5a880; font-size: 0.65rem; font-weight: 800; letter-spacing: 1px; text-transform: uppercase;">Центр недвижимости</span></div>`,
        navLinks: [
            { text: "Каталог", active: true },
            { text: "О компании", active: false },
            { text: "Ипотека", active: false },
            { text: "Контакты", active: false }
        ],
        menu: {
            101: { name: "Консультация по ипотеке", price: 0, desc: "Подбор выгодных кредитных программ в банках-партнерах, расчет платежа и помощь в одобрении ипотеки.", img: "images/mortgage.png", icon: "fa-percent", gradient: "linear-gradient(135deg, #1e3d59 0%, #17b978 100%)" },
            102: { name: "Подбор квартиры или дома", price: 0, desc: "Анализ рынка Волгодонска, выбор лучших предложений от собственников и застройщиков, организация показов.", img: "images/new_build.png", icon: "fa-magnifying-glass-chart", gradient: "linear-gradient(135deg, #0f172a 0%, #c5a880 100%)" },
            103: { name: "Оценка стоимости недвижимости", price: 3000, desc: "Выезд нашего эксперта для точной оценки рыночной стоимости вашей квартиры перед продажей.", img: "images/valuation.png", icon: "fa-calculator", gradient: "linear-gradient(135deg, #34495e 0%, #7f8c8d 100%)" },
            104: { name: "Просмотр квартиры в ЖК 'Молодежный'", price: 0, desc: "Показ квартир в ЖК 'Молодежный'. Удобные планировки, качественная отделка, благоустроенная территория.", img: "images/apt1.png", icon: "fa-key", gradient: "linear-gradient(135deg, #1e3d59 0%, #c5a880 100%)" },
            105: { name: "Просмотр квартиры в ЖК 'Звездный'", price: 0, desc: "Показ видовых квартир в современном ЖК 'Звездный'. Развитая инфраструктура, благоустроенный двор, детские площадки.", img: "images/apt2.png", icon: "fa-house-user", gradient: "linear-gradient(135deg, #1e3d59 0%, #b3956d 100%)" },
            106: { name: "Сопровождение сделки купли-продажи", price: 15000, desc: "Полная юридическая проверка участников и объекта недвижимости, составление договоров купли-продажи, безопасные расчеты.", img: "images/legal.png", icon: "fa-gavel", gradient: "linear-gradient(135deg, #2c3e50 0%, #bdc3c7 100%)" },
            107: { name: "Срочный выкуп недвижимости", price: 0, desc: "Срочный выкуп квартир, домов и участков до 90% от рыночной стоимости всего за 2 дня с гарантией.", img: "images/buyout.png", icon: "fa-handshake", gradient: "linear-gradient(135deg, #d35400 0%, #e67e22 100%)" }
        }
    },
    salon: {
        title: "Vogue Beauty & Spa — Салон красоты премиум класса",
        address: "ул. Молодежная, 1А",
        time: "ежедневно, 09:00–21:00",
        currency: "₽",
        cartLabel: "Выбрать",
        cartIcon: "fa-wand-magic-sparkles",
        cartTitle: "Выбранные процедуры",
        cartEmpty: "Вы не выбрали процедуры.<br>Добавьте услуги, чтобы записаться к мастеру красоты!",
        cartTotalLabel: "Процедур выбрано:",
        checkoutText: "Забронировать время через ИИ-ассистента",
        sectionTitle: "Бьюти-услуги",
        sectionDesc: "Премиальный уход, современные бьюти-тренды и заботливые мастера салона Vogue",
        botName: "Бьюти-Куратор Vogue",
        botSubtitle: "Онлайн бронирование 24/7",
        botIcon: "fa-wand-magic-sparkles",
        welcomeMessage: "Добрый день! Вас приветствует ИИ-куратор премиум-салона красоты 'Vogue'. ✨ Пожалуйста, расскажите, на какие бьюти-процедуры вы бы хотели записаться и в какой день/время вам будет удобно? Также вы можете выбрать любимого мастера!",
        logoHtml: `<div class="header-logo-text-luxury">VOGUE <span class="sub-logo">beauty & spa</span></div>`,
        navLinks: [
            { text: "Процедуры", active: true },
            { text: "Мастера", active: false },
            { text: "Акции", active: false },
            { text: "Отзывы", active: false }
        ],
        menu: {
            101: { name: "Стрижка женская и укладка", price: 2000, desc: "Индивидуальный подбор формы стрижки от топ-стилистов, бережный уход и салонная укладка.", img: "images/haircut.png", icon: "fa-scissors", gradient: "linear-gradient(135deg, #d1ccc0 0%, #84817a 100%)" },
            102: { name: "Маникюр с покрытием гель-лак", price: 1800, desc: "Аппаратный или комбинированный маникюр, выравнивание ногтевой пластины и премиум покрытие.", img: "images/manicure.png", icon: "fa-hand", gradient: "linear-gradient(135deg, #ffb8b8 0%, #ff7675 100%)" },
            103: { name: "Вечерний макияж и прическа", price: 3000, desc: "Профессиональный макияж для праздников, фотосессий и свадеб. Изысканная прическа в подарок.", img: "images/makeup.png", icon: "fa-face-smile-wink", gradient: "linear-gradient(135deg, #fd79a8 0%, #e84393 100%)" },
            104: { name: "Сложное окрашивание волос", price: 5000, desc: "Трендовые техники Airtouch, Шатуш, Балаяж. Глубокое восстановление структуры и сияние волос.", img: "images/coloring.png", icon: "fa-brush", gradient: "linear-gradient(135deg, #ffeaa7 0%, #fdcb6e 100%)" },
            105: { name: "Аппаратный уход за лицом (косметология)", price: 2500, desc: "Очищающий и омолаживающий уход с сыворотками, массаж лица и ультразвуковой микропилинг.", img: "images/facial.png", icon: "fa-heart", gradient: "linear-gradient(135deg, #a8e6cf 0%, #56ab2f 100%)" },
            106: { name: "Наращивание ресниц (классика / 2D)", price: 2200, desc: "Создание выразительного взгляда гипоаллергенными ультратонкими ресничками от лешмейкеров.", img: "images/lashes.png", icon: "fa-eye", gradient: "linear-gradient(135deg, #fab1a0 0%, #ff7675 100%)" }
        }
    },
    assistant: {
        title: "AI Academy — Курс по нейросетям для бизнеса",
        address: "Онлайн",
        time: "Круглосуточно 24/7",
        currency: "₽",
        cartLabel: "Выбрать",
        cartIcon: "fa-graduation-cap",
        cartTitle: "Выбранные модули обучения",
        cartEmpty: "Вы не выбрали ни одного модуля.<br>Добавьте модули курса для записи на обучение!",
        cartTotalLabel: "Выбрано модулей:",
        checkoutText: "Записаться на вебинар через ИИ",
        sectionTitle: "Программы курса",
        sectionDesc: "Обучение внедрению нейросетей в повседневную работу сотрудников компаний",
        botName: "AI-Наставник",
        botSubtitle: "Корпоративное обучение",
        botIcon: "fa-user-tie",
        welcomeMessage: "Здравствуйте! Я — ваш AI-наставник. 🎓 Хотите узнать, как нейросети могут ускорить вашу работу в 10 раз? Расскажите о вашей должности, и я подберу подходящую программу курса по ИИ и запишу вас на ближайший вебинар!",
        logoHtml: `<div class="header-logo-text-cyber"><i class="fa-solid fa-brain"></i> AI<strong class="neon-cyan-text"> Академия</strong></div>`,
        navLinks: [
            { text: "Программа курса", active: true },
            { text: "Спикеры", active: false },
            { text: "О вебинаре", active: false },
            { text: "Контакты", active: false }
        ],
        menu: {
            101: { name: "Введение в AI для бизнеса", price: 0, desc: "Базовый модуль: что такое ИИ-агенты, как правильно писать промпты и применять ChatGPT в ежедневных задачах.", img: "images/ai_basic.png", icon: "fa-lightbulb", gradient: "linear-gradient(135deg, #f1c40f 0%, #f39c12 100%)" },
            102: { name: "ИИ для руководителей", price: 0, desc: "Оптимизация бизнес-процессов, управление командами и контроль исполнения задач с помощью AI-инструментов.", img: "images/ai_manager.png", icon: "fa-briefcase", gradient: "linear-gradient(135deg, #3498db 0%, #2980b9 100%)" },
            103: { name: "ИИ для маркетинга и продаж", price: 0, desc: "Генерация контента, креативов, анализ целевой аудитории и автоматизация продаж с помощью нейросетей.", img: "images/ai_marketing.png", icon: "fa-bullhorn", gradient: "linear-gradient(135deg, #9b59b6 0%, #8e44ad 100%)" },
            104: { name: "ИИ для разработчиков", price: 0, desc: "Ускорение написания кода, поиск багов, архитектурные решения и код-ревью с использованием Copilot и LLM.", img: "images/ai_dev.png", icon: "fa-code", gradient: "linear-gradient(135deg, #1abc9c 0%, #16a085 100%)" }
        }
    }
};

// Инициализация при старте страницы
document.getElementById('session-id').innerText = sessionId;
switchBusiness('pizza'); // Инициализируем пиццерию по умолчанию
fetchOrders();

// ==========================================================================
// ЛОГИКА ПЕРЕКЛЮЧЕНИЯ БИЗНЕСОВ (ДЕМО-СТЕНДОВ)
// ==========================================================================

function switchBusiness(businessType) {
    if (!businessesDatabase[businessType]) return;
    
    currentBusiness = businessType;
    
    // Обновляем класс темы на body
    document.body.className = `theme-${businessType}`;
    
    // Обновляем активную вкладку в переключателе
    document.querySelectorAll('.business-tab').forEach(tab => {
        tab.classList.remove('active');
    });
    const activeTab = document.getElementById(`tab-btn-${businessType}`);
    if (activeTab) activeTab.classList.add('active');
    
    const db = businessesDatabase[businessType];
    
    // Обновляем метаданные сайта
    document.title = db.title;
    document.getElementById('top-address-text').innerText = db.address;
    document.getElementById('top-time-text').innerText = db.time;
    document.getElementById('logo-container').innerHTML = db.logoHtml;
    
    // Обновляем заголовки секции
    document.getElementById('menu-section-title').innerText = db.sectionTitle;
    document.getElementById('menu-section-desc').innerText = db.sectionDesc;
    
    // Обновляем навигационные ссылки
    const navContainer = document.getElementById('nav-links');
    navContainer.innerHTML = '';
    db.navLinks.forEach(link => {
        const a = document.createElement('a');
        a.href = '#';
        a.className = link.active ? 'active' : '';
        a.innerText = link.text;
        navContainer.appendChild(a);
    });
    
    // Перерисовываем каталог
    renderCatalog(db.menu);
    
    // Обновляем UI корзины под данный бизнес
    document.getElementById('cart-btn-label').innerText = db.cartLabel;
    const cartIcon = document.getElementById('cart-btn-icon');
    cartIcon.className = `fa-solid ${db.cartIcon}`;
    
    document.getElementById('cart-title').innerHTML = `<i class="fa-solid ${db.cartIcon}"></i> ${db.cartTitle}`;
    document.getElementById('cart-total-label').innerText = db.cartTotalLabel;
    document.getElementById('cart-currency').innerText = db.currency;
    document.getElementById('checkout-btn-text').innerText = db.checkoutText;
    
    // Сбрасываем корзину
    cart = [];
    updateCartUI();
    
    // Сбрасываем сессию на бэкенде при переключении бизнеса
    fetch('/api/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId })
    }).catch(err => console.error('Ошибка сброса сессии:', err));
    
    // Обновляем чат-виджет (аватарку, имя, приветствие)
    document.getElementById('chat-avatar-icon').className = `fa-solid ${db.botIcon}`;
    document.getElementById('chat-bot-name').innerText = db.botName;
    document.getElementById('chat-bot-subtitle').innerText = db.botSubtitle;
    
    // Очищаем сообщения и добавляем первое приветственное
    const messagesContainer = document.getElementById('chat-messages');
    messagesContainer.innerHTML = `
        <div class="message assistant">
            <div class="message-content">
                ${db.welcomeMessage}
            </div>
            <div class="message-time">Только что</div>
        </div>
    `;
    
    // Обновляем консоль и CRM заголовки
    updateCRMHeaders(businessType);
    
    // Обновляем список заказов в CRM (отфильтрованных под текущий бизнес)
    fetchOrders();
    
    // Обновляем базу спящих клиентов для реактивации
    fetchReactivationClients(businessType);
    
    // Устанавливаем дефолтный промпт рассылки
    const promptTextarea = document.getElementById('reactivation-prompt');
    if (promptTextarea) {
        if (businessType === 'salon') {
            promptTextarea.value = "Активировать спящих клиентов к июльским акциям салона «Форма». Напомнить про неиспользованный депозит, предложить скидку 15% при посещении вдвоем, оформление бровей в подарок при любой услуге или маникюр за 999р при педикюре.";
        } else {
            promptTextarea.value = "Напомнить родителю про его неиспользованный депозит, предложить летний интенсив по Minecraft со скидкой 10% для возраста ребенка и записать на пробный урок на субботу.";
        }
    }
    
    // Добавляем лог о переключении стенда
    addLog('Система', `Демо-стенд переключен на сферу: <strong>${getFriendlyBusinessName(businessType)}</strong>. Контекст ИИ обновлен.`, 'system');
}

function getFriendlyBusinessName(type) {
    if (type === 'pizza') return 'Пиццерия';
    if (type === 'cyberschool') return 'Кибершкола';
    if (type === 'realty') return 'Агентство недвижимости';
    if (type === 'salon') return 'Салон красоты';
    if (type === 'assistant') return 'AI Академия';
    return type;
}

function updateCRMHeaders(type) {
    const thClient = document.getElementById('th-client');
    const thDetails = document.getElementById('th-details');
    const thItems = document.getElementById('th-items');
    const crmTitle = document.getElementById('crm-table-title');
    const crmTabLabel = document.getElementById('crm-tab-label');

    if (type === 'pizza') {
        thClient.innerText = 'Клиент / Телефон';
        thDetails.innerText = 'Адрес доставки';
        thItems.innerText = 'Заказ';
        crmTitle.innerHTML = '<i class="fa-solid fa-list-check"></i> Заказы во FrontPad (Эмуляция API)';
        crmTabLabel.innerHTML = 'Панель FrontPad';
    } else if (type === 'cyberschool') {
        thClient.innerText = 'Родитель / Телефон';
        thDetails.innerText = 'Детали записи (Ребенок, Возраст, Время)';
        thItems.innerText = 'Выбранный курс';
        crmTitle.innerHTML = '<i class="fa-solid fa-graduation-cap"></i> Заявки кибершколы (CRM)';
        crmTabLabel.innerHTML = 'CRM Лиды';
    } else if (type === 'realty') {
        thClient.innerText = 'Клиент / Телефон';
        thDetails.innerText = 'Параметры лида (Бюджет, Цель, Ипотека)';
        thItems.innerText = 'Выбранный объект';
        crmTitle.innerHTML = '<i class="fa-solid fa-building-user"></i> Заявки АН Салита (CRM)';
        crmTabLabel.innerHTML = 'Сделки & Лиды';

    } else if (type === 'salon') {
        thClient.innerText = 'Клиент / Телефон';
        thDetails.innerText = 'Время / Мастер';
        thItems.innerText = 'Бьюти-процедура';
        crmTitle.innerHTML = '<i class="fa-solid fa-heart"></i> Бронирования Vogue (CRM)';
        crmTabLabel.innerHTML = 'Записи салона';
    } else if (type === 'assistant') {
        thClient.innerText = 'Сотрудник / Контакты';
        thDetails.innerText = 'Должность / Вопросы';
        thItems.innerText = 'Модуль обучения';
        crmTitle.innerHTML = '<i class="fa-solid fa-users-gear"></i> Записи на вебинар (CRM)';
        crmTabLabel.innerHTML = 'CRM Обучение';
    }
}

// ==========================================================================
// ЛОГИКА ДИНАМИЧЕСКОГО КАТАЛОГА И КОРЗИНЫ
// ==========================================================================

function renderCatalog(menu) {
    const grid = document.getElementById('menu-grid');
    grid.innerHTML = '';
    
    Object.keys(menu).forEach(sku => {
        const item = menu[sku];
        const card = document.createElement('div');
        card.className = 'pizza-card';
        card.setAttribute('data-sku', sku);
        
        // Кнопка добавления / выбора
        const btnIcon = currentBusiness === 'pizza' ? 'fa-plus' : 'fa-check';
        const btnText = currentBusiness === 'pizza' ? 'В корзину' : 'Выбрать';
        const priceSuffix = currentBusiness === 'pizza' ? ' ₽' : (item.price === 0 ? '' : ' ₽');
        const priceLabel = item.price === 0 ? 'Бесплатно' : `${item.price}${priceSuffix}`;
        
        card.innerHTML = `
            <div class="pizza-card-img-holder">
                <img src="${item.img}" alt="${item.name}" class="pizza-img" onerror="handleImageError(this)">
                <div class="img-fallback-gradient" style="background: ${item.gradient || 'var(--primary-color)'};">
                    <i class="fa-solid ${item.icon}"></i>
                </div>
            </div>
            <div class="pizza-info">
                <span class="pizza-sku">SKU: ${sku}</span>
                <h3>${item.name}</h3>
                <p class="pizza-desc">${item.desc}</p>
                <div class="pizza-price-action">
                    <span class="price-val">${priceLabel}</span>
                    <button class="btn-add-cart" onclick="addToCart(${sku})">
                        <i class="fa-solid ${btnIcon}"></i> ${btnText}
                    </button>
                </div>
            </div>
        `;
        grid.appendChild(card);
    });
}

function handleImageError(img) {
    img.style.display = 'none';
    const fallback = img.parentNode.querySelector('.img-fallback-gradient');
    if (fallback) {
        fallback.style.display = 'flex';
    }
}

function toggleCartPanel() {
    const panel = document.getElementById('cart-panel');
    panel.classList.toggle('open');
    addLog('Система', 'Окно выбора на сайте переключено.', 'system');
}

function addToCart(sku) {
    const db = businessesDatabase[currentBusiness];
    const item = db.menu[sku];
    if (!item) return;
    
    const existing = cart.find(x => x.sku === sku);
    if (existing) {
        if (currentBusiness === 'pizza') {
            existing.kol += 1;
        } else {
            showToast(`"${item.name}" уже выбрано!`);
            return;
        }
    } else {
        cart.push({
            sku: sku,
            kol: 1,
            name: item.name,
            price: item.price
        });
    }
    
    updateCartUI();
    showToast(`"${item.name}" добавлено!`);
    addLog('Сайт', `Посетитель выбрал: "${item.name}" (SKU: ${sku})`, 'user');
}

function changeQty(sku, delta) {
    const item = cart.find(x => x.sku === sku);
    if (!item) return;
    
    item.kol += delta;
    if (item.kol <= 0) {
        cart = cart.filter(x => x.sku !== sku);
    }
    
    updateCartUI();
}

function updateCartUI() {
    const cartList = document.getElementById('cart-items-list');
    const badge = document.getElementById('cart-item-count');
    const summary = document.getElementById('cart-summary');
    const totalPriceSpan = document.getElementById('cart-total-price');
    const db = businessesDatabase[currentBusiness];
    
    const totalItems = cart.reduce((sum, item) => sum + item.kol, 0);
    badge.innerText = totalItems;
    
    if (cart.length === 0) {
        cartList.innerHTML = `<div class="empty-cart-msg">${db.cartEmpty}</div>`;
        summary.style.display = 'none';
        return;
    }
    
    cartList.innerHTML = '';
    let totalPrice = 0;
    
    cart.forEach(item => {
        const cost = item.price * item.kol;
        totalPrice += cost;
        
        const div = document.createElement('div');
        div.className = 'cart-item';
        
        // Для пиццы выводим счетчик кол-ва. Для других услуг счетчик скрываем (они штучные)
        const controlsHtml = currentBusiness === 'pizza' ? `
            <div class="cart-item-controls">
                <button class="btn-qty" onclick="changeQty(${item.sku}, -1)"><i class="fa-solid fa-minus"></i></button>
                <span class="cart-item-qty">${item.kol}</span>
                <button class="btn-qty" onclick="changeQty(${item.sku}, 1)"><i class="fa-solid fa-plus"></i></button>
            </div>
        ` : `
            <div class="cart-item-controls">
                <button class="btn-qty" onclick="changeQty(${item.sku}, -1)"><i class="fa-solid fa-trash-can"></i></button>
            </div>
        `;
        
        const priceText = item.price === 0 ? 'Бесплатно' : `${item.price} ${db.currency}`;
        const qtyMultiplier = currentBusiness === 'pizza' ? ` × ${item.kol}` : '';
        
        div.innerHTML = `
            <div class="cart-item-info">
                <h4>${item.name}</h4>
                <div class="cart-item-price">${priceText}${qtyMultiplier}</div>
            </div>
            ${controlsHtml}
        `;
        cartList.appendChild(div);
    });
    
    if (currentBusiness === 'cyberschool') {
        // В кибершколе вывод идет как количество выбранных курсов
        totalPriceSpan.innerText = cart.length;
    } else {
        totalPriceSpan.innerText = totalPrice;
    }
    summary.style.display = 'block';
}

function showToast(message) {
    const toast = document.createElement('div');
    toast.className = 'alert-toast';
    toast.innerHTML = `<i class="fa-solid fa-circle-check"></i> ${message}`;
    document.body.appendChild(toast);
    
    setTimeout(() => {
        toast.remove();
    }, 2000);
}

function checkoutFromCart() {
    document.getElementById('cart-panel').classList.remove('open');
    openChat();
    
    addLog('Система', `Синхронизация выбранных позиций с ИИ-администратором (${getFriendlyBusinessName(currentBusiness)})...`, 'system');
    
    const messagesContainer = document.getElementById('chat-messages');
    messagesContainer.innerHTML = '';
    
    appendMessage("Передаю информацию ИИ-ассистенту для оформления...", 'user');
    
    sendMessageInternal("Инициализация чата с корзиной", cart);
}

// ==========================================================================
// ЛОГИКА ЧАТА С ИИ
// ==========================================================================

function toggleChat() {
    const chatBox = document.getElementById('chat-box');
    const chatToggleIcon = document.getElementById('chat-toggle-icon');
    
    if (chatBox.classList.contains('open')) {
        chatBox.classList.remove('open');
        chatToggleIcon.className = 'fa-solid fa-comment-dots';
    } else {
        chatBox.classList.add('open');
        chatToggleIcon.className = 'fa-solid fa-chevron-down';
        addLog('Система', 'Окно чата открыто пользователем.', 'system');
    }
}

function openChat() {
    const chatBox = document.getElementById('chat-box');
    if (!chatBox.classList.contains('open')) {
        toggleChat();
    }
    document.getElementById('chat-input').focus();
}

function handleKeyPress(event) {
    if (event.key === 'Enter') {
        sendMessage();
    }
}

async function sendMessage() {
    const input = document.getElementById('chat-input');
    const messageText = input.value.trim();
    if (!messageText) return;

    input.value = '';
    
    appendMessage(messageText, 'user');
    addLog('Клиент', `Отправил сообщение: "${messageText}"`, 'user');
    
    sendMessageInternal(messageText, null);
}

async function sendMessageInternal(messageText, currentCart) {
    addLog('Система', 'Отправка запроса в YandexGPT...', 'system');
    const loadingId = appendLoadingIndicator();

    try {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                message: messageText,
                session_id: sessionId,
                business_type: currentBusiness,
                cart: currentCart
            })
        });

        removeLoadingIndicator(loadingId);

        if (!response.ok) {
            throw new Error(`Ошибка HTTP: ${response.status}`);
        }

        const data = await response.json();
        
        appendMessage(data.reply, 'assistant', data.kb_chunks);
        addLog('YandexGPT', `Ответил: "${data.reply}"`, 'assistant');
        
        // Логируем источники RAG в девелоперскую консоль
        if (data.kb_chunks && data.kb_chunks.length > 0) {
            const sourceFiles = data.kb_chunks.map(c => `${c.source} (точность: ${Math.min(100, Math.round(c.score * 12 + 40))}%`).join(', ');
            addLog('База Знаний (RAG)', `Использована информация из источников: ${sourceFiles})`, 'system');
        }


        // Проверяем, получен ли оформленный заказ/запись
        if (data.order_details) {
            addLog('Система', 'В ответе ИИ обнаружен готовый JSON! Парсинг данных...', 'system');
            
            const jsonOutput = document.getElementById('json-output');
            jsonOutput.innerText = JSON.stringify(data.order_details, null, 2);
            
            addLog('Система', 'Отправка POST-запроса в CRM API...', 'system');
            
            if (data.order_created) {
                addLog('CRM API', `Запись успешно добавлена в CRM! Ответ: ${JSON.stringify(data.crm_result)}`, 'crm');
                updateStatusBadge('frontpad-status', 'connected', 'Подключен (Успех)');
            } else {
                addLog('CRM API', `Запись сохранена локально в эмуляторе CRM.`, 'crm');
                if (data.crm_result && data.crm_result.mock) {
                    updateStatusBadge('frontpad-status', 'mock', 'Эмуляция (Успех)');
                } else {
                    addLog('Ошибка CRM', `Не удалось отправить в CRM. Ошибка: ${JSON.stringify(data.crm_result)}`, 'error');
                    updateStatusBadge('frontpad-status', 'error', 'Ошибка API');
                }
            }
            
            // Очищаем корзину
            cart = [];
            updateCartUI();
            
            // Обновляем список записей в CRM панели
            fetchOrders();
            
            // Автопереключение на вкладку CRM через 2.5 секунды для WOW-эффекта
            setTimeout(() => {
                switchTab('frontpad');
                addLog('Система', 'Автопереключение на панель CRM для демонстрации созданного лида.', 'system');
            }, 2500);
        }

        // Обновляем статус YandexGPT
        if (data.reply.includes("Ошибка YandexGPT API")) {
            updateStatusBadge('yandex-status', 'error', 'Ошибка API');
        } else {
            if (data.crm_result && data.crm_result.mock) {
                updateStatusBadge('yandex-status', 'mock', 'Эмуляция (Без ключей)');
            } else {
                updateStatusBadge('yandex-status', 'connected', 'Подключен (YandexGPT)');
            }
        }

    } catch (error) {
        removeLoadingIndicator(loadingId);
        appendMessage("Произошла ошибка связи с сервером. Попробуйте еще раз.", 'assistant');
        addLog('Ошибка', `Сбой запроса: ${error.message}`, 'error');
    }
}

function appendMessage(text, sender, kbChunks = []) {
    const messagesContainer = document.getElementById('chat-messages');
    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${sender}`;
    
    const contentDiv = document.createElement('div');
    contentDiv.className = 'message-content';
    contentDiv.innerText = text;
    
    messageDiv.appendChild(contentDiv);
    
    // Если есть источники RAG, отрендерим их
    if (sender === 'assistant' && kbChunks && kbChunks.length > 0) {
        const ragContainer = document.createElement('div');
        ragContainer.className = 'message-rag-sources';
        
        let sourcesHtml = `<div class="rag-toggle" onclick="toggleRagDetail(this)"><i class="fa-solid fa-database"></i> Источники БД (${kbChunks.length}) <i class="fa-solid fa-chevron-down"></i></div>`;
        sourcesHtml += `<div class="rag-details" style="display:none;">`;
        kbChunks.forEach(chunk => {
            const scorePercent = Math.min(100, Math.round(chunk.score * 12 + 40)); // Превращаем сырой скор в наглядный %
            sourcesHtml += `
                <div class="rag-chunk-source">
                    <div style="display:flex; justify-content:space-between; margin-bottom: 2px;">
                        <span class="rag-chunk-file"><i class="fa-solid fa-file-lines"></i> ${chunk.source}</span>
                        <span class="rag-chunk-score">Точность: ${scorePercent}%</span>
                    </div>
                    <p class="rag-chunk-text">"${chunk.text}"</p>
                </div>
            `;
        });
        sourcesHtml += `</div>`;
        ragContainer.innerHTML = sourcesHtml;
        messageDiv.appendChild(ragContainer);
    }
    
    const timeDiv = document.createElement('div');
    timeDiv.className = 'message-time';
    const now = new Date();
    timeDiv.innerText = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    messageDiv.appendChild(timeDiv);
    
    messagesContainer.appendChild(messageDiv);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

function toggleRagDetail(element) {
    const details = element.nextElementSibling;
    const icon = element.querySelector('.fa-chevron-down, .fa-chevron-up');
    if (details.style.display === 'none') {
        details.style.display = 'block';
        if (icon) icon.className = 'fa-solid fa-chevron-up';
    } else {
        details.style.display = 'none';
        if (icon) icon.className = 'fa-solid fa-chevron-down';
    }
}


function appendLoadingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    const loadingDiv = document.createElement('div');
    const uniqueId = 'loading_' + Date.now();
    loadingDiv.className = 'message assistant';
    loadingDiv.id = uniqueId;
    
    loadingDiv.innerHTML = `
        <div class="message-content">
            <div class="loading-dots">
                <span></span>
                <span></span>
                <span></span>
            </div>
        </div>
    `;
    
    messagesContainer.appendChild(loadingDiv);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    return uniqueId;
}

function removeLoadingIndicator(id) {
    const indicator = document.getElementById(id);
    if (indicator) {
        indicator.remove();
    }
}

function addLog(source, text, type) {
    const logScreen = document.getElementById('log-screen');
    const logEntry = document.createElement('div');
    logEntry.className = `log-entry ${type}`;
    
    const now = new Date();
    const timeStr = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    
    logEntry.innerHTML = `[${timeStr}] <strong>[${source}]</strong>: ${text}`;
    logScreen.appendChild(logEntry);
    
    logScreen.scrollTop = logScreen.scrollHeight;
}

function updateStatusBadge(badgeId, status, text) {
    const badge = document.getElementById(badgeId);
    if (badge) {
        badge.className = `info-value status-badge ${status}`;
        badge.innerText = text;
    }
}

async function resetDemo() {
    try {
        const response = await fetch('/api/reset', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                session_id: sessionId
            })
        });

        if (response.ok) {
            const db = businessesDatabase[currentBusiness];
            const messagesContainer = document.getElementById('chat-messages');
            messagesContainer.innerHTML = `
                <div class="message assistant">
                    <div class="message-content">
                        ${db.welcomeMessage}
                    </div>
                    <div class="message-time">Только что</div>
                </div>
            `;
            
            document.getElementById('json-output').innerText = '// Здесь появится JSON с лидом/заказом, когда ИИ соберет данные';
            
            cart = [];
            updateCartUI();
            
            addLog('Система', 'Сессия и корзина сброшены. Диалог очищен.', 'system');
        } else {
            addLog('Система', 'Ошибка сброса сессии.', 'error');
        }
    } catch (e) {
        addLog('Система', `Сбой сброса сессии: ${e.message}`, 'error');
    }
}

// ==========================================================================
// ЛОГИКА ВКЛАДОК И CRM ЭМУЛЯТОРА
// ==========================================================================

function switchTab(tabId) {
    const contents = document.querySelectorAll('.tab-content');
    contents.forEach(content => content.classList.remove('active'));
    
    const buttons = document.querySelectorAll('.tab-btn');
    buttons.forEach(btn => btn.classList.remove('active'));
    
    document.getElementById(`tab-${tabId}`).classList.add('active');
    document.getElementById(`tab-${tabId}-btn`).classList.add('active');
}

async function fetchOrders() {
    try {
        const response = await fetch('/api/orders');
        if (!response.ok) throw new Error('Ошибка сети');
        const orders = await response.json();
        
        // Фильтруем заказы, показывая в CRM только лиды для текущего активного бизнеса
        const filtered = orders.filter(o => o.business_type === currentBusiness);
        renderOrders(filtered);
    } catch (e) {
        console.error('Ошибка загрузки заказов:', e);
    }
}

function renderOrders(orders) {
    const tbody = document.getElementById('orders-tbody');
    const badge = document.getElementById('orders-count');
    
    if (orders.length > 0) {
        badge.innerText = orders.length;
        badge.style.display = 'inline-block';
    } else {
        badge.style.display = 'none';
    }
    
    if (orders.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="5" class="empty-orders-row">Записей пока нет. Пройдите диалог в чате до конца, чтобы они появились здесь по API.</td>
            </tr>
        `;
        return;
    }
    
    tbody.innerHTML = '';
    orders.forEach(order => {
        const tr = document.createElement('tr');
        
        let itemsHtml = '<ul class="order-items-list">';
        order.products.forEach(item => {
            const db = businessesDatabase[currentBusiness];
            const name = db.menu[item.sku] ? db.menu[item.sku].name : `Товар SKU: ${item.sku}`;
            const qtyText = currentBusiness === 'pizza' ? ` — <strong>${item.kol} шт.</strong>` : '';
            itemsHtml += `<li>${name}${qtyText}</li>`;
        });
        itemsHtml += '</ul>';
        
        if (order.descr) {
            itemsHtml += `<div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 0.25rem;">📝 ${order.descr}</div>`;
        }
        
        tr.innerHTML = `
            <td><span class="order-id-badge">#${order.id}</span></td>
            <td>
                <div class="order-client-name">${order.name}</div>
                <div class="order-client-phone">${order.phone}</div>
            </td>
            <td>${order.address}</td>
            <td>${itemsHtml}</td>
            <td><span class="order-status-badge">${order.status}</span></td>
        `;
        
        tbody.appendChild(tr);
    });
}

async function clearOrders() {
    try {
        const response = await fetch('/api/orders/clear', { method: 'POST' });
        if (response.ok) {
            addLog('Система', 'Список заявок в CRM очищен.', 'system');
            fetchOrders();
        }
    } catch (e) {
        addLog('Система', `Ошибка очистки списка CRM: ${e.message}`, 'error');
    }
}

// ==========================================================================
// ЛОГИКА РЕАКТИВАЦИИ КЛИЕНТОВ (OUTBOUND CAMPAIGNS)
// ==========================================================================

let reactivationClients = [];
let simulationConversations = {};
let campaignInProgress = false;

async function fetchReactivationClients(businessType) {
    try {
        const tbody = document.getElementById('reactivation-tbody');
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="5" class="empty-orders-row">Загрузка базы клиентов...</td></tr>';
        }
        
        const response = await fetch(`/api/reactivation/clients?business_type=${businessType}`);
        if (!response.ok) throw new Error('Ошибка загрузки клиентов');
        
        reactivationClients = await response.json();
        renderReactivationClients(reactivationClients);
    } catch (e) {
        console.error('Ошибка загрузки клиентов для реактивации:', e);
        const tbody = document.getElementById('reactivation-tbody');
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="5" class="empty-orders-row" style="color:red;">Не удалось загрузить базу.</td></tr>';
        }
    }
}

function renderReactivationClients(clients) {
    const tbody = document.getElementById('reactivation-tbody');
    if (!tbody) return;
    tbody.innerHTML = '';
    
    if (clients.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-orders-row">База спящих контактов пуста.</td></tr>';
        return;
    }
    
    clients.forEach(c => {
        const tr = document.createElement('tr');
        tr.style.cursor = 'pointer';
        tr.id = `reactivation-row-${c.phone}`;
        tr.onclick = () => {
            if (simulationConversations[c.phone]) {
                loadSimulationConversation(c.phone, c.name);
            } else {
                addLog('Система', `Для клиента ${c.name} рассылка еще не запускалась. Нажмите "Запустить рассылку ИИ".`, 'system');
            }
        };
        
        tr.innerHTML = `
            <td><strong class="client-name">${c.name}</strong></td>
            <td><code>${c.phone}</code></td>
            <td><span class="client-balance">${c.balance}</span></td>
            <td>${c.previous_service}</td>
            <td><span class="status-badge client-status-badge ${c.status.toLowerCase() === 'спит' ? 'status-sleeping' : ''}" id="status-badge-${c.phone}">${c.status}</span></td>
        `;
        tbody.appendChild(tr);
    });
}

function loadSimulationConversation(phone, name) {
    if (!simulationConversations[phone]) return;
    
    // Открываем чат-виджет если закрыт
    const chatBox = document.getElementById('chat-box');
    if (chatBox && !chatBox.classList.contains('active')) {
        toggleChat();
    }
    
    // Меняем аватарку и имя под симулируемого клиента
    const db = businessesDatabase[currentBusiness];
    document.getElementById('chat-bot-name').innerText = `${db.botName} (Реактивация: ${name})`;
    
    // Очищаем и рендерим диалог
    const container = document.getElementById('chat-messages');
    container.innerHTML = '';
    
    simulationConversations[phone].forEach(msg => {
        appendMessage(msg.text, msg.role);
    });
    
    addLog('Система', `Диалог реактивации с <strong>${name}</strong> выведен в окно чата.`, 'system');
}

async function startCampaign() {
    if (campaignInProgress) {
        addLog('Система', 'Кампания уже запущена!', 'warning');
        return;
    }
    
    campaignInProgress = true;
    simulationConversations = {};
    
    const segment = document.getElementById('reactivation-segment').value;
    const prompt = document.getElementById('reactivation-prompt').value;
    
    // Сбрасываем метрики
    document.getElementById('reactivation-roi').innerText = '0 ₽';
    document.getElementById('reactivation-roi').className = 'kpi-value';
    document.getElementById('reactivation-conversion').innerText = '0%';
    
    // Показываем терминал
    const termSec = document.getElementById('terminal-section');
    termSec.style.display = 'block';
    
    const terminal = document.getElementById('reactivation-terminal');
    terminal.innerHTML = '<div class="terminal-row system">> Инициализация ИИ-активатора рассылок...</div>';
    
    // Сбрасываем прогресс-бар
    updateProgressBar(0);
    
    addLog('Система', `Инициализация ИИ-рассылки по сегменту "${segment === 'deposit' ? 'Депозиты > 0' : 'Спящие > 6 мес'}".`, 'system');
    
    try {
        const response = await fetch('/api/reactivation/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                business_type: currentBusiness,
                segment: segment,
                prompt: prompt
            })
        });
        
        if (!response.ok) throw new Error('Ошибка запуска бэкенда');
        const data = await response.json();
        
        // Запуск пошаговой анимации симуляции
        runCampaignSimulation(data.script);
    } catch (e) {
        addLog('Система', `Ошибка запуска кампании: ${e.message}`, 'error');
        campaignInProgress = false;
    }
}

function updateProgressBar(percent) {
    document.getElementById('progress-bar').style.width = `${percent}%`;
    document.getElementById('progress-percent').innerText = `${percent}%`;
}

function addTerminalRow(text, type = 'info') {
    const term = document.getElementById('reactivation-terminal');
    const row = document.createElement('div');
    row.className = `terminal-row ${type}`;
    
    const time = new Date().toLocaleTimeString();
    row.innerHTML = `<span class="term-time">[${time}]</span> ${text}`;
    term.appendChild(row);
    term.scrollTop = term.scrollHeight;
}

function runCampaignSimulation(script) {
    if (!script || script.length === 0) {
        addTerminalRow('> Сценарий пуст или отсутствует.', 'error');
        campaignInProgress = false;
        return;
    }
    
    let totalSteps = 0;
    script.forEach(client => totalSteps += client.steps.length);
    
    let currentStepIndex = 0;
    let clientIndex = 0;
    let stepIndexInClient = 0;
    let completedClientsCount = 0;
    let totalROI = 0;
    
    addTerminalRow(`> Найдено ${script.length} спящих клиентов под сегмент рассылки.`, 'system');
    addTerminalRow(`> Начинаем генерацию персональных сообщений ИИ...`, 'system');
    
    function executeNextStep() {
        if (clientIndex >= script.length) {
            // Завершено!
            updateProgressBar(100);
            addTerminalRow('> Рассылка кампании полностью завершена! Все лиды обработаны.', 'system');
            
            const conversionRate = Math.round((completedClientsCount / script.length) * 100);
            document.getElementById('reactivation-conversion').innerText = `${conversionRate}%`;
            
            campaignInProgress = false;
            fetchOrders(); // Обновляем CRM таблицу
            return;
        }
        
        const client = script[clientIndex];
        const step = client.steps[stepIndexInClient];
        
        // Инициализируем историю сообщений для кликов
        if (!simulationConversations[client.client_phone]) {
            simulationConversations[client.client_phone] = [];
        }
        
        // Обновляем статус клиента в таблице на "В диалоге"
        const statusBadge = document.getElementById(`status-badge-${client.client_phone}`);
        if (statusBadge) {
            statusBadge.innerText = 'В диалоге';
            statusBadge.className = 'status-badge client-status-badge status-dialog';
        }
        
        let delay = 1500; // Дефолтная пауза между строками
        
        if (step.type === 'info') {
            addTerminalRow(`[${client.client_name}] ${step.text}`, 'system');
            delay = 1000;
        } 
        else if (step.type === 'send') {
            addTerminalRow(`ИИ отправил оффер для ${client.client_name}: "${step.text.substring(0, 60)}..."`, 'ai-send');
            simulationConversations[client.client_phone].push({ role: 'assistant', text: step.text });
            delay = 2000;
        } 
        else if (step.type === 'receive') {
            addTerminalRow(`Получен ответ от ${client.client_name}: "${step.text}"`, 'client-reply');
            simulationConversations[client.client_phone].push({ role: 'user', text: step.text });
            delay = 2500;
        } 
        else if (step.type === 'ai_reply') {
            addTerminalRow(`ИИ ответил: "${step.text}"`, 'ai-reply');
            simulationConversations[client.client_phone].push({ role: 'assistant', text: step.text });
            delay = 2000;
        } 
        else if (step.type === 'ai_booking') {
            addTerminalRow(`ИИ инициировал запись в CRM: "${step.text}"`, 'system');
            delay = 1500;
        } 
        else if (step.type === 'order_created') {
            addTerminalRow(`Создана запись в CRM для ${client.client_name}. Передача по API...`, 'system');
            
            // Отправляем на бэкенд, чтобы записать заказ
            fetch('/api/reactivation/record_order', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    business_type: currentBusiness,
                    name: step.order.parent_name,
                    phone: step.order.phone,
                    address: `${step.order.service || 'Пробный урок'} | Мастер/Слот: ${step.order.master || step.order.trial_time}`,
                    descr: step.order.descr,
                    products: step.order.products
                })
            }).catch(err => console.error('Ошибка записи заказа симуляции:', err));
            
            delay = 1000;
        } 
        else if (step.type === 'success') {
            addTerminalRow(`УСПЕХ: ${step.text}`, 'success');
            
            // Меняем статус в таблице на "Реактивирован"
            if (statusBadge) {
                statusBadge.innerText = 'Реактивирован';
                statusBadge.className = 'status-badge client-status-badge status-reactivated';
                // Подсвечиваем всю строчку красивым неоновым свечением
                const row = document.getElementById(`reactivation-row-${client.client_phone}`);
                if (row) row.classList.add('row-reactivated');
            }
            
            // Начисляем выручку
            const price = currentBusiness === 'salon' ? 3500 : 4000;
            totalROI += price;
            document.getElementById('reactivation-roi').innerText = `${totalROI.toLocaleString()} ₽`;
            document.getElementById('reactivation-roi').classList.add('growth-flash');
            setTimeout(() => {
                const el = document.getElementById('reactivation-roi');
                if (el) el.classList.remove('growth-flash');
            }, 1000);
            
            completedClientsCount++;
            delay = 2000;
        }
        
        // Вычисляем и обновляем прогресс
        currentStepIndex++;
        const percent = Math.round((currentStepIndex / totalSteps) * 100);
        updateProgressBar(percent);
        
        // Шаг вперед по сценарию
        stepIndexInClient++;
        if (stepIndexInClient >= client.steps.length) {
            clientIndex++;
            stepIndexInClient = 0;
        }
        
        // Запуск следующего шага
        setTimeout(executeNextStep, delay);
    }
    
    // Начинаем выполнение
    executeNextStep();
}

