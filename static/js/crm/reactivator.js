/**
 * CRM Module: reactivator.js
 * Reactivator campaigns, clients list and batch targeting
 */

/**
 * CRM Module: reactivator.js
 * Extracted during architectural refactoring
 */

        function startReactivatorTabPolling() {
            if (reactivatorTabPollIntervalId) clearInterval(reactivatorTabPollIntervalId);
            reactivatorTabPollIntervalId = setInterval(() => {
                const navElem = document.getElementById('nav-reactivator');
                if (navElem && navElem.classList.contains('active')) {
                    fetchReactivationStats();
                    fetchReactivationClients();
                } else {
                    if (reactivatorTabPollIntervalId) {
                        clearInterval(reactivatorTabPollIntervalId);
                        reactivatorTabPollIntervalId = null;
                    }
                }
            }, 5000);
        }

        // ====================================================================
        // REACTIVATOR & CAMPAIGN LOGIC
        // ====================================================================
        async function fetchReactivationStats() {
            try {
                const res = await fetch('/api/reactivation/stats');
                if (!res.ok) return;
                const stats = await res.json();

                document.getElementById('react-stat-sleeping').textContent = stats.sleeping;
                document.getElementById('react-stat-active').textContent = stats.active;
                document.getElementById('react-stat-paused').textContent = stats.paused;
                document.getElementById('react-stat-reactivated').textContent = stats.reactivated;
                document.getElementById('react-stat-roi').textContent = `${stats.roi ? stats.roi.toLocaleString() : 0} ₽`;

                const banner = document.getElementById('paused-alert-banner');
                const bannerText = document.getElementById('paused-alert-text');
                if (stats.paused > 0) {
                    banner.style.display = 'flex';
                    bannerText.textContent = `⚠️ Внимание: ${stats.paused} клиент(ов) на паузе ожидают ответа человека! Нажмите для фильтрации.`;
                } else {
                    banner.style.display = 'none';
                }
            } catch (e) { console.error(e); }
        }

        let currentCockpitTenant = 'all';
        let currentEmployeeFilter = 'all';

        async function fetchReactivationClients() {
            try {
                let url = '/api/reactivation/clients';
                if (currentCockpitTenant && currentCockpitTenant !== 'all') {
                    url += `?business_type=${encodeURIComponent(currentCockpitTenant)}`;
                }
                const res = await fetch(url);
                if (!res.ok) return;
                allReactivationClients = await res.json();
                applyReactivationFilters();
                updateCockpitPilotBadge();
            } catch (e) { console.error(e); }
        }

        async function updateCockpitPilotBadge() {
            try {
                const isAdmin = window.currentUser && (((window.currentUser.role || '').toLowerCase() === 'admin') || ((window.currentUser.username || '').toLowerCase() === 'admin'));
                if (!isAdmin) return;
                const res = await fetch('/api/crm/cockpit/summary');
                if (!res.ok) return;
                const data = await res.json();
                const badge = document.getElementById('cockpit-pilot-badge');
                if (badge && data.total_sessions !== undefined) {
                    badge.innerHTML = `<i class="fas fa-comments"></i> Сессий: ${data.total_sessions} | 🔴 SOS: ${data.attention_count || 0}`;
                }
            } catch (e) { console.debug('Cockpit summary fetch:', e); }
        }

        function selectCockpitTenant(tenant) {
            currentCockpitTenant = tenant;
            document.querySelectorAll('.cockpit-pilot-card .btn-action').forEach(b => {
                if (b.id && b.id.startsWith('pilot-t-')) {
                    b.classList.remove('active-pilot-tenant');
                    b.style.background = '';
                }
            });
            const activeBtn = document.getElementById(`pilot-t-${tenant}`);
            if (activeBtn) {
                activeBtn.classList.add('active-pilot-tenant');
                activeBtn.style.background = 'rgba(255, 255, 255, 0.15)';
            }
            fetchReactivationClients();
            if (typeof fetchReactivationStats === 'function') {
                fetchReactivationStats();
            }
        }

        function filterByEmployeeRole(role) {
            currentEmployeeFilter = (currentEmployeeFilter === role) ? 'all' : role;
            ['receptionist', 'manager'].forEach(r => {
                const btn = document.getElementById(`pilot-role-${r}`);
                if (btn) {
                    btn.style.boxShadow = (currentEmployeeFilter === r) ? '0 0 0 2px #fff' : '';
                }
            });
            applyReactivationFilters();
        }

        function filterByCockpitAttention() {
            filterReactivationByStatus('paused');
            const alertBtn = document.getElementById('pilot-role-attention');
            if (alertBtn) {
                alertBtn.style.boxShadow = '0 0 0 2px #ef4444';
                setTimeout(() => { alertBtn.style.boxShadow = ''; }, 1500);
            }
        }

        function filterReactivationByStatus(status) {
            activeReactivationFilter = status;
            selectedBroadcastPhones.clear();
            document.querySelectorAll('#section-reactivator .sub-tab').forEach(c => c.classList.remove('active'));
            const map = {'all':'chip-all','sleeping':'chip-sleeping','active':'chip-active','paused':'chip-paused','reactivated':'chip-reactivated'};
            if (map[status] && document.getElementById(map[status])) {
                document.getElementById(map[status]).classList.add('active');
            }
            applyReactivationFilters();
        }

        function applyReactivationFilters() {
            const query = (document.getElementById('reactSearchInput')?.value || '').toLowerCase().trim();
            filteredReactivationClients = allReactivationClients || [];

            if (activeReactivationFilter !== 'all') {
                filteredReactivationClients = filteredReactivationClients.filter(c => c.status === activeReactivationFilter);
            }

            if (query) {
                filteredReactivationClients = filteredReactivationClients.filter(c => {
                    const name = (c.name || '').toLowerCase();
                    const phone = (c.phone || '').toLowerCase();
                    return name.includes(query) || phone.includes(query);
                });
            }

            renderReactivationClientsTable(filteredReactivationClients);
        }

        function renderReactivationClientsTable(list) {
            const tbody = document.getElementById('reactClientsTbody');
            if (!tbody) return;

            if (list.length === 0) {
                tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 1.5rem;">Клиенты не найдены</td></tr>';
                tbody.dataset.renderedSignature = '__empty__';
                tbody.dataset.selectedPhone = String(selectedClientPhone || '');
                updateReactSelectionUI();
                return;
            }

            // Проверка сигнатуры списка: если состав, статусы и балансы не изменились, не сбрасываем DOM
            const signature = list.map(c => `${c.phone}_${c.status}_${c.balance || ''}`).join('|');
            const isChatSelectedSame = tbody.dataset.selectedPhone === String(selectedClientPhone || '');
            if (tbody.dataset.renderedSignature === signature && isChatSelectedSame) {
                updateReactTableRowsCheckedState();
                updateReactSelectionUI();
                return;
            }

            tbody.dataset.renderedSignature = signature;
            tbody.dataset.selectedPhone = String(selectedClientPhone || '');
            tbody.innerHTML = '';

            list.forEach(c => {
                const tr = document.createElement('tr');
                const isChatSelected = selectedClientPhone === c.phone;
                const isBroadcastChecked = selectedBroadcastPhones.has(c.phone);

                if (isChatSelected) tr.classList.add('selected');
                if (isBroadcastChecked) tr.classList.add('broadcast-selected');

                tr.onclick = () => selectReactivationClient(c.phone, c.name);

                let badge = '';
                if (c.status === 'reactivated') badge = '<span class="badge-chip badge-reactivated">Записан</span>';
                else if (c.status === 'active') badge = '<span class="badge-chip badge-active">ИИ Активен</span>';
                else if (c.status === 'paused') badge = '<span class="badge-chip badge-paused">Пауза ИИ</span>';
                else badge = '<span class="badge-chip badge-sleeping">Спит</span>';

                tr.innerHTML = `
                    <td style="text-align: center; width: 40px;" onclick="event.stopPropagation()">
                        <input type="checkbox" class="react-client-cb" ${isBroadcastChecked ? 'checked' : ''} onchange="toggleReactClientSelection('${escapeHtml(c.phone)}', this.checked)">
                    </td>
                    <td><strong>${escapeHtml(c.name)}</strong></td>
                    <td><code>${escapeHtml(c.phone)}</code></td>
                    <td>${escapeHtml(c.balance || '0 ₽')}</td>
                    <td>${badge}</td>
                `;
                tbody.appendChild(tr);
            });

            updateReactSelectionUI();
        }

        function toggleReactClientSelection(phone, checked) {
            if (checked) {
                selectedBroadcastPhones.add(phone);
            } else {
                selectedBroadcastPhones.delete(phone);
            }
            updateReactTableRowsCheckedState();
            updateReactSelectionUI();
        }

        function selectAllFilteredReactClients() {
            filteredReactivationClients.forEach(c => {
                if (c.phone) selectedBroadcastPhones.add(c.phone);
            });
            updateReactTableRowsCheckedState();
            updateReactSelectionUI();
        }

        function selectTopNReactClients(n) {
            const topList = filteredReactivationClients.slice(0, n);
            topList.forEach(c => {
                if (c.phone) selectedBroadcastPhones.add(c.phone);
            });
            updateReactTableRowsCheckedState();
            updateReactSelectionUI();
        }

        function clearReactSelection() {
            selectedBroadcastPhones.clear();
            updateReactTableRowsCheckedState();
            updateReactSelectionUI();
        }

        function toggleSelectAllReactClients(checked) {
            if (checked) {
                filteredReactivationClients.forEach(c => {
                    if (c.phone) selectedBroadcastPhones.add(c.phone);
                });
            } else {
                filteredReactivationClients.forEach(c => {
                    if (c.phone) selectedBroadcastPhones.delete(c.phone);
                });
            }
            updateReactTableRowsCheckedState();
            updateReactSelectionUI();
        }

        function updateReactTableRowsCheckedState() {
            const tbody = document.getElementById('reactClientsTbody');
            if (!tbody) return;
            const rows = tbody.querySelectorAll('tr');
            rows.forEach(tr => {
                const cb = tr.querySelector('.react-client-cb');
                if (cb) {
                    const phone = cb.getAttribute('onchange')?.match(/'([^']+)'/)?.[1];
                    if (phone) {
                        const isChecked = selectedBroadcastPhones.has(phone);
                        cb.checked = isChecked;
                        if (isChecked) {
                            tr.classList.add('broadcast-selected');
                        } else {
                            tr.classList.remove('broadcast-selected');
                        }
                    }
                }
            });
        }

        function updateReactSelectionUI() {
            const count = selectedBroadcastPhones.size;
            const badge = document.getElementById('reactSelectedCountBadge');
            if (badge) {
                badge.textContent = count;
                badge.className = count > 0 ? 'badge-chip badge-active' : 'badge-chip badge-sleeping';
            }

            const totalSpan = document.getElementById('reactTotalCountSpan');
            if (totalSpan) {
                totalSpan.textContent = filteredReactivationClients.length;
            }

            const launchBtnBadge = document.getElementById('launchBtnCountBadge');
            if (launchBtnBadge) {
                if (count > 0) {
                    launchBtnBadge.textContent = count;
                    launchBtnBadge.style.display = 'inline-block';
                } else {
                    launchBtnBadge.style.display = 'none';
                }
            }

            const masterCb = document.getElementById('reactSelectAllCheckbox');
            if (masterCb) {
                const totalFiltered = filteredReactivationClients.length;
                if (totalFiltered === 0) {
                    masterCb.checked = false;
                    masterCb.indeterminate = false;
                } else {
                    const selectedInFiltered = filteredReactivationClients.filter(c => selectedBroadcastPhones.has(c.phone)).length;
                    if (selectedInFiltered === totalFiltered) {
                        masterCb.checked = true;
                        masterCb.indeterminate = false;
                    } else if (selectedInFiltered > 0) {
                        masterCb.checked = false;
                        masterCb.indeterminate = true;
                    } else {
                        masterCb.checked = false;
                        masterCb.indeterminate = false;
                    }
                }
            }
        }



        function setQuickPrompt(type) {
            const currentBiz = (window.currentUser && window.currentUser.business_type) || 'gladkaya';
            const ch = (window.currentUser?.ui_config?.primary_channel || '').toLowerCase();
            const isForma = currentBiz === 'forma' || currentBiz === 'potapova';
            const isMaxCabinet = ch === 'max_personal' || ch === 'maxbot' || currentBiz === 'test';

            const templates = {
                'promo': isMaxCabinet
                    ? `Здравствуйте, {имя}! ✨\n\nПриглашаю на персональный косметологический уход и диагностику состояния кожи в этом месяце! 🌸\n🍀 Скидка 15% на первый комплексный уход для лица\n🍀 Подбор домашнего ухода по типу кожи в ПОДАРОК 🎁\n\nНапишите в ответном сообщении удобный день — подберем окошко!`
                    : (isForma 
                        ? `Здравствуйте, {имя}! 🌸\n\nСпециальное предложение от студии «Форма»! ❤️🔥\n🍀 Комплексный уход и восстанавливающие процедуры со скидкой 15%!\n🍀 Консультация мастера и индивидуальный подбор домашнего ухода в ПОДАРОК! 🎁\n🍀 При записи на этой неделе — дополнительный приятный бонус! 💇‍♀️✨\n\nКоличество свободных окошек ограничено. Подберем для вас удобное время?`
                        : `Здравствуйте, {имя}! 🌸\n\nСпециальное предложение от студии красоты! 🔥\n🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\nЗаписаться или задать вопрос можно прямо в ответном сообщении! ☝🏼`),
                'cream': `Здравствуйте, {имя}! 🌸\n\nПодскажите, пожалуйста, как ваш крем ({крем})? Не закончился ли еще флакончик? 🥰\nСейчас для домашнего ухода отлично подойдет наше новое средство, которое идеально дополняет уход и помогает сохранять свежесть кожи! ✨\n\nПодберем для вас крем на этот сезон?`,
                'procedure': `Здравствуйте, {имя}! 🌸\n\nПрошло уже некоторое время с вашей последней процедуры — «{процедура}». 💆‍♀️\nЧтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\nУ нас есть свободные окошки на этой неделе. Подберем для вас удобное время?`
            };

            const textarea = document.getElementById('campaign-prompt');
            textarea.value = templates[type] || '';
            textarea.focus();
            autoResizeTextarea(textarea);
        }

        function insertVariable(varTag) {
            const textarea = document.getElementById('campaign-prompt');
            const start = textarea.selectionStart || textarea.value.length;
            const end = textarea.selectionEnd || textarea.value.length;
            const val = textarea.value;
            textarea.value = val.substring(0, start) + varTag + val.substring(end);
            textarea.focus();
            textarea.selectionStart = textarea.selectionEnd = start + varTag.length;
            autoResizeTextarea(textarea);
        }

        function toggleRawMode(isRaw) {
            const nameCb = document.getElementById('broadcast-opt-name');
            const footerCb = document.getElementById('broadcast-opt-footer');
            if (isRaw) {
                if (nameCb) nameCb.checked = false;
                if (footerCb) footerCb.checked = false;
            } else {
                if (nameCb) nameCb.checked = true;
                if (footerCb) footerCb.checked = true;
            }
        }

        function onBroadcastOptionChange() {
            const rawCb = document.getElementById('broadcast-opt-raw');
            const nameCb = document.getElementById('broadcast-opt-name');
            const footerCb = document.getElementById('broadcast-opt-footer');
            if (rawCb && rawCb.checked && ((nameCb && nameCb.checked) || (footerCb && footerCb.checked))) {
                rawCb.checked = false;
            }
        }

        async function composeWithAI() {
            const textarea = document.getElementById('campaign-prompt');
            const currentVal = textarea.value.trim();
            const idea = prompt("Опишите задачу или тему рассылки (например: скидка 20% на маникюр в пятницу):", currentVal);
            if (!idea) return;

            document.getElementById('terminal-section').style.display = 'block';
            addLog('✨ Нейросеть составляет продающий текст для WhatsApp рассылки...', 'system');

            try {
                const res = await fetch('/api/reactivation/ai_compose', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({prompt: idea})
                });
                if (res.ok) {
                    const data = await res.json();
                    textarea.value = data.text;
                    autoResizeTextarea(textarea);
                    addLog('✨ Текст успешно составлен и помещен в поле! Вы можете отредактировать его.', 'success');
                } else {
                    addLog('Не удалось составить текст через ИИ.', 'error');
                }
            } catch (e) {
                addLog(`Ошибка составления текста ИИ: ${e.message}`, 'error');
            }
        }

        function launchCampaign() {
            const count = selectedBroadcastPhones.size;
            const titleEl = document.getElementById('launchCampaignModalTitle');
            const bodyEl = document.getElementById('launchCampaignModalBody');
            const confirmBtn = document.getElementById('launchConfirmBtn');

            if (count > 0) {
                const selectedClients = (allReactivationClients || []).filter(c => selectedBroadcastPhones.has(c.phone));
                let previewNames = selectedClients.slice(0, 5).map(c => `<b>${escapeHtml(c.name || 'Клиент')}</b> (<span style="font-family: monospace;">+${escapeHtml(c.phone)}</span>)`).join(', ');
                if (selectedClients.length > 5) {
                    previewNames += `<br><span style="color: var(--text-muted); font-size: 0.8rem;">... и ещё ${selectedClients.length - 5} контактов</span>`;
                }

                // Превью сформированного сообщения для первого получателя
                const promptVal = document.getElementById('campaign-prompt')?.value || '';
                const rawName = selectedClients[0]?.name || selectedClients[0]?.first_name || '';
                const firstName = typeof window.extractFirstName === 'function'
                    ? window.extractFirstName(rawName)
                    : (selectedClients[0]?.first_name || (rawName.trim().split(' ')[0] || 'Клиент'));
                const previewMsg = buildPersonalizedMessageForClient(selectedClients[0], promptVal) || '(Стандартная акция салона)';
                const ch = (window.currentUser?.ui_config?.primary_channel || '').toLowerCase();
                const isMaxCabinet = ch === 'max_personal' || ch === 'maxbot' || (window.currentUser?.business_type || '').toLowerCase() === 'test';

                titleEl.innerHTML = isMaxCabinet
                    ? `<i class="fas fa-comment-dots" style="color: #8b5cf6;"></i> Подтверждение рассылки в MAX`
                    : `<i class="fab fa-whatsapp" style="color: #25D366;"></i> Подтверждение рассылки`;
                bodyEl.innerHTML = `
                    <div style="background: rgba(37, 211, 102, 0.1); border: 1px solid rgba(37, 211, 102, 0.3); border-radius: 10px; padding: 1rem; margin-bottom: 0.85rem; text-align: left;">
                        <div style="font-weight: 700; color: #4ade80; margin-bottom: 0.5rem; display: flex; align-items: center; gap: 0.4rem;">
                            <i class="fas fa-check-circle"></i> Выбрано получателей: ${count}
                        </div>
                        <div style="font-size: 0.85rem; color: var(--text-main); line-height: 1.5; max-height: 90px; overflow-y: auto;">
                            ${previewNames}
                        </div>
                    </div>
                    <div style="background: rgba(255, 255, 255, 0.03); border: 1px solid var(--border-color); border-radius: 10px; padding: 0.85rem; margin-bottom: 1rem; text-align: left;">
                        <div style="font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.5px; color: var(--accent-purple-light); margin-bottom: 0.4rem; font-weight: 600;">
                            💬 Превью сообщения для первого клиента (${escapeHtml(firstName)}):
                        </div>
                        <div style="font-size: 0.85rem; color: #e2e8f0; white-space: pre-wrap; line-height: 1.45; max-height: 120px; overflow-y: auto; font-family: inherit;">
                            ${escapeHtml(previewMsg)}
                        </div>
                    </div>
                    <p style="color: var(--text-muted); font-size: 0.92rem; margin-bottom: 0.5rem;">
                        Рассылка будет отправлена <strong>по этим ${count} выбранным контактам</strong>.
                    </p>
                `;
                confirmBtn.style.display = 'inline-flex';
                confirmBtn.innerHTML = `<i class="fas fa-paper-plane"></i> Отправить (${count})`;
            } else {
                titleEl.innerHTML = `<i class="fas fa-exclamation-triangle" style="color: #f59e0b;"></i> Контакты не выбраны`;
                bodyEl.innerHTML = `
                    <div style="background: rgba(245, 158, 11, 0.1); border: 1px solid rgba(245, 158, 11, 0.3); border-radius: 10px; padding: 1rem; margin-bottom: 1rem; text-align: left;">
                        <div style="font-weight: 700; color: #fbbf24; margin-bottom: 0.4rem; display: flex; align-items: center; gap: 0.4rem;">
                            <i class="fas fa-hand-paper"></i> Выберите контакты для рассылки
                        </div>
                        <div style="font-size: 0.85rem; color: var(--text-muted); line-height: 1.4;">
                            Чтобы избежать случайной отправки сообщений сразу всей базе, отметьте галочками контакты в таблице слева или выберите быстрый вариант:
                        </div>
                    </div>
                    <div style="display: flex; flex-direction: column; gap: 0.5rem; margin-top: 0.75rem;">
                        <button type="button" class="btn-action" style="justify-content: center; padding: 0.6rem;" onclick="selectAllFilteredReactClients(); launchCampaign();">
                            <i class="fas fa-check-double"></i> Выбрать все контакты списка (${filteredReactivationClients.length})
                        </button>
                        <button type="button" class="btn-action" style="justify-content: center; padding: 0.6rem;" onclick="selectTopNReactClients(5); launchCampaign();">
                            <i class="fas fa-users"></i> Выбрать первые 5 контактов
                        </button>
                    </div>
                `;
                confirmBtn.style.display = 'none';
            }

            document.getElementById('launchCampaignModal').classList.add('active');
        }

        function closeLaunchCampaignModal() {
            document.getElementById('launchCampaignModal').classList.remove('active');
        }

        async function confirmLaunchCampaign() {
            closeLaunchCampaignModal();
            const prompt = document.getElementById('campaign-prompt').value;
            const isRaw = document.getElementById('broadcast-opt-raw')?.checked || false;
            const inclFooter = document.getElementById('broadcast-opt-footer')?.checked !== false;
            const inclName = document.getElementById('broadcast-opt-name')?.checked !== false;
            const delay = parseFloat(document.getElementById('campaign-delay').value) || 6.0;
            const limit = parseInt(document.getElementById('campaign-limit').value) || 0;
            const target_phones = Array.from(selectedBroadcastPhones);

            if (target_phones.length === 0) {
                alert('Пожалуйста, выберите хотя бы один контакт галочкой в таблице для отправки рассылки.');
                return;
            }

            document.getElementById('terminal-section').style.display = 'block';
            addLog(`Инициализация целевой рассылки по ${target_phones.length} контактам (пауза ${delay}с)...`, 'system');

            try {
                const res = await fetch('/api/reactivation/launch', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        prompt,
                        delay_sec: delay,
                        limit,
                        target_phones,
                        raw_mode: isRaw,
                        include_footer: inclFooter,
                        include_name: inclName
                    })
                });
                if (res.ok) {
                    const data = await res.json();
                    addLog(data.message, 'success');
                    if (campaignPollIntervalId) clearInterval(campaignPollIntervalId);
                    campaignPollIntervalId = setInterval(pollCampaignStatus, 1500);
                } else {
                    const err = await res.json();
                    addLog(`Ошибка: ${err.detail || 'Не удалось запустить рассылку'}`, 'error');
                }
            } catch (e) { addLog(`Ошибка: ${e.message}`, 'error'); }
        }

        let lastLogCount = 0;
        async function pollCampaignStatus() {
            try {
                const res = await fetch('/api/reactivation/campaign_status');
                if (!res.ok) return;
                const data = await res.json();

                if (data.logs && data.logs.length > lastLogCount) {
                    for (let i = lastLogCount; i < data.logs.length; i++) {
                        addLog(data.logs[i], 'system');
                    }
                    lastLogCount = data.logs.length;
                }

                if (!data.is_running && campaignPollIntervalId) {
                    clearInterval(campaignPollIntervalId);
                    addLog('Рассылка завершена!', 'success');
                    fetchReactivationStats();
                    fetchReactivationClients();
                }
            } catch (e) { console.error(e); }
        }

        async function startCampaign() {
            const prompt = document.getElementById('campaign-prompt').value;
            const isRaw = document.getElementById('broadcast-opt-raw')?.checked || false;
            const inclFooter = document.getElementById('broadcast-opt-footer')?.checked !== false;
            const inclName = document.getElementById('broadcast-opt-name')?.checked !== false;
            const target_phones = selectedBroadcastPhones.size > 0 ? Array.from(selectedBroadcastPhones) : null;
            document.getElementById('terminal-section').style.display = 'block';
            
            if (target_phones) {
                addLog(`Генерация черновиков для выбранных ${target_phones.length} контактов по вашему тексту...`, 'system');
            } else {
                addLog('Генерация черновиков сообщений для всей базы по вашему тексту...', 'system');
            }

            try {
                const res = await fetch('/api/reactivation/start', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        segment: 'all',
                        prompt,
                        target_phones,
                        raw_mode: isRaw,
                        include_footer: inclFooter,
                        include_name: inclName
                    })
                });
                if (res.ok) {
                    const data = await res.json();
                    addLog(`Сгенерированы черновики для ${data.clients_processed} клиентов на основе вашего текста!`, 'success');
                    fetchReactivationStats();
                    fetchReactivationClients();
                    if (selectedClientPhone) {
                        loadChat(selectedClientPhone);
                    }
                }
            } catch (e) { addLog(`Ошибка: ${e.message}`, 'error'); }
        }

        async function exportMessages() {
            try {
                const res = await fetch('/api/reactivation/export', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({format: 'whatsapp'})
                });
                if (res.ok) {
                    const data = await res.json();
                    const blob = new Blob([JSON.stringify(data.messages, null, 2)], {type: 'application/json'});
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = `reactivation_export_${new Date().toISOString().slice(0,10)}.json`;
                    a.click();
                }
            } catch (e) { console.error(e); }
        }

        function addLog(text, type = 'system') {
            const body = document.getElementById('terminal-body');
            const row = document.createElement('div');
            row.className = `terminal-row ${type}`;
            row.textContent = `[${new Date().toLocaleTimeString()}] ${text}`;
            body.appendChild(row);
            body.scrollTop = body.scrollHeight;
        }

        // ====================================================================
        // WHATSAPP WEB CONNECTION STATUS & RECONNECT LOGIC
