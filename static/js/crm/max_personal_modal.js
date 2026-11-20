/**
 * Personal MAX Bridge & Dedicated Tenant Telegram Bot Modal Controls
 */

let maxModalAuthMode = 'qr';
let maxModalPollTimer = null;
let currentMaxStatusState = null;

function _escapeMaxHtml(str) {
    if (typeof escapeHtml === 'function') return escapeHtml(str || '');
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function showMaxPersonalModal() {
    const modal = document.getElementById('maxPersonalModal');
    if (modal) modal.classList.add('active');
    checkMaxPersonalStatus(true);
    if (maxModalPollTimer) clearInterval(maxModalPollTimer);
    maxModalPollTimer = setInterval(() => checkMaxPersonalStatus(false), 3000);
}

function closeMaxPersonalModal() {
    const modal = document.getElementById('maxPersonalModal');
    if (modal) modal.classList.remove('active');
    if (maxModalPollTimer) {
        clearInterval(maxModalPollTimer);
        maxModalPollTimer = null;
    }
}

function switchMaxAuthTab(mode) {
    maxModalAuthMode = mode === 'sms' ? 'sms' : 'qr';
    const tabQr = document.getElementById('max-tab-qr');
    const tabSms = document.getElementById('max-tab-sms');
    const panelQr = document.getElementById('max-auth-panel-qr');
    const panelSms = document.getElementById('max-auth-panel-sms');

    if (panelQr) panelQr.style.display = maxModalAuthMode === 'qr' ? 'block' : 'none';
    if (panelSms) panelSms.style.display = maxModalAuthMode === 'sms' ? 'block' : 'none';

    if (tabQr) {
        tabQr.style.background = maxModalAuthMode === 'qr' ? 'rgba(139,92,246,0.22)' : 'transparent';
        tabQr.style.color = maxModalAuthMode === 'qr' ? '#c4b5fd' : '#94a3b8';
    }
    if (tabSms) {
        tabSms.style.background = maxModalAuthMode === 'sms' ? 'rgba(139,92,246,0.22)' : 'transparent';
        tabSms.style.color = maxModalAuthMode === 'sms' ? '#c4b5fd' : '#94a3b8';
    }
}

function _renderMaxStatusBannerAndQr(data) {
    currentMaxStatusState = data;
    const status = (data?.status || 'OFFLINE').toUpperCase();
    const banner = document.getElementById('max-modal-status-banner');
    const qrContainer = document.getElementById('max-qr-container');
    const pill = document.getElementById('max-status-pill');
    const pillText = document.getElementById('max-status-text');

    if (pill && pillText) {
        if (status === 'READY') {
            pill.className = 'wa-status-pill wa-status-ready';
            const labelName = data?.name || data?.phone || 'Подключен';
            pillText.textContent = `MAX: ${labelName}`;
        } else if (status === 'QR_READY' || status === 'WAIT_CODE' || status === 'WAIT_2FA') {
            pill.className = 'wa-status-pill wa-status-qr';
            pillText.textContent = status === 'QR_READY' ? 'MAX: Ждет QR' : 'MAX: Введите код';
        } else if (status === 'CONNECTING' || status === 'STARTING') {
            pill.className = 'wa-status-pill wa-status-qr';
            pillText.textContent = 'MAX: Запуск...';
        } else {
            pill.className = 'wa-status-pill wa-status-disconnected';
            pillText.textContent = 'MAX: Отключен';
        }
    }

    if (banner) {
        const dotColor = status === 'READY' ? '#4ade80' : (status === 'QR_READY' || status === 'WAIT_CODE' || status === 'WAIT_2FA' ? '#fbbf24' : '#f87171');
        const profileInfo = data?.name || data?.phone ? ` (${_escapeMaxHtml(data.name || '')} ${_escapeMaxHtml(data.phone || '')})` : '';
        banner.innerHTML = `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${dotColor};margin-right:6px;"></span><strong>Статус:</strong> ${_escapeMaxHtml(status)}${profileInfo}<div style="font-size:0.76rem;color:#94a3b8;margin-top:3px;">${_escapeMaxHtml(data?.message || '')}</div>`;
    }

    const verifyBox = document.getElementById('max-sms-verify-box');
    const twoFaWrap = document.getElementById('max-sms-2fa-wrap');
    const twoFaHint = document.getElementById('max-sms-password-hint');
    if (status === 'WAIT_CODE' || status === 'WAIT_2FA') {
        if (verifyBox) verifyBox.style.display = 'block';
        if (twoFaWrap) twoFaWrap.style.display = status === 'WAIT_2FA' ? 'block' : 'none';
        if (twoFaHint && data?.password_hint) {
            twoFaHint.textContent = `Облачный пароль (подсказка: ${data.password_hint})`;
        }
    } else if (status === 'READY') {
        if (verifyBox) verifyBox.style.display = 'none';
    }

    if (qrContainer) {
        if (status === 'READY') {
            qrContainer.innerHTML = `
                <div style="color: #4ade80; font-size: 2.2rem; margin-bottom: 8px;"><i class="fas fa-check-circle"></i></div>
                <div style="font-weight: 600; color: #f0f6fc;">Личный MAX подключен!</div>
                <div style="font-size: 0.8rem; color: #94a3b8; margin-top: 4px;">${_escapeMaxHtml(data?.name || '')} ${_escapeMaxHtml(data?.phone || '')}</div>
            `;
        } else if (status === 'QR_READY' && data?.qr) {
            qrContainer.innerHTML = `
                <img src="${data.qr}" alt="MAX QR Code" style="width: 210px; height: 210px; border-radius: 10px; background: #fff; padding: 8px;">
                <div style="font-size: 0.78rem; color: #c4b5fd; margin-top: 8px;">Откройте MAX на телефоне → Настройки → Устройства → Сканировать QR</div>
            `;
        } else {
            qrContainer.innerHTML = `<p style="color: var(--text-muted); font-size: 0.85rem;">${_escapeMaxHtml(data?.message || 'Нажмите «Получить QR-код» для подключения')}</p>`;
        }
    }

    _updateMaxAlertsButton(data?.alerts_enabled !== false);
}

function _updateMaxAlertsButton(enabled) {
    const btn = document.getElementById('maxAlertsToggleBtn');
    if (!btn) return;
    if (enabled) {
        btn.style.background = 'rgba(34, 197, 94, 0.14)';
        btn.style.color = '#4ade80';
        btn.style.borderColor = 'rgba(34, 197, 94, 0.35)';
        btn.innerHTML = '<i class="fas fa-bell"></i> Включены';
    } else {
        btn.style.background = 'rgba(239, 68, 68, 0.14)';
        btn.style.color = '#f87171';
        btn.style.borderColor = 'rgba(239, 68, 68, 0.35)';
        btn.innerHTML = '<i class="fas fa-bell-slash"></i> Отключены';
    }
}

async function checkMaxPersonalStatus(manual = false) {
    try {
        const res = await fetch('/api/max-personal/status');
        if (!res.ok) return;
        const data = await res.json();
        _renderMaxStatusBannerAndQr(data);
        if (manual && typeof showToast === 'function') {
            showToast(`MAX статус: ${data.status}`, 'info');
        }
    } catch (e) {
        console.error('MAX personal status check failed', e);
    }
}

async function handleStartMaxQrAuth() {
    const btn = document.getElementById('max-start-qr-btn');
    if (btn) btn.disabled = true;
    try {
        switchMaxAuthTab('qr');
        const res = await fetch('/api/max-personal/auth/qr', { method: 'POST' });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка запуска QR');
        _renderMaxStatusBannerAndQr(data);
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка QR MAX', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function handleRequestMaxSmsCode() {
    const phoneInput = document.getElementById('max-sms-phone');
    const phone = (phoneInput?.value || '').trim();
    if (!phone) {
        if (typeof showToast === 'function') showToast('Введите номер телефона', 'warning');
        return;
    }
    const btn = document.getElementById('max-request-code-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/max-personal/auth/request-code', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ phone }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка отправки SMS');
        const verifyBox = document.getElementById('max-sms-verify-box');
        if (verifyBox) verifyBox.style.display = 'block';
        _renderMaxStatusBannerAndQr(data);
        if (typeof showToast === 'function') showToast('Код запрошен, проверьте SMS/MAX', 'success');
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка SMS авторизации', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function handleSubmitMaxSmsCode() {
    const code = (document.getElementById('max-sms-code')?.value || '').trim();
    const password = document.getElementById('max-sms-password')?.value || '';
    if (!code && !password) {
        if (typeof showToast === 'function') showToast('Введите код из SMS', 'warning');
        return;
    }
    const btn = document.getElementById('max-submit-code-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/max-personal/auth/submit-code', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code, password }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка подтверждения кода');
        _renderMaxStatusBannerAndQr(data);
        if (data.status === 'READY' && typeof showToast === 'function') {
            showToast('Личный MAX успешно подключен!', 'success');
        } else if (data.status === 'WAIT_2FA' && typeof showToast === 'function') {
            showToast('Введите облачный пароль 2FA', 'info');
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка входа MAX', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function handleResetMaxSession() {
    if (!confirm('Сбросить текущую сессию личного MAX?')) return;
    try {
        const res = await fetch('/api/max-personal/reset-session', { method: 'POST' });
        const data = await res.json();
        _renderMaxStatusBannerAndQr(data);
        if (typeof showToast === 'function') showToast('Сессия MAX сброшена', 'info');
    } catch (e) {
        if (typeof showToast === 'function') showToast('Не удалось сбросить сессию MAX', 'error');
    }
}

async function handleRestartMaxBridge() {
    try {
        const res = await fetch('/api/max-personal/restart-bridge', { method: 'POST' });
        const data = await res.json();
        _renderMaxStatusBannerAndQr(data);
        if (typeof showToast === 'function') showToast('MAX мост перезапущен', 'info');
    } catch (e) {
        if (typeof showToast === 'function') showToast('Ошибка перезапуска моста MAX', 'error');
    }
}

async function handleToggleMaxAlerts(event) {
    if (event) event.stopPropagation();
    const currentlyEnabled = currentMaxStatusState?.alerts_enabled !== false;
    try {
        const res = await fetch('/api/max-personal/alerts-settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ alerts_enabled: !currentlyEnabled }),
        });
        const data = await res.json();
        if (currentMaxStatusState) currentMaxStatusState.alerts_enabled = data.alerts_enabled;
        _updateMaxAlertsButton(data.alerts_enabled);
        if (typeof showToast === 'function') {
            showToast(data.alerts_enabled ? 'Оповещения MAX включены' : 'Оповещения MAX отключены', 'info');
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast('Ошибка изменения настроек оповещений', 'error');
    }
}

/* ---------- Dedicated Tenant Telegram Bot Modal ---------- */

async function checkTenantTelegramConfig() {
    try {
        const res = await fetch('/api/telegram/tenant-config');
        if (!res.ok) return null;
        const data = await res.json();
        const pill = document.getElementById('tg-bot-pill');
        const pillText = document.getElementById('tg-bot-pill-text');
        if (pill && pillText) {
            if (data.configured && data.bot_username) {
                pillText.textContent = `TG: @${data.bot_username}`;
                pill.style.background = 'rgba(34, 197, 94, 0.14)';
                pill.style.color = '#4ade80';
                pill.style.borderColor = 'rgba(34, 197, 94, 0.35)';
            } else if (data.configured) {
                pillText.textContent = 'TG-бот: Настроен';
                pill.style.background = 'rgba(56, 189, 248, 0.14)';
                pill.style.color = '#38bdf8';
                pill.style.borderColor = 'rgba(56, 189, 248, 0.35)';
            } else {
                pillText.textContent = 'TG-бот: Не настроен';
                pill.style.background = 'rgba(251, 191, 36, 0.15)';
                pill.style.color = '#fbbf24';
                pill.style.borderColor = 'rgba(251, 191, 36, 0.35)';
            }
        }
        _renderTenantTelegramInfo(data);
        return data;
    } catch (e) {
        console.error('Telegram tenant config check failed', e);
        return null;
    }
}

function _renderTenantTelegramInfo(data) {
    const infoEl = document.getElementById('tg-modal-current-info');
    const chatInput = document.getElementById('tg-admin-chat-ids-input');
    if (chatInput && data?.admin_chat_ids_str !== undefined && !chatInput.value) {
        chatInput.value = data.admin_chat_ids_str || '';
    }
    if (!infoEl || !data) return;

    const botLine = data.bot_username
        ? `@${_escapeMaxHtml(data.bot_username)} (${_escapeMaxHtml(data.bot_name || '')})`
        : (data.configured ? 'Токен задан (проверка Telegram...)' : 'Не задан');
    const webhookLine = data.current_webhook_url
        ? _escapeMaxHtml(data.current_webhook_url)
        : `Не установлен (ожидается ${_escapeMaxHtml(data.webhook_url || '')})`;

    infoEl.innerHTML = `
        <div><strong>Бот:</strong> ${botLine}</div>
        <div><strong>Токен:</strong> ${_escapeMaxHtml(data.token_masked || 'не настроен')} (${_escapeMaxHtml(data.source || 'none')})</div>
        <div><strong>Chat ID:</strong> ${_escapeMaxHtml(data.admin_chat_ids_str || 'не задан')}</div>
        <div><strong>Webhook:</strong> <span style="word-break: break-all;">${webhookLine}</span></div>
    `;
}

async function showTenantTelegramModal() {
    const modal = document.getElementById('tenantTelegramModal');
    if (modal) modal.classList.add('active');
    const tokenInput = document.getElementById('tg-bot-token-input');
    if (tokenInput) tokenInput.value = '';
    const data = await checkTenantTelegramConfig();
    const chatInput = document.getElementById('tg-admin-chat-ids-input');
    if (chatInput && data?.admin_chat_ids_str !== undefined) {
        chatInput.value = data.admin_chat_ids_str || '';
    }
}

function closeTenantTelegramModal() {
    const modal = document.getElementById('tenantTelegramModal');
    if (modal) modal.classList.remove('active');
}

async function handleSaveTenantTelegramConfig() {
    const botToken = (document.getElementById('tg-bot-token-input')?.value || '').trim();
    const adminChatIds = (document.getElementById('tg-admin-chat-ids-input')?.value || '').trim();
    const btn = document.getElementById('tg-save-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/telegram/tenant-config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                bot_token: botToken || null,
                admin_chat_ids: adminChatIds,
            }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка сохранения настроек Telegram');
        _renderTenantTelegramInfo(data);
        await checkTenantTelegramConfig();
        if (typeof showToast === 'function') showToast('Настройки отдельного Telegram-бота сохранены', 'success');
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка сохранения Telegram', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function handleSendTenantTelegramTest() {
    const btn = document.getElementById('tg-test-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/telegram/tenant-test', { method: 'POST' });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Не удалось отправить тест');
        if (typeof showToast === 'function') showToast(`Тест отправлен в ${data.sent_to?.join(', ')}`, 'success');
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка отправки теста в Telegram', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function handleRegisterTenantTelegramWebhook() {
    const btn = document.getElementById('tg-webhook-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/telegram/tenant-set-webhook', { method: 'POST' });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка привязки Webhook');
        await checkTenantTelegramConfig();
        if (typeof showToast === 'function') showToast(`Webhook привязан: ${data.webhook_url}`, 'success');
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка привязки Webhook', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

/* ---------- Official MAX Bot API Modal ---------- */

async function checkTenantMaxBotConfig() {
    try {
        const res = await fetch('/api/maxbot/tenant-config');
        if (!res.ok) return null;
        const data = await res.json();
        const pill = document.getElementById('maxbot-pill');
        const pillText = document.getElementById('maxbot-pill-text');
        if (pill && pillText) {
            if (data.configured) {
                pill.className = 'wa-status-pill wa-status-ready';
                pillText.textContent = data.bot_name ? `MAX-бот: ${data.bot_name}` : 'MAX-бот: Активен';
            } else {
                pill.className = 'wa-status-pill wa-status-disconnected';
                pillText.textContent = 'MAX-бот: Не настроен';
            }
        }
        _renderTenantMaxBotInfo(data);
        return data;
    } catch (e) {
        console.error('Tenant MAX Bot config check failed', e);
        return null;
    }
}

function _renderTenantMaxBotInfo(data) {
    const infoEl = document.getElementById('maxbot-modal-current-info');
    const nameInput = document.getElementById('maxbot-name-input');
    if (nameInput && data?.bot_name && !nameInput.value) {
        nameInput.value = data.bot_name;
    }
    if (!infoEl || !data) return;

    infoEl.innerHTML = `
        <div><strong>Статус:</strong> ${data.configured ? 'Настроен' : 'Ожидает токен'} (${_escapeMaxHtml(data.source || 'none')})</div>
        <div><strong>Токен:</strong> ${_escapeMaxHtml(data.token_masked || 'не задан')}</div>
        <div><strong>Имя бота:</strong> ${_escapeMaxHtml(data.bot_name || '—')}</div>
        <div><strong>Webhook:</strong> <span style="word-break: break-all;">${_escapeMaxHtml(data.webhook_url || '')}</span></div>
    `;
}

async function showTenantMaxBotModal() {
    const modal = document.getElementById('tenantMaxBotModal');
    if (modal) modal.classList.add('active');
    const tokenInput = document.getElementById('maxbot-token-input');
    if (tokenInput) tokenInput.value = '';
    await checkTenantMaxBotConfig();
}

function closeTenantMaxBotModal() {
    const modal = document.getElementById('tenantMaxBotModal');
    if (modal) modal.classList.remove('active');
}

async function handleSaveTenantMaxBotConfig() {
    const botToken = (document.getElementById('maxbot-token-input')?.value || '').trim();
    const botName = (document.getElementById('maxbot-name-input')?.value || '').trim();
    const btn = document.getElementById('maxbot-save-btn');
    if (btn) btn.disabled = true;
    try {
        const res = await fetch('/api/maxbot/tenant-config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                bot_token: botToken || null,
                bot_name: botName || null,
            }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Ошибка сохранения токена MAX-бота');
        _renderTenantMaxBotInfo(data);
        await checkTenantMaxBotConfig();
        if (typeof showToast === 'function') showToast('Настройки официального MAX-бота сохранены', 'success');
    } catch (e) {
        if (typeof showToast === 'function') showToast(e.message || 'Ошибка сохранения MAX-бота', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}
