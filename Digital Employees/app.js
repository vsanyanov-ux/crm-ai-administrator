// ============================================================================
// Цифровая администрация: Реестр Цифровых Сотрудников Косметолога (АИДА)
// Триада: Ресепшионист (MaxBot), Менеджер Заботы (MaxPersonal), Личный Секретарь (MaxNotifier)
// ============================================================================

const defaultAgents = [
    {
        id: "builtin-aida-receptionist",
        name: "Ресепшионист",
        botName: "MaxBot",
        botColor: "blue",
        roleTitle: "🛎️ ВХОДЯЩИЙ ПОТОК 24/7",
        audienceTag: "ХОЛОДНЫЕ КЛИЕНТЫ",
        audienceType: "cold",
        category: "inbound",
        type: "builtin",
        image: "images/robot_crm_admin.png",
        desc: "Цифровой ресепшионист для перехвата 100% холодного входящего трафика 24/7 с рекламы, сайта и соцсетей: интерактивные кнопки меню, прайс-лист, фото дипломов и работ, онлайн-запись на свободные слоты без риска блокировки номеров.",
        qualifications: [
            { label: "Встреча трафика 24/7", desc: "Моментальный отклик за < 2 сек, удержание ночных лидов с рекламы" },
            { label: "Презентация прайса и услуг", desc: "Консультация по 18+ процедурам, показаниям и авторским протоколам" },
            { label: "Онлайн-запись без накладок", desc: "Подбор свободных окон по актуальной сетке занятости CRM" },
            { label: "Антиспам-фильтр", desc: "Защита мастера от ботов, неадекватных заявок и ночных звонков" }
        ],
        pros: [
            "Нулевой риск блокировки номера: работа через официальный Bot API платформы MAX",
            "Интерактивные Inline-кнопки меню (высокая конверсия холодного трафика с рекламы)",
            "Мгновенный ответ за 2 секунды 24/7 и предотвращение двойных броней по сетке CRM",
            "Защита мастера от спама, ботов и ночных аудио/видеозвонков"
        ],
        cons: [
            "Не может написать первым по номеру телефона (только входящий поток диалогов)",
            "Отображается со статусом 'Бот', что для постоянных клиентов менее интимно, чем личный чат"
        ],
        path: "file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin"
    },
    {
        id: "builtin-aida-care-manager",
        name: "Менеджер",
        botName: "MaxPersonal",
        botColor: "green",
        roleTitle: "💼 РАБОТА С БАЗОЙ И LTV",
        audienceTag: "ПОСТОЯННЫЕ КЛИЕНТЫ",
        audienceType: "retention",
        category: "retention",
        type: "builtin",
        image: "images/robot_corporate_bot.png",
        desc: "Цифровой персональный менеджер для работы с действующей базой в личном чате MAX от лица косметолога (по QR-коду к номеру): подтверждение визитов за 24ч, контроль кожи через 48ч, допродажи косметики, реактивация и мгновенная автопауза при ответе человека.",
        qualifications: [
            { label: "Личный контакт в MAX", desc: "Доверительное общение от лица мастера (Open Rate 95%+)" },
            { label: "Подтверждение визитов (T-24h)", desc: "Заботливое напоминание за сутки с точным адресом и парковкой" },
            { label: "Контроль реабилитации (T+48h)", desc: "Памятка по уходу и проверка реакции кожи после пилингов" },
            { label: "Реактивация спящей базы", desc: "Возврат клиентов без расходов на рекламу (кейс Александры)" },
            { label: "Автопауза Human-in-the-Loop", desc: "Мгновенное отключение ИИ при ответе мастера с телефона" }
        ],
        pros: [
            "Суперсила исходящего контакта: пишет клиентам первым по номеру телефона из базы CRM",
            "Максимальное доверие (Open Rate 95%+): клиент уверен, что общается с реальным косметологом",
            "Human-in-the-Loop: автоматическая пауза ИИ при ответе мастера со смартфона руками",
            "LTV и пост-уход: контроль домашнего ухода, реабилитации и реактивация спящих клиентов"
        ],
        cons: [
            "Риск спам-блокировки при неконтролируемой холодной рассылке (требует бережной работы по базе)",
            "Отсутствие inline-кнопок в личных диалогах мессенджера (только живой текст и ссылки)"
        ],
        path: "file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin"
    },
    {
        id: "builtin-aida-secretary",
        name: "Секретарь",
        botName: "MaxNotifier",
        botColor: "purple",
        roleTitle: "📝 КОМАНДНЫЙ ПУЛЬТ МАСТЕРА",
        audienceTag: "ВНУТРЕННИЙ КОНТУР",
        audienceType: "internal",
        category: "internal",
        type: "builtin",
        image: "images/robot_telegram_publisher.png",
        desc: "Служебный секретарь и командный пульт косметолога: мгновенные пуши о новых бронях и выручке, утренние сводки дня, эскалация сложных клинических вопросов (Handover) и кнопка управления ИИ.",
        qualifications: [
            { label: "Мгновенные пуши о бронях", desc: "Уведомление в Telegram/MAX о каждой записи с суммой и процедурой" },
            { label: "Клиническая эскалация", desc: "Перевод нестандартных медицинских вопросов лично на мастера" },
            { label: "Утренний дайджест", desc: "Сводка приемов дня с особенностями анамнеза и типа кожи" },
            { label: "Управление ИИ в 1 клик", desc: "Быстрое снятие с паузы после ручного диалога косметолога" }
        ],
        pros: [
            "Полный дзен для мастера: не нужно следить за десятками чатов во время процедур у кушетки",
            "Мгновенные оповещения в личный Telegram/MAX о каждой новой записи с суммой и услугой",
            "Эскалация сложных клинических вопросов и кнопка быстрого снятия ИИ с паузы в один клик",
            "Утренний дайджест пациентов дня с особенностями анамнеза каждого клиента"
        ],
        cons: [
            "Внутренний служебный инструмент (не взаимодействует с клиентами напрямую)"
        ],
        path: "file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin"
    }
];

