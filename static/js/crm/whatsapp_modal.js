/**
 * CRM Module: whatsapp_modal.js
 * Multi-tenant WhatsApp Web bridge status, QR modal and session diagnostics
 */

// ====================================================================
let isWaitingForQrScan = false;
let isResettingWhatsApp = false;
let qrModalPollInterval = null;
let activeModalTenant = null; // null means auto-detect from logged in user
const tenantWaAlertsEnabled = { gladkaya: true, forma: true };

function detectUserTenant() {
    const user = window.currentUser || (typeof currentTenantUser !== 'undefined' ? currentTenantUser : null);
    if (user) {
        const u = (user.username || '').toLowerCase();
        const fn = (user.full_name || '').toLowerCase();
        const bt = (user.business_type || '').toLowerCase();
        if (bt === 'forma' || u.includes('potapova') || u.includes('forma') || fn.includes('потапова') || fn.includes('форма') || user.id === 3 || user.user_id === 3) {
            return 'forma';
        }
    }
    if (document.body && document.body.classList.contains('tenant-forma')) {
        return 'forma';
    }
    return 'gladkaya';
}

function getCrmTenant() {
    if (activeModalTenant) {
        return activeModalTenant;
    }
    return detectUserTenant();
}

function updateModalTenantUI() {
    const tenant = getCrmTenant();
    const btnGladkaya = document.getElementById('crmModalTenantGladkayaBtn');
    const btnForma = document.getElementById('crmModalTenantFormaBtn');
    const subTitle = document.getElementById('crmModalTenantSubtitle');

    if (btnGladkaya && btnForma) {
        if (tenant === 'forma') {
            btnGladkaya.style.background = 'rgba(255,255,255,0.05)';
            btnGladkaya.style.color = '#94a3b8';
            btnGladkaya.style.border = 'none';
            btnGladkaya.style.boxShadow = 'none';

            btnForma.style.background = 'rgba(56, 189, 248, 0.18)';
            btnForma.style.color = '#38bdf8';
            btnForma.style.border = '1px solid rgba(56, 189, 248, 0.45)';
            btnForma.style.boxShadow = '0 0 12px rgba(56, 189, 248, 0.2)';
            if (subTitle) {
                subTitle.innerHTML = '<span style="color: #38bdf8; font-weight: 600;">💅 Салон «Форма»</span> (Ольга Потапова) • Порт 3004 • База <code>forma.db</code>';
            }
        } else {
            btnGladkaya.style.background = 'rgba(244, 114, 182, 0.18)';
            btnGladkaya.style.color = '#f472b6';
            btnGladkaya.style.border = '1px solid rgba(244, 114, 182, 0.45)';
            btnGladkaya.style.boxShadow = '0 0 12px rgba(244, 114, 182, 0.2)';

            btnForma.style.background = 'rgba(255,255,255,0.05)';
            btnForma.style.color = '#94a3b8';
            btnForma.style.border = 'none';
            btnForma.style.boxShadow = 'none';
            if (subTitle) {
                subTitle.innerHTML = '<span style="color: #f472b6; font-weight: 600;">🌸 Косметолог Татьяна Гладкая</span> • Порт 3002 • База <code>gladkaya.db</code>';
            }
        }
    }
}

