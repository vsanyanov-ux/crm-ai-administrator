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

        async function fetchReactivationClients() {
            try {
                const res = await fetch('/api/reactivation/clients');
                if (!res.ok) return;
                allReactivationClients = await res.json();
                applyReactivationFilters();
            } catch (e) { console.error(e); }
        }

        function filterReactivationByStatus(status) {
            activeReactivationFilter = status;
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
            tbody.innerHTML = '';

            if (list.length === 0) {
                tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 1.5rem;">Клиенты не найдены</td></tr>';
                updateReactSelectionUI();
                return;
            }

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

        async function selectReactivationClient(phone, name) {
            selectedClientPhone = phone;
            selectedClientName = name;

            applyReactivationFilters();

            document.getElementById('chat-placeholder').style.display = 'none';
            const activeCont = document.getElementById('chat-active-container');
            activeCont.style.display = 'flex';

            document.getElementById('chat-client-name').textContent = name;
            document.getElementById('chat-client-phone').textContent = `+${phone}`;
            document.getElementById('manual-message-input').value = '';

            await loadChat(phone);

            if (chatPollIntervalId) clearInterval(chatPollIntervalId);
            chatPollIntervalId = setInterval(() => {
                if (selectedClientPhone === phone) loadChat(phone, true);
            }, 3000);
        }

        async function loadChat(phone, silent = false) {
            try {
                const res = await fetch(`/api/reactivation/chat/${phone}`);
                if (!res.ok) return;
                const data = await res.json();

                isAiPaused = data.ai_paused;
                selectedClientDraft = data.reactivation_message || '';

                const targetClient = allReactivationClients.find(c => c.phone === phone);
                if (targetClient && targetClient.status !== data.status) {
                    targetClient.status = data.status;
                    applyReactivationFilters();
                    fetchReactivationStats();
                }

                const badge = document.getElementById('chat-ai-status-badge');
                const btn = document.getElementById('btn-toggle-ai');

                if (data.is_sleeping || data.status === 'sleeping') {
                    badge.textContent = 'Спящий';
                    badge.className = 'ai-status-indicator ai-status-sleeping';
                    btn.style.display = 'none';
                } else if (isAiPaused) {
                    badge.textContent = 'Пауза ИИ (Ручной)';
                    badge.className = 'ai-status-indicator ai-status-off';
                    btn.style.display = 'inline-flex';
                    btn.innerHTML = '<i class="fas fa-play"></i> Включить ИИ';
                } else {
                    badge.textContent = 'ИИ Активен';
                    badge.className = 'ai-status-indicator ai-status-on';
                    btn.style.display = 'inline-flex';
                    btn.innerHTML = '<i class="fas fa-pause"></i> Пауза ИИ';
                }

                document.getElementById('draft-tip').style.display = selectedClientDraft ? 'flex' : 'none';

                const container = document.getElementById('chat-history');
                const isAtBottom = container.scrollHeight - container.clientHeight <= container.scrollTop + 50;

                const messagesJson = JSON.stringify(data.messages || []);
                const hasChanged = (container.dataset.renderedPhone !== String(phone)) || (container.dataset.renderedMessages !== messagesJson);

                // If silent polling and data has not changed, don't wipe/re-render DOM
                if (silent && !hasChanged) {
                    return;
                }

                // Preserve any open correction editors & active user inputs
                const openCorrections = {};
                let activeCorrectionId = null;
                container.querySelectorAll('.chat-correction-box').forEach(box => {
                    if (box.style.display !== 'none' && box.style.display !== '') {
                        const ta = box.querySelector('textarea');
                        if (ta) {
                            openCorrections[box.id] = ta.value;
                            if (document.activeElement === ta) {
                                activeCorrectionId = ta.id;
                            }
                        }
                    }
                });

                container.innerHTML = '';
                if (!data.messages || data.messages.length === 0) {
                    container.innerHTML = '<div style="text-align: center; color: var(--text-muted); padding: 2rem;">Переписка отсутствует</div>';
                    container.dataset.renderedPhone = String(phone);
                    container.dataset.renderedMessages = messagesJson;
                    return;
                }

                let lastUserQuery = '';
                const currentSessionId = data.session_id || (`whatsapp_${phone}@c.us`);
                const currentBiz = data.business_type || 'gladkaya';

                data.messages.forEach((m, idx) => {
                    const bubble = document.createElement('div');
                    const role = m.role === 'user' ? 'client' : 'assistant';
                    bubble.className = `chat-bubble ${role}`;
                    
                    if (m.role === 'user') {
                        lastUserQuery = m.text || '';
                        bubble.innerHTML = `
                            <span class="chat-bubble-sender">Клиент</span>
                            <div class="chat-bubble-content">${formatChatMessage(m.text)}</div>
                        `;
                    } else {
                        const messageText = m.text || '';
                        const msgUserQ = lastUserQuery || 'Запрос клиента';
                        
                        // Мульти-тёрн сбор контекста: собираем предшествующие реплики (вопрос ассистента или клиента)
                        let contextLines = [];
                        const startK = Math.max(0, idx - 4);
                        for (let k = startK; k < idx; k++) {
                            const prevM = data.messages[k];
                            const pSender = prevM.role === 'user' ? 'Клиент' : 'Кира';
                            const pTxt = (prevM.text || '').trim();
                            if (pTxt) contextLines.push(`${pSender}: ${pTxt}`);
                        }
                        let dialogCtx = '';
                        if (contextLines.length > 1) {
                            dialogCtx = contextLines.slice(0, -1).join(' | ');
                        }

                        bubble.innerHTML = `
                            <span class="chat-bubble-sender">Ассистент</span>
                            <div class="chat-bubble-content">${formatChatMessage(messageText)}</div>
                            <div class="chat-bubble-actions" id="fb-actions-${idx}">
                                <span style="font-size:0.65rem; color:rgba(255,255,255,0.4); margin-right:auto;">Quality Flywheel:</span>
                                <button class="chat-fb-btn" title="Отличный ответ (добавить в Few-Shot)" onclick="submitMessageFeedback(this, '${escapeJs(currentSessionId)}', '${escapeJs(msgUserQ)}', '${escapeJs(messageText)}', 'positive', '${escapeJs(currentBiz)}', '${escapeJs(dialogCtx)}')">
                                    <i class="fas fa-thumbs-up"></i>
                                </button>
                                <button class="chat-fb-btn" title="Неудачный ответ" onclick="submitMessageFeedback(this, '${escapeJs(currentSessionId)}', '${escapeJs(msgUserQ)}', '${escapeJs(messageText)}', 'negative', '${escapeJs(currentBiz)}', '${escapeJs(dialogCtx)}')">
                                    <i class="fas fa-thumbs-down"></i>
                                </button>
                                <button class="chat-fb-btn" title="Исправить ответ и обучить бота" onclick="toggleCorrectionEditor(${idx})">
                                    <i class="fas fa-pen"></i> Эталон
                                </button>
                            </div>
                            <div class="chat-correction-box" id="correction-box-${idx}" style="display: none;">
                                <div style="font-size:0.7rem; color: #c4b5fd;">Эталонный ответ оператора для Few-Shot:</div>
                                <textarea id="correction-text-${idx}" rows="2">${escapeHtml(messageText)}</textarea>
                                <div class="chat-correction-actions">
                                    <button class="btn btn-secondary btn-sm" style="padding: 0.2rem 0.5rem; font-size: 0.72rem;" onclick="toggleCorrectionEditor(${idx})">Отмена</button>
                                    <button class="btn btn-primary btn-sm" style="padding: 0.2rem 0.5rem; font-size: 0.72rem; background: #8b5cf6;" onclick="submitCorrectionFeedback(${idx}, '${escapeJs(currentSessionId)}', '${escapeJs(msgUserQ)}', '${escapeJs(currentBiz)}', '${escapeJs(dialogCtx)}')">
                                        <i class="fas fa-check"></i> Сохранить в Few-Shot
                                    </button>
                                </div>
                            </div>
                        `;
                    }
                    container.appendChild(bubble);
                });

                // Restore open correction editors and their draft contents
                Object.keys(openCorrections).forEach(boxId => {
                    const box = document.getElementById(boxId);
                    if (box) {
                        box.style.display = 'flex';
                        const ta = box.querySelector('textarea');
                        if (ta && openCorrections[boxId] !== undefined) {
                            ta.value = openCorrections[boxId];
                        }
                    }
                });
                if (activeCorrectionId) {
                    const activeTa = document.getElementById(activeCorrectionId);
                    if (activeTa) {
                        activeTa.focus();
                    }
                }

                container.dataset.renderedPhone = String(phone);
                container.dataset.renderedMessages = messagesJson;

                if (!silent || isAtBottom) container.scrollTop = container.scrollHeight;
            } catch (e) { console.error(e); }
        }

        async function submitMessageFeedback(btn, sessionId, userQuery, botResponse, type, businessType, dialogContext = '') {
            try {
                const parent = btn.closest('.chat-bubble-actions');
                const prevActive = parent.querySelectorAll('.active-positive, .active-negative');
                prevActive.forEach(el => el.classList.remove('active-positive', 'active-negative'));

                btn.classList.add(type === 'positive' ? 'active-positive' : 'active-negative');

                const payload = {
                    session_id: sessionId,
                    user_query: userQuery || 'Диалог с клиентом',
                    dialog_context: dialogContext || null,
                    bot_response: botResponse,
                    feedback_type: type,
                    score: type === 'positive' ? 1.0 : 0.0,
                    business_type: businessType || 'gladkaya',
                    channel: 'whatsapp',
                    promote_to_few_shot: (type === 'positive')
                };

                const res = await fetch('/api/feedback', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(payload)
                });

                if (res.ok) {
                    let badge = parent.querySelector('.chat-fb-status');
                    if (!badge) {
                        badge = document.createElement('span');
                        badge.className = 'chat-fb-status';
                        parent.appendChild(badge);
                    }
                    if (type === 'positive') {
                        badge.innerHTML = '<i class="fas fa-check-circle"></i> Few-Shot 👍';
                        badge.style.color = '#34d399';
                    } else {
                        badge.innerHTML = '<i class="fas fa-times-circle"></i> Фидбек 👎';
                        badge.style.color = '#f87171';
                    }
                    if (typeof showToast === 'function') {
                        showToast(type === 'positive' ? '✨ Ответ оценен и добавлен в Quality Flywheel Few-Shot!' : 'Оценка зафиксирована для маховика качества');
                    }
                    if (typeof loadQualityFlywheelData === 'function') {
                        loadQualityFlywheelData();
                    }
                }
            } catch (e) {
                console.error('Feedback error:', e);
            }
        }

        function toggleCorrectionEditor(idx) {
            const box = document.getElementById(`correction-box-${idx}`);
            if (box) {
                const isHidden = (box.style.display === 'none' || !box.style.display);
                box.style.display = isHidden ? 'flex' : 'none';
                if (isHidden) {
                    const ta = document.getElementById(`correction-text-${idx}`);
                    if (ta) {
                        setTimeout(() => {
                            ta.focus();
                            ta.setSelectionRange(ta.value.length, ta.value.length);
                        }, 50);
                    }
                }
            }
        }

        async function submitCorrectionFeedback(idx, sessionId, userQuery, businessType, dialogContext = '') {
            const textarea = document.getElementById(`correction-text-${idx}`);
            const correctedText = (textarea?.value || '').trim();
            if (!correctedText) return;

            const actionsBox = document.getElementById(`fb-actions-${idx}`);
            try {
                const payload = {
                    session_id: sessionId,
                    user_query: userQuery || 'Диалог с клиентом',
                    dialog_context: dialogContext || null,
                    bot_response: correctedText,
                    correction_text: correctedText,
                    feedback_type: 'correction',
                    score: 1.0,
                    business_type: businessType || 'gladkaya',
                    channel: 'whatsapp',
                    promote_to_few_shot: true
                };

                const res = await fetch('/api/feedback', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(payload)
                });

                if (res.ok) {
                    toggleCorrectionEditor(idx);
                    if (actionsBox) {
                        let badge = actionsBox.querySelector('.chat-fb-status');
                        if (!badge) {
                            badge = document.createElement('span');
                            badge.className = 'chat-fb-status';
                            actionsBox.appendChild(badge);
                        }
                        badge.innerHTML = '<i class="fas fa-star"></i> Эталон Few-Shot ✨';
                        badge.style.color = '#a78bfa';
                    }
                    if (typeof showToast === 'function') {
                        showToast('🌟 Эталонный ответ сохранен в Few-Shot базу Quality Flywheel!');
                    }
                    if (typeof loadQualityFlywheelData === 'function') {
                        loadQualityFlywheelData();
                    }
                }
            } catch (e) {
                console.error('Correction submit error:', e);
            }
        }

        async function toggleAI() {
            if (!selectedClientPhone) return;
            const newState = !isAiPaused;
            try {
                const res = await fetch(`/api/reactivation/chat/${selectedClientPhone}/toggle_ai?ai_paused=${newState}`, {method: 'POST'});
                if (res.ok) {
                    fetchReactivationStats();
                    fetchReactivationClients();
                    loadChat(selectedClientPhone);
                }
            } catch (e) { console.error(e); }
        }

        function autoResizeTextarea(el) {
            if (!el) return;
            el.style.height = 'auto';
            const newHeight = Math.min(Math.max(el.scrollHeight, 130), 400);
            el.style.height = newHeight + 'px';
        }

        function useDraftMessage() {
            if (selectedClientDraft) {
                const input = document.getElementById('manual-message-input');
                input.value = selectedClientDraft;
                document.getElementById('draft-tip').style.display = 'none';
                autoResizeTextarea(input);
            }
        }

        async function sendManualMessage() {
            if (!selectedClientPhone) return;
            const input = document.getElementById('manual-message-input');
            const text = input.value.trim();
            if (!text) return;

            try {
                const res = await fetch(`/api/reactivation/chat/${selectedClientPhone}/send`, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({text: text})
                });
                if (res.ok) {
                    input.value = '';
                    autoResizeTextarea(input);
                    fetchReactivationStats();
                    fetchReactivationClients();
                    loadChat(selectedClientPhone);
                }
            } catch (e) { console.error(e); }
        }

        function recordClientBooking() {
            if (!selectedClientPhone) return;
            switchMainTab('bookings');
            openBookingModal({
                name: selectedClientName,
                phone: selectedClientPhone
            });
        }

        async function resetClientStatus() {
            if (!selectedClientPhone || !confirm(`Сбросить статус и переписку для ${selectedClientName}?`)) return;
            try {
                const res = await fetch(`/api/reactivation/chat/${encodeURIComponent(selectedClientPhone)}/reset`, {method: 'POST'});
                if (res.ok) {
                    fetchReactivationStats();
                    fetchReactivationClients();
                    loadChat(selectedClientPhone);
                }
            } catch (e) { console.error(e); }
        }

        function setQuickPrompt(type) {
            const prompts = {
                'promo': 'Специальное предложение от ИП Гладкая: скидка 15% на комплексный уход за кожей лица при записи в этом месяце.',
                'cream': 'Напомнить о креме: проверить, каким кремом клиент пользовался в последний раз, спросить, не закончился ли он, и предложить другой крем.',
                'procedure': 'Напомнить о процедуре: посмотреть, какой последней процедурой пользовался человек, и напомнить ему сделать еще раз эту процедуру.',
                'july': 'Специальное предложение от ИП Гладкая: скидка 15% на комплексный уход за кожей лица при записи в этом месяце.',
                'deposit': 'Напомнить о креме: проверить, каким кремом клиент пользовался в последний раз, спросить, не закончился ли он, и предложить другой крем.',
                'discount': 'Напомнить о процедуре: посмотреть, какой последней процедурой пользовался человек, и напомнить ему сделать еще раз эту процедуру.'
            };
            document.getElementById('campaign-prompt').value = prompts[type] || '';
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

                titleEl.innerHTML = `<i class="fab fa-whatsapp" style="color: #25D366;"></i> Подтверждение рассылки`;
                bodyEl.innerHTML = `
                    <div style="background: rgba(37, 211, 102, 0.1); border: 1px solid rgba(37, 211, 102, 0.3); border-radius: 10px; padding: 1rem; margin-bottom: 1rem; text-align: left;">
                        <div style="font-weight: 700; color: #4ade80; margin-bottom: 0.5rem; display: flex; align-items: center; gap: 0.4rem;">
                            <i class="fas fa-check-circle"></i> Выбрано получателей: ${count}
                        </div>
                        <div style="font-size: 0.85rem; color: var(--text-main); line-height: 1.5; max-height: 90px; overflow-y: auto;">
                            ${previewNames}
                        </div>
                    </div>
                    <p style="color: var(--text-muted); font-size: 0.92rem; margin-bottom: 0.5rem;">
                        Рассылка будет выполнена <strong>только по этим ${count} выбранным контактам</strong>.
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
                        target_phones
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
            const target_phones = selectedBroadcastPhones.size > 0 ? Array.from(selectedBroadcastPhones) : null;
            document.getElementById('terminal-section').style.display = 'block';
            
            if (target_phones) {
                addLog(`Генерация черновиков для выбранных ${target_phones.length} контактов...`, 'system');
            } else {
                addLog('Генерация черновиков сообщений для всей базы...', 'system');
            }

            try {
                const res = await fetch('/api/reactivation/start', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({segment: 'all', prompt, target_phones})
                });
                if (res.ok) {
                    const data = await res.json();
                    addLog(`Сгенерированы черновики для ${data.clients_processed} клиентов!`, 'success');
                    fetchReactivationStats();
                    fetchReactivationClients();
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
        // WHATSAPP WEB CONNECTION STATUS
        // ====================================================================
        async function checkWhatsAppStatus() {
            try {
                const res = await fetch('/api/whatsapp/status');
                if (!res.ok) return;
                const data = await res.json();

                const pill = document.getElementById('wa-status-pill');
                const text = document.getElementById('wa-status-text');

                if (data.authenticated || data.status === 'READY') {
                    pill.className = 'wa-status-pill wa-status-ready';
                    text.textContent = 'WA: Подключен';
                    closeQrModal();
                } else if (data.status === 'QR_READY' && data.qr) {
                    pill.className = 'wa-status-pill wa-status-qr';
                    text.textContent = 'WA: Сканируйте QR';
                    document.getElementById('qr-container').innerHTML = `<img src="${data.qr}" alt="QR Code" style="width: 240px; height: 240px; border-radius: 12px; border: 3px solid white;" />`;
                } else {
                    pill.className = 'wa-status-pill wa-status-disconnected';
                    text.textContent = 'WA: Отключен';
                    document.getElementById('qr-container').innerHTML = `<p style="color: var(--accent-red);">${data.message || 'Мост WhatsApp не активен'}</p>`;
                }
            } catch (e) { console.error(e); }
        }

        function showQrModal() {
            document.getElementById('qrModal').classList.add('active');
            checkWhatsAppStatus();
        }

        function closeQrModal() {
            document.getElementById('qrModal').classList.remove('active');
        }