// App State Management
let currentFilter = "all";
let searchQuery = "";
let customAgents = [];

// DOM Elements
const employeeGrid = document.getElementById("employee-grid");
const searchInput = document.getElementById("search-input");
const filterBtns = document.querySelectorAll(".filter-btn");
const openModalBtn = document.getElementById("open-add-modal-btn");
const closeModalBtn = document.getElementById("close-modal-btn");
const cancelModalBtn = document.getElementById("cancel-modal-btn");
const addAgentModal = document.getElementById("add-agent-modal");
const addAgentForm = document.getElementById("add-agent-form");
const totalAgentsStat = document.getElementById("total-agents-stat") ? document.getElementById("total-agents-stat").querySelector(".stat-val") : null;

// Initialize Application
function init() {
    loadCustomAgents();
    setupEventListeners();
    renderAgents();
    updateStats();
}

// Load Custom Agents from localStorage
function loadCustomAgents() {
    try {
        localStorage.removeItem("digital_employees");
        localStorage.removeItem("digital_employees_aida");
    } catch(e) {}

    const stored = localStorage.getItem("digital_employees_aida_v5");
    if (stored) {
        try {
            customAgents = JSON.parse(stored);
        } catch (e) {
            console.error("Error parsing local digital employees data:", e);
            customAgents = [];
        }
    }
}

// Save Custom Agents to localStorage
function saveCustomAgents() {
    localStorage.setItem("digital_employees_aida_v5", JSON.stringify(customAgents));
    updateStats();
}

// Update Header Stats
function updateStats() {
    const total = defaultAgents.length + customAgents.length;
    if (totalAgentsStat) {
        totalAgentsStat.textContent = total;
    }
}