function switchCrmModalTenant(tenant) {
    activeModalTenant = tenant;
    isWaitingForQrScan = false;
    isResettingWhatsApp = false;
    updateModalTenantUI();

    const container = document.getElementById('qr-container');
    if (container) {
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 36px 12px; gap: 12px;">
                <i class="fas fa-spinner fa-spin" style="font-size: 32px; color: #3b82f6;"></i>
                <div style="font-size: 0.9rem; color: #94a3b8;">Запрос статуса шлюза...</div>
            </div>
        `;
    }
    checkWhatsAppStatus(true);
}

async function checkWhatsAppStatus(isManualOpen = false) {
    try {
        const modal = document.getElementById('qrModal');
        const isModalActive = modal && modal.classList.contains('active');

        // Determine which tenant to query
        const tenant = (isModalActive || isManualOpen) ? getCrmTenant() : detectUserTenant();
        updateModalTenantUI();

        const res = await fetch(`/api/whatsapp/status?business_type=${tenant}`);
        if (!res.ok) return;
        const data = await res.json();

        updateWhatsAppAlertsUI(data.alerts_enabled !== false, tenant);

        const pill = document.getElementById('wa-status-pill');
        const text = document.getElementById('wa-status-text');

        // 1. Update Top Bar Status Pill
        const tenantLabel = tenant === 'forma' ? 'Форма' : 'Гладкая';
        if (data.authenticated || data.status === 'READY') {
            if (pill) pill.className = 'wa-status-pill wa-status-ready';
            if (text) text.textContent = data.phone ? `WA [${tenantLabel}]: +${data.phone}` : `WA [${tenantLabel}]: Подключен`;
        } else if (data.status === 'QR_READY' && data.qr) {
            if (pill) pill.className = 'wa-status-pill wa-status-qr';
            if (text) text.textContent = `WA [${tenantLabel}]: QR готов`;
        } else if (data.status === 'INITIALIZING' || data.status === 'RESTARTING') {
            if (pill) pill.className = 'wa-status-pill wa-status-disconnected';
            if (text) text.textContent = `WA [${tenantLabel}]: Запуск...`;
        } else {
            if (pill) pill.className = 'wa-status-pill wa-status-disconnected';
            if (text) text.textContent = `WA [${tenantLabel}]: Отключен`;
        }

        // 2. Update Modal Content if Modal is Active or Manually Opened
        if (isModalActive || isManualOpen) {
            renderWhatsAppModal(data, tenant);
        }
    } catch (e) {
        console.error('[WhatsApp Status Check Error]', e);
    }
}

function renderWhatsAppModal(data, tenant = null) {
    const curTenant = tenant || getCrmTenant();
    const isForma = curTenant === 'forma';
    const tenantTitle = isForma ? 'Салон «Форма» (Ольга Потапова)' : 'Татьяна Гладкая (Косметология)';

    const title = document.getElementById('qrModalTitle');
    const subtitle = document.getElementById('qrModalSubtitle');
    const container = document.getElementById('qr-container');
    const actions = document.getElementById('qrModalActions');

    if (!container) return;

    // STATE A: READY / AUTHENTICATED
    if (data.authenticated || data.status === 'READY') {
        // If user was actively scanning the QR code, celebrate!
        if (isWaitingForQrScan) {
            isWaitingForQrScan = false;
            isResettingWhatsApp = false;
            if (title) title.innerHTML = '<i class="fas fa-check-circle" style="color: #22c55e; margin-right: 6px;"></i> WhatsApp подключен!';
            if (subtitle) subtitle.textContent = `Устройство успешно привязано к ${tenantTitle}`;
            container.innerHTML = `
                <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 24px 12px;">
                    <div style="width: 72px; height: 72px; border-radius: 50%; background: rgba(34, 197, 94, 0.15); border: 2px solid rgba(34, 197, 94, 0.4); display: flex; align-items: center; justify-content: center; margin-bottom: 16px;">
                        <i class="fas fa-check" style="color: #22c55e; font-size: 32px;"></i>
                    </div>
                    <h3 style="color: #f0f6fc; font-size: 1.2rem; font-weight: 700; margin-bottom: 6px;">Связь установлена</h3>
                    <p style="color: #94a3b8; font-size: 0.9rem; margin-bottom: 8px;">${data.phone ? '+' + data.phone : 'Сессия активна'}</p>
                    <span style="font-size: 0.8rem; color: #22c55e; background: rgba(34, 197, 94, 0.12); padding: 4px 14px; border-radius: 20px;">
                        ИИ-ассистент ${isForma ? '«Форма»' : 'Кира'} готов к работе
                    </span>
                </div>
            `;
            if (actions) actions.style.display = 'none';
            setTimeout(() => {
                closeQrModal();
            }, 2500);
            return;
        }

        // Normal connected view (DO NOT CLOSE MODAL - allow user to reconnect or switch!)
        if (title) title.innerHTML = '<i class="fab fa-whatsapp" style="color: #25D366; margin-right: 6px;"></i> Управление WhatsApp';
        if (subtitle) subtitle.textContent = `Шлюз WhatsApp Web привязан и работает штатно (${tenantTitle})`;
        const phoneDisplay = data.phone ? `+${data.phone}` : 'Номер привязан';
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 12px 6px; width: 100%;">
                <div style="position: relative; margin-bottom: 14px;">
                    <div style="width: 72px; height: 72px; border-radius: 50%; background: rgba(37, 211, 102, 0.12); border: 2px solid rgba(37, 211, 102, 0.35); display: flex; align-items: center; justify-content: center;">
                        <i class="fab fa-whatsapp" style="color: #25D366; font-size: 38px;"></i>
                    </div>
                    <span style="position: absolute; bottom: 2px; right: 2px; width: 16px; height: 16px; border-radius: 50%; background: #22c55e; border: 2px solid #161b22;" title="Онлайн"></span>
                </div>
                <div style="display: inline-flex; align-items: center; gap: 6px; padding: 4px 14px; border-radius: 20px; background: rgba(34, 197, 94, 0.15); color: #22c55e; font-size: 0.82rem; font-weight: 600; margin-bottom: 10px;">
                    <i class="fas fa-circle" style="font-size: 7px;"></i> Подключен к ${isForma ? '«Форма»' : 'Гладкая'}
                </div>
                <div style="font-size: 1.25rem; font-weight: 700; color: #f0f6fc; margin-bottom: 6px; letter-spacing: 0.5px;">${phoneDisplay}</div>
                <p style="color: #94a3b8; font-size: 0.85rem; line-height: 1.4; max-width: 330px; margin-bottom: 20px;">
                    Синхронизировано с базой <b>${isForma ? 'forma.db' : 'gladkaya.db'}</b>. Если нужно привязать другой номер или обновить связь — нажмите «Переподключить».
                </p>
                <div style="display: flex; flex-direction: column; gap: 8px; width: 100%;">
                    <button class="btn-primary" onclick="handleResetWhatsAppSession()" style="width: 100%; justify-content: center; background: linear-gradient(135deg, #f59e0b, #d97706); border: none; font-weight: 600; padding: 0.65rem 1rem;">
                        <i class="fas fa-sync-alt"></i> Переподключить (Сбросить и новый QR)
                    </button>
                    <div style="display: flex; gap: 8px; width: 100%;">
                        <button class="btn-secondary" onclick="handleRestartWhatsAppBridge()" style="flex: 1; justify-content: center; font-size: 0.85rem;">
                            <i class="fas fa-redo"></i> Перезапустить
                        </button>
                        <button class="btn-secondary" onclick="closeQrModal()" style="flex: 1; justify-content: center; font-size: 0.85rem;">
                            Закрыть
                        </button>
                    </div>
                </div>
            </div>
        `;
        if (actions) actions.style.display = 'none';
        return;
    }

    // STATE B: QR READY FOR SCANNING
    if (data.status === 'QR_READY' && data.qr) {
        isWaitingForQrScan = true;
        isResettingWhatsApp = false;
        if (title) title.innerHTML = '<i class="fab fa-whatsapp" style="color: #25D366; margin-right: 6px;"></i> Сканирование QR-кода';
        if (subtitle) subtitle.innerHTML = `Привязка для <b>${tenantTitle}</b>:<br>Откройте WhatsApp на телефоне: <b>Связанные устройства</b> ➔ <b>Привязать устройство</b>`;
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 8px 0; width: 100%;">
                <div style="padding: 12px; background: #ffffff; border-radius: 16px; box-shadow: 0 4px 24px rgba(0,0,0,0.5); margin-bottom: 14px;">
                    <img src="${data.qr}" alt="WhatsApp QR Code" style="width: 220px; height: 220px; display: block;" />
                </div>
                <div style="display: flex; align-items: center; gap: 8px; color: #94a3b8; font-size: 0.82rem; margin-bottom: 10px;">
                    <i class="fas fa-circle-notch fa-spin" style="color: #3b82f6;"></i> Ожидание сканирования камеры...
                </div>
                <div style="background: rgba(251, 191, 36, 0.1); border: 1px solid rgba(251, 191, 36, 0.3); border-radius: 10px; padding: 8px 12px; margin-bottom: 14px; font-size: 0.8rem; color: #fef3c7; text-align: center; line-height: 1.4; width: 100%;">
                    <i class="fas fa-shield-alt" style="color: #fbbf24; margin-right: 4px;"></i>
                    <b>Обязательно:</b> на телефоне должен быть активен <b>VPN</b> для стабильной сессии
                </div>
                <div style="display: flex; gap: 8px; width: 100%;">
                    <button class="btn-secondary" onclick="checkWhatsAppStatus(true)" style="flex: 1; justify-content: center; font-size: 0.85rem;">
                        <i class="fas fa-sync-alt"></i> Обновить статус
                    </button>
                    <button class="btn-secondary" onclick="handleResetWhatsAppSession()" style="flex: 1; justify-content: center; font-size: 0.85rem; color: #f59e0b;">
                        <i class="fas fa-redo"></i> Новый QR
                    </button>
                </div>
            </div>
        `;
        if (actions) actions.style.display = 'none';
        return;
    }

    // STATE C: INITIALIZING / RESTARTING / RESETTING
    if (data.status === 'INITIALIZING' || data.status === 'RESTARTING' || isResettingWhatsApp) {
        if (title) title.innerHTML = '<i class="fab fa-whatsapp" style="color: #25D366; margin-right: 6px;"></i> Подготовка WhatsApp...';
        if (subtitle) subtitle.textContent = `Инициализация моста (${tenantTitle}) и генерация QR...`;
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 36px 12px; gap: 14px;">
                <i class="fas fa-spinner fa-spin" style="font-size: 40px; color: #3b82f6;"></i>
                <div style="font-size: 1rem; font-weight: 600; color: #f0f6fc;">Запуск Chromium и создание сессии...</div>
                <p style="font-size: 0.82rem; color: #94a3b8; text-align: center; max-width: 290px; line-height: 1.4;">
                    Обычно это занимает 4-8 секунд. Новый QR-код появится на экране автоматически.
                </p>
            </div>
        `;
        if (actions) actions.style.display = 'none';
        return;
    }

    // STATE D: DISCONNECTED / BRIDGE ERROR
    if (title) title.innerHTML = '<i class="fab fa-whatsapp" style="color: #ef4444; margin-right: 6px;"></i> WhatsApp отключен';
    if (subtitle) subtitle.textContent = `Шлюз ${tenantTitle} не отвечает`;
    container.innerHTML = `
        <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 24px 12px; gap: 12px; width: 100%;">
            <div style="width: 60px; height: 60px; border-radius: 50%; background: rgba(239, 68, 68, 0.12); border: 2px solid rgba(239, 68, 68, 0.3); display: flex; align-items: center; justify-content: center; margin-bottom: 4px;">
                <i class="fas fa-plug" style="color: #ef4444; font-size: 26px;"></i>
            </div>
            <div style="font-size: 0.95rem; font-weight: 600; color: #f87171; text-align: center;">${data.message || 'Мост WhatsApp не активен'}</div>
            <p style="font-size: 0.82rem; color: #94a3b8; text-align: center; max-width: 320px; line-height: 1.4; margin-bottom: 12px;">
                Проверьте статус контейнера WhatsApp Bridge (${curTenant}) или нажмите перезапуск.
            </p>
            <div style="display: flex; gap: 8px; width: 100%;">
                <button class="btn-primary" onclick="handleRestartWhatsAppBridge()" style="flex: 1; justify-content: center; font-size: 0.85rem;">
                    <i class="fas fa-redo"></i> Перезапустить
                </button>
                <button class="btn-secondary" onclick="checkWhatsAppStatus(true)" style="justify-content: center; font-size: 0.85rem;">
                    <i class="fas fa-sync-alt"></i>
                </button>
            </div>
        </div>
    `;
    if (actions) actions.style.display = 'none';
}

