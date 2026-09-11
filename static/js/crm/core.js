/**
 * CRM Module: core.js
 * Extracted during architectural refactoring
 */

        // Global States
        let allBookings = [];
        let allReactivationClients = [];
        let filteredReactivationClients = [];
        let selectedBroadcastPhones = new Set();
        let allFullClients = [];
        let activeBookingTab = 'all';
        let activeReactivationFilter = 'all';
        let selectedClientPhone = null;
        let selectedClientName = null;
        let selectedClientDraft = '';
        let bookingToDeleteId = null;
        let chatPollIntervalId = null;
        let campaignPollIntervalId = null;
        let reactivatorTabPollIntervalId = null;
        let whatsAppStatusIntervalId = null;
        let isAiPaused = false;

        // Calendar Specific States
        let activeBookingsViewMode = 'list'; // 'list' or 'calendar'
        let currentCalView = 'month'; // 'month', 'week', 'day'
        let currentCalDate = new Date();
        let currentCalFilter = 'all'; // 'all', 'new', 'confirmed', 'completed'
        let selectedDetailsBookingId = null;

        const RU_MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
        const RU_MONTHS_NAMES = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
        const RU_WEEKDAYS = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье'];
        const RU_WEEKDAYS_SHORT = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

        function stopAllPolling() {
            if (chatPollIntervalId) { clearInterval(chatPollIntervalId); chatPollIntervalId = null; }
            if (campaignPollIntervalId) { clearInterval(campaignPollIntervalId); campaignPollIntervalId = null; }
            if (reactivatorTabPollIntervalId) { clearInterval(reactivatorTabPollIntervalId); reactivatorTabPollIntervalId = null; }
            if (whatsAppStatusIntervalId) { clearInterval(whatsAppStatusIntervalId); whatsAppStatusIntervalId = null; }
        }

        // Global Toast Notification Helper
        function showToast(message, type = 'info') {
            let container = document.getElementById('crm-toast-container');
            if (!container) {
                container = document.createElement('div');
                container.id = 'crm-toast-container';
                container.className = 'crm-toast-container';
                document.body.appendChild(container);
            }
            const toast = document.createElement('div');
            toast.className = `crm-toast alert-toast ${type === 'error' ? 'error' : ''}`;
            
            let icon = '';
            if (!message.includes('✨') && !message.includes('🌟') && !message.includes('✅') && !message.includes('🗑️') && !message.includes('🛍️') && !message.includes('📥')) {
                icon = type === 'error' ? '<i class="fa-solid fa-circle-exclamation" style="color: #ef4444;"></i> ' : '<i class="fa-solid fa-circle-check" style="color: #10b981;"></i> ';
            }
            toast.innerHTML = `${icon}<span>${message}</span>`;
            container.appendChild(toast);
            
            setTimeout(() => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateY(-10px)';
                setTimeout(() => {
                    toast.remove();
                    if (container.children.length === 0) {
                        container.remove();
                    }
                }, 300);
            }, 3000);
        }

        // Global Fetch Interceptor for Auth 401
        const originalFetch = window.fetch;
        window.fetch = async function(...args) {
            const response = await originalFetch.apply(this, args);
            if (response.status === 401) {
                const url = args[0] ? args[0].toString() : '';
                if (!url.includes('/api/auth/check') && !url.includes('/api/auth/login')) {
                    showLoginModal();
                }
            }
            return response;
        };

        let currentTenantUser = null;

        function applyTenantUI(user) {
            currentTenantUser = user;
            window.currentUser = user;

            const masterNameEl = document.getElementById('master-name-text');
            if (masterNameEl && user) {
                masterNameEl.textContent = user.full_name || user.username || 'Мастер';
            }

            const fullName = (user?.full_name || '').toLowerCase();
            const username = (user?.username || '').toLowerCase();
            const bType = (user?.business_type || '').toLowerCase();
            const isForma = bType === 'forma' || 
                            username.includes('forma') || 
                            username.includes('potapova') || 
                            fullName.includes('форма') || 
                            fullName.includes('потапова') ||
                            user?.user_id === 3 ||
                            user?.id === 3;

            const navCatalog = document.getElementById('nav-catalog');
            const navServices = document.getElementById('nav-services');
            const navCosmetics = document.getElementById('nav-cosmetics');
            const navTelephony = document.getElementById('nav-telephony');
            const navQuality = document.getElementById('nav-quality');
            const navModels = document.getElementById('nav-models');
            const navClients = document.getElementById('nav-clients');
            const navReactivator = document.getElementById('nav-reactivator');
            const navBookings = document.getElementById('nav-bookings');
            const navAnalytics = document.getElementById('nav-analytics');

            if (isForma) {
                document.body.classList.add('tenant-forma');

                // Скрываем вкладки для салона «Форма»: Каталог, Мост звонков, Маховик качества, AI Модели & Роутер
                if (navCatalog) navCatalog.style.setProperty('display', 'none', 'important');
                if (navServices) navServices.style.setProperty('display', 'none', 'important');
                if (navCosmetics) navCosmetics.style.setProperty('display', 'none', 'important');
                if (navTelephony) navTelephony.style.setProperty('display', 'none', 'important');
                if (navQuality) navQuality.style.setProperty('display', 'none', 'important');
                if (navModels) navModels.style.setProperty('display', 'none', 'important');

                // Оставляем видимыми: Заявки, База клиентов 360°, Рассылки, Экономика и ROI
                if (navBookings) navBookings.style.display = '';
                if (navClients) navClients.style.display = '';
                if (navReactivator) navReactivator.style.display = '';
                if (navAnalytics) navAnalytics.style.display = '';

                // Единый заголовок платформы AIDA • RSI Platform
                const titleEl = document.querySelector('.logo-text h1');
                if (titleEl) titleEl.textContent = 'AIDA • RSI Platform';
                const subEl = document.querySelector('.logo-text p');
                if (subEl) subEl.textContent = 'ИИ-экосистема бьюти-бизнеса';

                // Переключаем на Базу клиентов, только если была активна скрытая для Формы вкладка
                const activeTab = document.querySelector('.main-nav-tab.active');
                if (!activeTab || ['nav-catalog', 'nav-services', 'nav-cosmetics', 'nav-telephony', 'nav-quality', 'nav-models'].includes(activeTab?.id)) {
                    switchMainTab('clients');
                }
            } else {
                document.body.classList.remove('tenant-forma');

                // Для Татьяны Гладкой (и соло-мастеров) отображаем все вкладки
                if (navCatalog) navCatalog.style.display = '';
                if (navServices) navServices.style.display = '';
                if (navCosmetics) navCosmetics.style.display = '';
                if (navTelephony) navTelephony.style.display = '';
                if (navQuality) navQuality.style.display = '';
                if (navBookings) navBookings.style.display = '';
                if (navClients) navClients.style.display = '';
                if (navReactivator) navReactivator.style.display = '';
                if (navAnalytics) navAnalytics.style.display = '';

                const titleEl = document.querySelector('.logo-text h1');
                if (titleEl) titleEl.textContent = 'AIDA • RSI Platform';
                const subEl = document.querySelector('.logo-text p');
                if (subEl) subEl.textContent = 'ИИ-экосистема бьюти-бизнеса';
            }
        }

        function updateMasterHeaderProfile(user) {
            applyTenantUI(user);
        }

        async function checkAuthAndInit() {
            try {
                const res = await originalFetch('/api/auth/check');
                const data = await res.json();
                if (data.authenticated) {
                    updateMasterHeaderProfile(data.user);
                    hideLoginModal();
                    initDashboard();
                    checkWhatsAppStatus();
                    if (whatsAppStatusIntervalId) clearInterval(whatsAppStatusIntervalId);
                    whatsAppStatusIntervalId = setInterval(checkWhatsAppStatus, 10000);
                } else {
                    showLoginModal();
                }
            } catch (e) {
                console.error("Auth check failed", e);
                showLoginModal();
            }
        }

        function showLoginModal() {
            stopAllPolling();
            const modal = document.getElementById('loginModal');
            if (modal) {
                const wasActive = modal.classList.contains('active');
                modal.classList.add('active');
                if (!wasActive) {
                    setTimeout(() => document.getElementById('crmUsernameInput')?.focus(), 100);
                }
            }
        }

        function hideLoginModal() {
            const modal = document.getElementById('loginModal');
            if (modal) modal.classList.remove('active');
        }

        async function handleLoginSubmit(event) {
            event.preventDefault();
            const userInput = document.getElementById('crmUsernameInput');
            const passInput = document.getElementById('crmPasswordInput');
            const errorMsg = document.getElementById('loginErrorMsg');
            const submitBtn = document.getElementById('loginSubmitBtn');

            const username = (userInput ? userInput.value.trim() : '') || 'gladkaya';
            const password = passInput.value.trim();

            if (!password) return;

            errorMsg.style.display = 'none';
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<span>Проверка...</span>';

            try {
                const res = await originalFetch('/api/auth/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username: username, password: password })
                });
                const data = await res.json();
                if (res.ok && data.status === 'success') {
                    passInput.value = '';
                    updateMasterHeaderProfile(data.user);
                    hideLoginModal();
                    initDashboard();
                    checkWhatsAppStatus();
                    if (whatsAppStatusIntervalId) clearInterval(whatsAppStatusIntervalId);
                    whatsAppStatusIntervalId = setInterval(checkWhatsAppStatus, 10000);
                } else {
                    errorMsg.textContent = data.detail || 'Неверный логин или пароль';
                    errorMsg.style.display = 'block';
                }
            } catch (e) {
                errorMsg.textContent = 'Ошибка соединения с сервером';
                errorMsg.style.display = 'block';
            } finally {
                submitBtn.disabled = false;
                submitBtn.innerHTML = '<span>Войти в систему</span>';
            }
        }


        async function handleLogout() {
            if (confirm("Вы действительно хотите выйти из панели CRM?")) {
                try {
                    await originalFetch('/api/auth/logout', { method: 'POST' });
                } catch (e) {}
                showLoginModal();
            }
        }

        function getItemTypeInfo(serviceName) {
            if (!serviceName) return { label: 'Услуга:', isProduct: false, cleanName: '' };
            let s = serviceName.trim();
            const sLower = s.toLowerCase();
            const productKeywords = ['крем', 'сыворотк', 'бальзам', 'шампунь', 'маск', 'тоник', 'спрей', 'лосьон', 'пенк', 'пудр', 'гель', 'масл', 'ute', 'myrica', 'virgin', 'aiva', 'celimax', 'sesderma', 'atopalm', 'angiopharm', 'товар', 'косметик'];
            const procedureKeywords = ['чистк', 'пилинг', 'карбокси', 'консультац', 'диагностик', 'разбор', 'урок', 'стрижк', 'массаж', 'прием', 'prx', 'биоре'];
            
            let isProd = false;
            if (procedureKeywords.some(kw => sLower.includes(kw))) {
                isProd = false;
            } else if (productKeywords.some(kw => sLower.includes(kw))) {
                isProd = true;
            }

            let cleanName = s;
            if (isProd) {
                // Очищаем избыточные префиксы вроде "Заказ крема", "Заказ товара", "Покупка", "Заказ"
                cleanName = cleanName.replace(/^(?:заказ(?:\s+(?:крема|товара|косметики|продукции))?|покупка(?:\s+(?:крема|товара|косметики))?|оформление(?:\s+заказа)?)\s*[:\-]?\s*/i, '').trim();
                if (!cleanName) cleanName = s;
            }

            return {
                label: isProd ? 'Товар:' : 'Услуга:',
                isProduct: isProd,
                cleanName: cleanName
            };
        }

        // --- Sidebar Mobile / Responsive Toggle ---
        function toggleSidebar(show) {
            const sidebar = document.getElementById('crmSidebar');
            const backdrop = document.getElementById('sidebarBackdrop');
            if (!sidebar) return;
            const isOpen = sidebar.classList.contains('open');
            const nextState = (typeof show === 'boolean') ? show : !isOpen;
            if (nextState) {
                sidebar.classList.add('open');
                if (backdrop) backdrop.classList.add('active');
            } else {
                sidebar.classList.remove('open');
                if (backdrop) backdrop.classList.remove('active');
            }
        }
        window.toggleSidebar = toggleSidebar;

        // --- Main Navigation Tabs ---
        function switchMainTab(tabName) {
            const fullName = (currentTenantUser?.full_name || '').toLowerCase();
            const username = (currentTenantUser?.username || '').toLowerCase();
            const bType = (currentTenantUser?.business_type || '').toLowerCase();
            const isForma = bType === 'forma' || 
                            username.includes('forma') || 
                            username.includes('potapova') || 
                            fullName.includes('форма') || 
                            fullName.includes('потапова') ||
                            currentTenantUser?.user_id === 3 ||
                            currentTenantUser?.id === 3 ||
                            document.body.classList.contains('tenant-forma');

            if (isForma && ['catalog', 'services', 'cosmetics', 'telephony', 'quality', 'models'].includes(tabName)) {
                tabName = 'clients';
            }

            document.querySelectorAll('.main-nav-tab').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.view-section').forEach(s => s.classList.remove('active'));

            const navBtn = document.getElementById(`nav-${tabName}`);
            const secDiv = document.getElementById(`section-${tabName}`);
            if (navBtn) navBtn.classList.add('active');
            if (secDiv) secDiv.classList.add('active');

            // Update Top Bar titles
            const tabMeta = {
                'bookings': { title: 'Заявки', subtitle: 'Омниканальные бронирования и расписание' },
                'catalog': { title: 'Каталог', subtitle: 'Услуги кабинета и профессиональная косметика' },
                'clients': { title: 'База клиентов 360°', subtitle: 'Анамнез, профили кожи и история покупок' },
                'reactivator': { title: 'Умные рассылки', subtitle: 'Автоматическая реактивация спящей базы' },
                'analytics': { title: 'Экономика и ROI', subtitle: 'Финансовые показатели, когорты и выручка' },
                'quality': { title: 'Маховик качества', subtitle: 'Quality Gates, аудит диалогов и метрики ИИ' },
                'models': { title: 'AI Модели & Роутер', subtitle: 'Конфигурация нейросетей и стоимости токенов' },
                'telephony': { title: 'Мост Звонки ➡️ Чат', subtitle: 'Интеграция входящих вызовов и мессенджеров' },
                'kb': { title: 'База Знаний & Регламенты', subtitle: 'Инструкции, RAG-поиск и симулятор диалогов' }
            };

            const titleEl = document.getElementById('topBarTitle');
            const subEl = document.getElementById('topBarSubtitle');
            if (titleEl && tabMeta[tabName]) titleEl.textContent = tabMeta[tabName].title;
            if (subEl && tabMeta[tabName]) subEl.textContent = tabMeta[tabName].subtitle;

            // Auto close mobile sidebar on navigation
            if (window.innerWidth <= 1024) {
                toggleSidebar(false);
            }

            if (reactivatorTabPollIntervalId) {
                clearInterval(reactivatorTabPollIntervalId);
                reactivatorTabPollIntervalId = null;
            }
            if (chatPollIntervalId) {
                clearInterval(chatPollIntervalId);
                chatPollIntervalId = null;
            }

            if (tabName === 'bookings') fetchBookings();
            if (tabName === 'catalog') {
                if (typeof switchCatalogSubTab === 'function') {
                    switchCatalogSubTab('services');
                } else {
                    fetchServices();
                }
            }
            if (tabName === 'services') fetchServices();
            if (tabName === 'cosmetics') {
                if (typeof switchCatalogSubTab === 'function') {
                    switchCatalogSubTab('cosmetics');
                } else {
                    fetchCosmeticsCatalog();
                    fetchCosmeticsPurchases();
                }
            }
            if (tabName === 'reactivator') {
                fetchReactivationStats();
                fetchReactivationClients();
                startReactivatorTabPolling();
            }
            if (tabName === 'clients') fetchFullClients();
            if (tabName === 'analytics') loadRoiAnalytics();
            if (tabName === 'telephony') loadTelephonyData();
            if (tabName === 'quality') loadQualityFlywheelData();
            if (tabName === 'models') {
                if (typeof loadRouterConfiguration === 'function') loadRouterConfiguration();
            }
            if (tabName === 'kb') {
                if (typeof fetchRegulations === 'function') fetchRegulations();
            }
        }

        // Helper
        function escapeHtml(str) {
            if (!str) return '';
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#039;');
        }

        function formatChatMessage(str) {
            if (!str) return '';
            let html = escapeHtml(str);
            // Markdown bold: **text** -> <strong>text</strong>
            html = html.replace(/\*\*(.+?)\*\*/gs, '<strong>$1</strong>');
            // WhatsApp / single asterisk bold: *text* -> <strong>text</strong>
            html = html.replace(/(^|[\s(.,!?:;«"'\n])\*([^\s*][^*]*?[^\s*]|[^\s*])\*(?=[\s).,!?:\n;»"']|$)/g, '$1<strong>$2</strong>');
            // Italic: _text_ -> <em>text</em>
            html = html.replace(/(^|[\s(.,!?:;«"'\n])_([^\s_][^_]*?[^\s_]|[^\s_])_(?=[\s).,!?:\n;»"']|$)/g, '$1<em>$2</em>');
            // Strikethrough: ~text~ -> <del>text</del>
            html = html.replace(/(^|[\s(.,!?:;«"'\n])~([^\s~][^~]*?[^\s~]|[^\s~])~(?=[\s).,!?:\n;»"']|$)/g, '$1<del>$2</del>');
            // Inline code: `code` -> <code>code</code>
            html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
            // Newlines -> <br>
            html = html.replace(/\r\n|\n|\r/g, '<br>');
            return html;
        }

        function escapeJs(str) {
            if (!str) return '';
            return String(str)
                .replace(/\\/g, '\\\\')
                .replace(/'/g, "\\'")
                .replace(/"/g, '&quot;')
                .replace(/\n/g, '\\n')
                .replace(/\r/g, '');
        }

        // Onboarding Modal Handlers
        function openOnboardingModal() {
            const modal = document.getElementById('onboardingModal');
            if (modal) {
                modal.classList.add('active');
                modal.style.display = 'flex';
            }
        }

        function closeOnboardingModal() {
            const modal = document.getElementById('onboardingModal');
            if (modal) {
                modal.classList.remove('active');
                modal.style.display = 'none';
            }
        }

        window.openOnboardingModal = openOnboardingModal;
        window.closeOnboardingModal = closeOnboardingModal;

        // Hash navigation support (e.g. crm.html#quality)
        window.addEventListener('hashchange', () => {
            const hash = (window.location.hash || '').replace('#', '');
            if (hash && document.getElementById(`nav-${hash}`)) {
                switchMainTab(hash);
            }
        });
        document.addEventListener('DOMContentLoaded', () => {
            const hash = (window.location.hash || '').replace('#', '');
            if (hash && document.getElementById(`nav-${hash}`)) {
                setTimeout(() => switchMainTab(hash), 150);
            }
        });