// Setup Event Listeners
function setupEventListeners() {
    if (searchInput) {
        searchInput.addEventListener("input", (e) => {
            searchQuery = e.target.value.toLowerCase().trim();
            renderAgents();
        });
    }

    if (filterBtns) {
        filterBtns.forEach(btn => {
            btn.addEventListener("click", () => {
                filterBtns.forEach(b => b.classList.remove("active"));
                btn.classList.add("active");
                currentFilter = btn.dataset.filter;
                renderAgents();
            });
        });
    }

    if (openModalBtn && addAgentModal) {
        openModalBtn.addEventListener("click", () => {
            addAgentModal.classList.add("show");
        });
    }

    const closeModal = () => {
        if (addAgentModal) {
            addAgentModal.classList.remove("show");
        }
        if (addAgentForm) {
            addAgentForm.reset();
        }
    };

    if (closeModalBtn) closeModalBtn.addEventListener("click", closeModal);
    if (cancelModalBtn) cancelModalBtn.addEventListener("click", closeModal);
    
    if (addAgentModal) {
        addAgentModal.addEventListener("click", (e) => {
            if (e.target === addAgentModal) {
                closeModal();
            }
        });
    }

    if (addAgentForm) {
        addAgentForm.addEventListener("submit", (e) => {
            e.preventDefault();
            
            const rawQual = document.getElementById("agent-desc").value.split("\n").filter(l => l.trim().length > 0);
            const qualifications = rawQual.length > 0
                ? rawQual.map((line, idx) => ({ label: `Компетенция ${idx + 1}`, desc: line.trim() }))
                : [
                    { label: "Клиническая точность", desc: "Работа по регламентам мастера" },
                    { label: "Интеграция с расписанием", desc: "Управление записями в CRM" }
                ];

            const newAgent = {
                id: "custom-" + Date.now(),
                name: document.getElementById("agent-name").value,
                roleTitle: "🛠️ Пользовательский сотрудник",
                category: "custom",
                type: "custom",
                desc: document.getElementById("agent-desc").value,
                qualifications: qualifications,
                pros: document.getElementById("agent-pros").value.split("\n").map(l => l.trim()).filter(l => l.length > 0),
                cons: document.getElementById("agent-cons").value.split("\n").map(l => l.trim()).filter(l => l.length > 0),
                path: document.getElementById("agent-path").value || ""
            };

            customAgents.push(newAgent);
            saveCustomAgents();
            renderAgents();
            closeModal();
        });
    }
}

// Delete Custom Agent
window.deleteAgent = function(id) {
    if (confirm("Вы уверены, что хотите удалить спецификацию этого цифрового сотрудника?")) {
        customAgents = customAgents.filter(a => a.id !== id);
        saveCustomAgents();
        renderAgents();
    }
};

// Helper to parse role title and audience icon (e.g. from parentheses or explicit properties)
function getAgentBadges(agent) {
    let audType = agent.audienceType || "default";
    let audTitle = agent.audienceTag || "";
    
    if (!audTitle && agent.roleTitle) {
        const match = agent.roleTitle.match(/^(.*?)\s*\((.*?)\)$/);
        if (match) {
            audTitle = match[2].trim();
            const inner = audTitle.toLowerCase();
            if (inner.includes("холодн")) audType = "cold";
            else if (inner.includes("постоян") || inner.includes("баз") || inner.includes("ltv")) audType = "retention";
            else if (inner.includes("контур") || inner.includes("пульт") || inner.includes("внутр")) audType = "internal";
        }
    }
    
    // Choose appropriate icon for audience
    let iconClass = "fa-star";
    if (audType === "cold" || audTitle.toLowerCase().includes("холодн")) {
        iconClass = "fa-snowflake";
        audType = "cold";
        if (!audTitle) audTitle = "Холодные клиенты";
    } else if (audType === "retention" || audTitle.toLowerCase().includes("постоян")) {
        iconClass = "fa-heart";
        audType = "retention";
        if (!audTitle) audTitle = "Постоянные клиенты";
    } else if (audType === "internal" || audTitle.toLowerCase().includes("контур")) {
        iconClass = "fa-shield-halved";
        audType = "internal";
        if (!audTitle) audTitle = "Внутренний контур";
    }

    const roleName = agent.roleTitle ? agent.roleTitle.replace(/\s*\(.*?\)$/, "").trim() : "";

    return {
        role: roleName,
        audienceTitle: audTitle,
        audienceType: audType,
        iconClass: iconClass
    };
}