async function handleResetWhatsAppSession() {
    const tenant = getCrmTenant();
    const isForma = tenant === 'forma';
    const tenantLabel = isForma ? 'Салон «Форма» (Ольга Потапова)' : 'Татьяна Гладкая';

    if (!confirm(`Вы уверены, что хотите переподключить WhatsApp для [${tenantLabel}]? Текущая привязка устройства будет сброшена, и потребуется отсканировать новый QR-код.`)) {
        return;
    }

    isResettingWhatsApp = true;
    isWaitingForQrScan = true;

    const container = document.getElementById('qr-container');
    const title = document.getElementById('qrModalTitle');
    const subtitle = document.getElementById('qrModalSubtitle');

    if (title) title.innerHTML = '<i class="fas fa-sync-alt fa-spin" style="color: #f59e0b; margin-right: 6px;"></i> Сброс сессии...';
    if (subtitle) subtitle.textContent = `Удаление старой привязки [${tenantLabel}] и генерация нового QR-кода...`;
    if (container) {
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 36px 12px; gap: 14px;">
                <i class="fas fa-spinner fa-spin" style="font-size: 40px; color: #f59e0b;"></i>
                <div style="font-size: 1rem; font-weight: 600; color: #f0f6fc;">Сброс авторизации...</div>
                <p style="font-size: 0.82rem; color: #94a3b8; text-align: center; max-width: 290px; line-height: 1.4;">
                    Очищаем сессию WhatsApp Web. Через несколько секунд появится новый QR-код.
                </p>
            </div>
        `;
    }

    try {
        await fetch('/api/whatsapp/reset-session', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ business_type: tenant })
        });
    } catch (e) {
        console.error('Reset WhatsApp failed:', e);
    }

    // Start fast polling until QR_READY
    if (qrModalPollInterval) clearInterval(qrModalPollInterval);
    let pollCount = 0;
    qrModalPollInterval = setInterval(async () => {
        pollCount++;
        const modal = document.getElementById('qrModal');
        if (!modal || !modal.classList.contains('active') || pollCount > 25) {
            clearInterval(qrModalPollInterval);
            qrModalPollInterval = null;
            return;
        }
        await checkWhatsAppStatus(true);
    }, 2000);
}

async function handleRestartWhatsAppBridge() {
    const tenant = getCrmTenant();
    isResettingWhatsApp = true;
    const container = document.getElementById('qr-container');
    if (container) {
        container.innerHTML = `
            <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 36px 12px; gap: 14px;">
                <i class="fas fa-spinner fa-spin" style="font-size: 38px; color: #3b82f6;"></i>
                <div style="font-size: 0.95rem; font-weight: 600; color: #f0f6fc;">Перезапуск шлюза WhatsApp (${tenant})...</div>
            </div>
        `;
    }
    try {
        await fetch('/api/whatsapp/restart-bridge', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ business_type: tenant })
        });
    } catch (e) {
        console.error('Restart bridge failed:', e);
    }
    setTimeout(() => {
        isResettingWhatsApp = false;
        checkWhatsAppStatus(true);
    }, 3000);
}

function showQrModal(presetTenant = null) {
    const modal = document.getElementById('qrModal');
    if (modal) {
        modal.classList.add('active');
        if (presetTenant) {
            activeModalTenant = presetTenant;
        } else if (!activeModalTenant) {
            activeModalTenant = detectUserTenant();
        }
        updateModalTenantUI();
        checkWhatsAppStatus(true);

        // Also poll every 3 seconds while modal is open
        if (qrModalPollInterval) clearInterval(qrModalPollInterval);
        qrModalPollInterval = setInterval(() => {
            if (modal.classList.contains('active')) {
                checkWhatsAppStatus(true);
            } else {
                clearInterval(qrModalPollInterval);
                qrModalPollInterval = null;
            }
        }, 3000);
    }
}

function closeQrModal() {
    const modal = document.getElementById('qrModal');
    if (modal) {
        modal.classList.remove('active');
    }
    if (qrModalPollInterval) {
        clearInterval(qrModalPollInterval);
        qrModalPollInterval = null;
    }
    isWaitingForQrScan = false;
    isResettingWhatsApp = false;
}

function updateWhatsAppAlertsUI(alertsEnabled, tenant = null) {
    const curTenant = tenant || getCrmTenant();
    const isEnabled = Boolean(alertsEnabled);
    tenantWaAlertsEnabled[curTenant] = isEnabled;

    const pill = document.getElementById('wa-alerts-pill');
    const pillIcon = document.getElementById('wa-alerts-icon');
    const pillText = document.getElementById('wa-alerts-text');

    if (pill) {
        if (isEnabled) {
            pill.style.background = 'rgba(34, 197, 94, 0.14)';
            pill.style.color = '#4ade80';
            pill.style.borderColor = 'rgba(34, 197, 94, 0.35)';
            pill.title = 'Оповещения в Telegram о неподключенном WhatsApp включены. Нажмите, чтобы отключить.';
        } else {
            pill.style.background = 'rgba(148, 163, 184, 0.14)';
            pill.style.color = '#94a3b8';
            pill.style.borderColor = 'rgba(148, 163, 184, 0.35)';
            pill.title = 'Оповещения в Telegram о неподключенном WhatsApp отключены. Нажмите, чтобы включить.';
        }
    }
    if (pillIcon) {
        pillIcon.className = isEnabled ? 'fas fa-bell' : 'fas fa-bell-slash';
    }
    if (pillText) {
        pillText.textContent = isEnabled ? 'Оповещения WA: Вкл' : 'Оповещения WA: Выкл';
    }

    const modalTitle = document.getElementById('waAlertsToggleTitle');
    const modalDesc = document.getElementById('waAlertsToggleDesc');
    const modalBtn = document.getElementById('waAlertsToggleBtn');

    if (modalTitle) {
        modalTitle.innerHTML = isEnabled
            ? '<i class="fas fa-bell" style="color: #4ade80;"></i> Оповещения в Telegram: Вкл'
            : '<i class="fas fa-bell-slash" style="color: #94a3b8;"></i> Оповещения в Telegram: Выкл';
    }
    if (modalDesc) {
        modalDesc.textContent = isEnabled
            ? 'Присылать уведомление, если WhatsApp отключился'
            : 'Оповещения о неподключенном WhatsApp отключены';
    }
    if (modalBtn) {
        if (isEnabled) {
            modalBtn.innerHTML = '<i class="fas fa-bell-slash"></i> Отключить';
            modalBtn.style.background = 'rgba(239, 68, 68, 0.14)';
            modalBtn.style.color = '#f87171';
            modalBtn.style.border = '1px solid rgba(239, 68, 68, 0.35)';
        } else {
            modalBtn.innerHTML = '<i class="fas fa-bell"></i> Включить';
            modalBtn.style.background = 'rgba(34, 197, 94, 0.15)';
            modalBtn.style.color = '#4ade80';
            modalBtn.style.border = '1px solid rgba(34, 197, 94, 0.35)';
        }
    }
}

async function handleToggleWhatsAppAlerts(event = null) {
    if (event && typeof event.stopPropagation === 'function') {
        event.stopPropagation();
    }
    const modal = document.getElementById('qrModal');
    const isModalActive = modal && modal.classList.contains('active');
    const tenant = isModalActive ? getCrmTenant() : detectUserTenant();
    const currentEnabled = tenantWaAlertsEnabled[tenant] !== false;
    const nextEnabled = !currentEnabled;

    const pill = document.getElementById('wa-alerts-pill');
    const modalBtn = document.getElementById('waAlertsToggleBtn');
    if (pill) pill.disabled = true;
    if (modalBtn) modalBtn.disabled = true;

    try {
        const res = await fetch('/api/whatsapp/alerts-settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ business_type: tenant, alerts_enabled: nextEnabled })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const savedEnabled = data.alerts_enabled !== false;
        updateWhatsAppAlertsUI(savedEnabled, tenant);

        const tenantLabel = tenant === 'forma' ? 'Салон «Форма»' : 'Т. Гладкая';
        if (typeof showToast === 'function') {
            showToast(
                savedEnabled
                    ? `🔔 Оповещения WhatsApp (${tenantLabel}) включены`
                    : `🔕 Оповещения о неподключенном WhatsApp (${tenantLabel}) отключены`
            );
        }
    } catch (e) {
        console.error('[WhatsApp Alerts Toggle Error]', e);
        if (typeof showToast === 'function') {
            showToast('Не удалось изменить настройку оповещений WhatsApp', 'error');
        }
    } finally {
        if (pill) pill.disabled = false;
        if (modalBtn) modalBtn.disabled = false;
    }
}