// Render Employees Cards (3 в один ряд, без процентов, с плюсами и минусами, без техстека)
function renderAgents() {
    if (!employeeGrid) return;

    let list = [...defaultAgents, ...customAgents];

    // Apply Filter by Category
    if (currentFilter === "inbound") {
        list = list.filter(a => a.category === "inbound");
    } else if (currentFilter === "retention") {
        list = list.filter(a => a.category === "retention");
    } else if (currentFilter === "internal") {
        list = list.filter(a => a.category === "internal");
    } else if (currentFilter === "custom") {
        list = list.filter(a => a.type === "custom");
    }

    // Apply Search
    if (searchQuery) {
        list = list.filter(a => {
            const inName = a.name.toLowerCase().includes(searchQuery);
            const inDesc = a.desc.toLowerCase().includes(searchQuery);
            const inBot = (a.botName || "").toLowerCase().includes(searchQuery);
            return inName || inDesc || inBot;
        });
    }

    if (list.length === 0) {
        employeeGrid.innerHTML = `
            <div class="no-results-state" style="grid-column: 1 / -1; text-align: center; padding: 3rem;">
                <i class="fa-solid fa-spa text-primary" style="font-size: 3rem; margin-bottom: 1rem;"></i>
                <p>Сотрудники по выбранному фильтру не найдены.</p>
            </div>
        `;
        return;
    }

    employeeGrid.innerHTML = list.map(agent => {
        const isCustom = agent.type === "custom";
        const cardClass = isCustom ? "employee-card custom-card" : "employee-card";
        const badgeClass = isCustom ? "badge badge-custom" : "badge badge-builtin";
        
        const badges = getAgentBadges(agent);
        const roleBadgeText = badges.role || (isCustom ? "Пользовательский" : "Сотрудник Аиды");
        const roleBadgeHtml = `<span class="${badgeClass}">${roleBadgeText}</span>`;
        const audienceIconHtml = badges.iconClass 
            ? `<span class="badge-audience-icon badge-audience-${badges.audienceType}" title="${badges.audienceTitle}" data-tooltip="${badges.audienceTitle}"><i class="fa-solid ${badges.iconClass}"></i></span>`
            : "";
        const botColorClass = agent.botColor || badges.audienceType || "blue";
        
        const deleteButton = isCustom 
            ? `<button class="btn btn-danger" style="padding: 0.35rem 0.7rem; font-size: 0.75rem;" onclick="deleteAgent('${agent.id}')">
                <i class="fa-solid fa-trash"></i>
               </button>`
            : "";

        // Qualifications list WITHOUT percentages
        const qualItems = (agent.qualifications || []).map(q => `
            <li class="qual-skill-item">
                <i class="fa-solid fa-check"></i>
                <div>
                    <span class="qual-skill-title">${q.label}:</span>
                    <span>${q.desc}</span>
                </div>
            </li>
        `).join("");

        // Pros and Cons lists with matching CSS classes
        const prosList = (agent.pros || []).map(p => `<li>${p}</li>`).join("");
        const consList = (agent.cons || []).map(c => `<li>${c}</li>`).join("");

        return `
            <article class="${cardClass}">
                <div style="display: flex; flex-direction: column; height: 100%;">
                    <!-- Header -->
                    <div class="card-header">
                        <div class="card-avatar-wrapper">
                            <img class="agent-avatar" src="${agent.image || 'images/robot_crm_admin.png'}" alt="${agent.name}" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';">
                            <div class="agent-avatar-fallback"><i class="fa-solid fa-robot"></i></div>
                        </div>
                        <div class="card-header-main">
                            <div class="card-header-top-row">
                                <div class="card-badges-wrap">
                                    ${roleBadgeHtml}
                                    ${audienceIconHtml}
                                </div>
                                ${deleteButton}
                            </div>
                            <h2 class="card-agent-title">${agent.name}</h2>
                            ${agent.botName ? `<div class="card-agent-bot card-agent-bot-${botColorClass}"><i class="fa-solid fa-robot"></i> ${agent.botName}</div>` : ''}
                        </div>
                    </div>

                    <!-- Role Description -->
                    <p class="card-desc" style="margin-bottom: 1.25rem;">${agent.desc}</p>
                    
                    <!-- Role-Specific Qualifications (Без процентов) -->
                    <div class="card-qualifications" style="margin-bottom: 1.25rem;">
                        <h4 class="qual-title" style="margin-bottom: 0.75rem;"><i class="fa-solid fa-award text-primary"></i> Квалификация и Навыки</h4>
                        <ul class="qual-skills-list">
                            ${qualItems}
                        </ul>
                    </div>

                    <!-- Pros and Cons Columns -->
                    <div class="analysis-columns" style="margin-top: auto; margin-bottom: 0;">
                        <div class="analysis-col col-pros">
                            <h4>Плюсы</h4>
                            <ul class="analysis-list">
                                ${prosList}
                            </ul>
                        </div>
                        <div class="analysis-col col-cons">
                            <h4>Минусы</h4>
                            <ul class="analysis-list">
                                ${consList}
                            </ul>
                        </div>
                    </div>
                </div>
            </article>
        `;
    }).join("");
}

// Start Application on Load
document.addEventListener("DOMContentLoaded", init);
