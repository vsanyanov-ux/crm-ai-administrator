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

                if (badge) {
                    if (data.status === 'reactivated') {
                        badge.innerHTML = 'Записан <i class="fas fa-caret-down" style="font-size: 0.7rem; margin-left: 3px;"></i>';
                        badge.className = 'ai-status-indicator ai-status-reactivated';
                        if (btn) {
                            btn.style.display = 'inline-flex';
                            btn.innerHTML = isAiPaused ? '<i class="fas fa-play"></i> Включить ИИ' : '<i class="fas fa-pause"></i> Пауза ИИ';
                        }
                    } else if (data.is_sleeping || data.status === 'sleeping') {
                        badge.innerHTML = 'Спящий <i class="fas fa-caret-down" style="font-size: 0.7rem; margin-left: 3px;"></i>';
                        badge.className = 'ai-status-indicator ai-status-sleeping';
                        if (btn) btn.style.display = 'none';
                    } else if (isAiPaused || data.status === 'paused') {
                        badge.innerHTML = 'Пауза ИИ <i class="fas fa-caret-down" style="font-size: 0.7rem; margin-left: 3px;"></i>';
                        badge.className = 'ai-status-indicator ai-status-off';
                        if (btn) {
                            btn.style.display = 'inline-flex';
                            btn.innerHTML = '<i class="fas fa-play"></i> Включить ИИ';
                        }
                    } else {
                        badge.innerHTML = 'ИИ Активен <i class="fas fa-caret-down" style="font-size: 0.7rem; margin-left: 3px;"></i>';
                        badge.className = 'ai-status-indicator ai-status-on';
                        if (btn) {
                            btn.style.display = 'inline-flex';
                            btn.innerHTML = '<i class="fas fa-pause"></i> Пауза ИИ';
                        }
                    }
                }


                updateDraftTipVisibility();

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

        function buildPersonalizedMessageForClient(clientObj, promptTemplate) {
            const promptVal = (promptTemplate !== undefined ? promptTemplate : (document.getElementById('campaign-prompt')?.value || '')).trim();
            const client = clientObj || (allReactivationClients || []).find(c => c.phone === selectedClientPhone) || { name: selectedClientName || 'Клиент', phone: selectedClientPhone };
            
            if (!promptVal) {
                return selectedClientDraft || client.generated_message || '';
            }

            const rawMode = document.getElementById('broadcast-opt-raw')?.checked || false;
            const inclFooter = document.getElementById('broadcast-opt-footer')?.checked !== false;
            const firstName = (client.name || '').trim().split(' ')[0] || 'Клиент';
            const balance = client.balance || '0 ₽';
            const lastProcedure = client.last_procedure || client.previous_service || 'процедура';
            const cream = client.last_cream || 'крем для лица';

            let msg = promptVal
                .replace(/\{имя\}|\{name\}|\{Имя\}/g, firstName)
                .replace(/\{баланс\}|\{deposit\}|\{депозит\}/gi, balance)
                .replace(/\{процедура\}|\{service\}/gi, lastProcedure)
                .replace(/\{крем\}|\{cream\}/gi, cream);

            if (!rawMode) {
                const lower = msg.toLowerCase();
                const hasGreeting = lower.includes('здравствуй') || lower.includes('привет') || lower.includes('добр');
                if (!hasGreeting) {
                    msg = `Здравствуйте, ${firstName}! 🌸\n\n` + msg;
                }
                if (inclFooter && !lower.includes('стоп')) {
                    msg += '\n\n📩 Записаться можно прямо в ответном сообщении! ☝🏼\n___\nЕсли вы отказываетесь получать сообщения, напишите СТОП';
                }
            }
            return msg;
        }

        function updateDraftTipVisibility() {
            const draftTip = document.getElementById('draft-tip');
            const tipText = document.getElementById('draft-tip-text');
            if (!draftTip) return;

            const promptVal = (document.getElementById('campaign-prompt')?.value || '').trim();
            const firstName = (selectedClientName || '').trim().split(' ')[0] || 'Клиента';

            if (promptVal) {
                draftTip.style.display = 'flex';
                if (tipText) {
                    tipText.innerHTML = `💡 Вставить ваш текст рассылки из Пульта (для <b>${escapeHtml(firstName)}</b>)`;
                }
            } else if (selectedClientDraft) {
                draftTip.style.display = 'flex';
                if (tipText) {
                    tipText.textContent = '💡 Есть сохраненный черновик для рассылки';
                }
            } else {
                draftTip.style.display = 'none';
            }
        }

        function useDraftMessage() {
            const promptVal = (document.getElementById('campaign-prompt')?.value || '').trim();
            const client = (allReactivationClients || []).find(c => c.phone === selectedClientPhone) || { name: selectedClientName, phone: selectedClientPhone };
            
            let messageToInsert = '';
            if (promptVal) {
                messageToInsert = buildPersonalizedMessageForClient(client, promptVal);
            } else if (selectedClientDraft) {
                messageToInsert = selectedClientDraft;
            }

            if (messageToInsert) {
                const input = document.getElementById('manual-message-input');
                input.value = messageToInsert;
                document.getElementById('draft-tip').style.display = 'none';
                autoResizeTextarea(input);

                // Опционально обновляем черновик в БД для этого контакта, чтобы при перезагрузке он был актуальным
                if (selectedClientPhone) {
                    selectedClientDraft = messageToInsert;
                    fetch('/api/reactivation/start', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            segment: 'custom',
                            prompt: promptVal || messageToInsert,
                            target_phones: [selectedClientPhone],
                            raw_mode: document.getElementById('broadcast-opt-raw')?.checked || false,
                            include_footer: document.getElementById('broadcast-opt-footer')?.checked !== false
                        })
                    }).catch(e => console.error('Silent draft sync error:', e));
                }
            }
        }

        async function clearClientDraft() {
            if (!selectedClientPhone) return;
            try {
                const res = await fetch(`/api/reactivation/chat/${selectedClientPhone}/clear_draft`, { method: 'POST' });
                if (res.ok) {
                    selectedClientDraft = '';
                    const promptVal = (document.getElementById('campaign-prompt')?.value || '').trim();
                    if (!promptVal) {
                        document.getElementById('draft-tip').style.display = 'none';
                    } else {
                        updateDraftTipVisibility();
                    }
                    if (typeof showToast === 'function') {
                        showToast('Черновик удален');
                    }
                }
            } catch (e) {
                console.error('Error clearing draft:', e);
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

        function toggleStatusMenu(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            const menu = document.getElementById('chat-status-menu');
            if (menu) {
                menu.style.display = (menu.style.display === 'none' || !menu.style.display) ? 'block' : 'none';
            }
        }

        // Закрытие меню смены статуса при клике вне его области
        document.addEventListener('click', (e) => {
            const wrapper = document.querySelector('.status-dropdown-wrapper');
            const menu = document.getElementById('chat-status-menu');
            if (menu && menu.style.display === 'block' && wrapper && !wrapper.contains(e.target)) {
                menu.style.display = 'none';
            }
        });

        async function resetClientStatusOnly() {
            if (!selectedClientPhone) return;
            const menu = document.getElementById('chat-status-menu');
            if (menu) menu.style.display = 'none';

            if (!confirm(`Сбросить статус для клиента ${selectedClientName}?\n(Отметка 'Записан' и пауза ИИ будут сняты, история сообщений сохранится)`)) return;

            try {
                const res = await fetch(`/api/reactivation/chat/${encodeURIComponent(selectedClientPhone)}/reset_status`, {
                    method: 'POST'
                });
                if (res.ok) {
                    if (typeof showToast === 'function') {
                        showToast(`✅ Статус для ${selectedClientName} успешно сброшен`);
                    }
                    await fetchReactivationStats();
                    await fetchReactivationClients();
                    await loadChat(selectedClientPhone);
                } else {
                    const err = await res.json().catch(() => ({}));
                    if (typeof showToast === 'function') {
                        showToast(`Ошибка: ${err.detail || 'Не удалось сбросить статус'}`, 'error');
                    }
                }
            } catch (e) {
                console.error(e);
                if (typeof showToast === 'function') {
                    showToast('Сетевая ошибка при сбросе статуса', 'error');
                }
            }
        }

        async function resetClientFullHistory() {
            if (!selectedClientPhone) return;
            const menu = document.getElementById('chat-status-menu');
            if (menu) menu.style.display = 'none';

            if (!confirm(`⚠️ ВНИМАНИЕ: полностью очистить переписку и сбросить статус для ${selectedClientName}?`)) return;

            try {
                const res = await fetch(`/api/reactivation/chat/${encodeURIComponent(selectedClientPhone)}/reset`, {
                    method: 'POST'
                });
                if (res.ok) {
                    if (typeof showToast === 'function') {
                        showToast(`🗑️ История переписки и статус для ${selectedClientName} полностью очищены`);
                    }
                    await fetchReactivationStats();
                    await fetchReactivationClients();
                    await loadChat(selectedClientPhone);
                } else {
                    const err = await res.json().catch(() => ({}));
                    if (typeof showToast === 'function') {
                        showToast(`Ошибка: ${err.detail || 'Не удалось очистить историю'}`, 'error');
                    }
                }
            } catch (e) {
                console.error(e);
                if (typeof showToast === 'function') {
                    showToast('Сетевая ошибка при очистке истории', 'error');
                }
            }
        }

        // Совместимость со старыми вызовами
        async function resetClientStatus() {
            return resetClientStatusOnly();
        }

        async function setManualStatus(targetStatus) {
            if (!selectedClientPhone) return;
            const menu = document.getElementById('chat-status-menu');
            if (menu) menu.style.display = 'none';

            try {
                const res = await fetch(`/api/reactivation/chat/${encodeURIComponent(selectedClientPhone)}/set_status`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ status: targetStatus })
                });
                if (res.ok) {
                    const statusTitles = {
                        'active': 'ИИ Активен',
                        'paused': 'Пауза ИИ (Ручной)',
                        'reactivated': 'Записан',
                        'sleeping': 'Спящий'
                    };
                    if (typeof showToast === 'function') {
                        showToast(`Статус клиента изменен на: ${statusTitles[targetStatus] || targetStatus}`);
                    }
                    await fetchReactivationStats();
                    await fetchReactivationClients();
                    await loadChat(selectedClientPhone);
                } else {
                    const err = await res.json().catch(() => ({}));
                    if (typeof showToast === 'function') {
                        showToast(`Ошибка: ${err.detail || 'Не удалось изменить статус'}`, 'error');
                    }
                }
            } catch (e) {
                console.error(e);
                if (typeof showToast === 'function') {
                    showToast('Сетевая ошибка при смене статуса', 'error');
                }
            }
        }


        function setQuickPrompt(type) {
            const currentBiz = (window.currentUser && window.currentUser.business_type) || 'gladkaya';
            const isForma = currentBiz === 'forma' || currentBiz === 'potapova';
            
            const templates = {
                'promo': isForma 
                    ? `Здравствуйте, {имя}! 🌸\n\nАвгустовский БУМ СКИДОК И ПОДАРКОВ в «Форма»! ❤️🔥\n🍀 Холодное восстановление волос (1 норма) — 3 400 ₽ + в ПОДАРОК ровный срез и кондиционер 250 мл! 💇‍♀️🎁\n🍀 10 посещений трона Кегеля — 13 000 ₽! 🪑⚡️\n🍀 Маникюр «все включено» + брови «все включено» — 1 999 ₽ (ул. Молодёжная, 7)! 💅👁️\n\nКоличество мест ограничено. Подберем для вас удобное время?`
                    : `Здравствуйте, {имя}! 🌸\n\nСпециальное предложение от ИП Гладкая! 🔥\n🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\nЗаписаться или задать вопрос можно прямо в ответном сообщении! ☝🏼`,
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
                const promptVal = document.getElementById('campaign-prompt').value.trim();
                const isRaw = document.getElementById('broadcast-opt-raw')?.checked || false;
                const inclFooter = document.getElementById('broadcast-opt-footer')?.checked !== false;
                const firstName = selectedClients[0]?.name ? selectedClients[0].name.split(' ')[0] : 'Клиент';
                
                let previewMsg = promptVal;
                if (!previewMsg) {
                    previewMsg = selectedClients[0]?.generated_message || selectedClientDraft || '(Стандартная акция салона)';
                } else {
                    previewMsg = previewMsg.replace(/\{имя\}|\{name\}|\{Имя\}/g, firstName);
                    if (!isRaw && !previewMsg.toLowerCase().includes('здравствуй') && !previewMsg.toLowerCase().includes('привет') && !previewMsg.toLowerCase().includes('добр')) {
                        previewMsg = `Здравствуйте, ${firstName}! 🌸\n\n` + previewMsg;
                    }
                    if (!isRaw && inclFooter && !previewMsg.toLowerCase().includes('стоп')) {
                        previewMsg += '\n\n📩 Записаться можно прямо в ответном сообщении! ☝🏼\n___\nЕсли вы отказываетесь получать сообщения, напишите СТОП';
                    }
                }

                titleEl.innerHTML = `<i class="fab fa-whatsapp" style="color: #25D366;"></i> Подтверждение рассылки`;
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
                        include_footer: inclFooter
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
                        include_footer: inclFooter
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
        // ====================================================================
        let isWaitingForQrScan = false;
        let isResettingWhatsApp = false;
        let qrModalPollInterval = null;

        async function checkWhatsAppStatus(isManualOpen = false) {
            try {
                const res = await fetch('/api/whatsapp/status');
                if (!res.ok) return;
                const data = await res.json();

                const pill = document.getElementById('wa-status-pill');
                const text = document.getElementById('wa-status-text');

                // 1. Update Top Bar Status Pill
                if (data.authenticated || data.status === 'READY') {
                    if (pill) pill.className = 'wa-status-pill wa-status-ready';
                    if (text) text.textContent = data.phone ? `WA: +${data.phone}` : 'WA: Подключен';
                } else if (data.status === 'QR_READY' && data.qr) {
                    if (pill) pill.className = 'wa-status-pill wa-status-qr';
                    if (text) text.textContent = 'WA: Сканируйте QR';
                } else if (data.status === 'INITIALIZING' || data.status === 'RESTARTING') {
                    if (pill) pill.className = 'wa-status-pill wa-status-disconnected';
                    if (text) text.textContent = 'WA: Запуск...';
                } else {
                    if (pill) pill.className = 'wa-status-pill wa-status-disconnected';
                    if (text) text.textContent = 'WA: Отключен';
                }

                // 2. Update Modal Content if Modal is Active or Manually Opened
                const modal = document.getElementById('qrModal');
                const isModalActive = modal && modal.classList.contains('active');

                if (isModalActive || isManualOpen) {
                    renderWhatsAppModal(data);
                }
            } catch (e) {
                console.error('[WhatsApp Status Check Error]', e);
            }
        }

        function renderWhatsAppModal(data) {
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
                    if (subtitle) subtitle.textContent = 'Устройство успешно привязано и готово к работе';
                    container.innerHTML = `
                        <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 24px 12px;">
                            <div style="width: 72px; height: 72px; border-radius: 50%; background: rgba(34, 197, 94, 0.15); border: 2px solid rgba(34, 197, 94, 0.4); display: flex; align-items: center; justify-content: center; margin-bottom: 16px;">
                                <i class="fas fa-check" style="color: #22c55e; font-size: 32px;"></i>
                            </div>
                            <h3 style="color: #f0f6fc; font-size: 1.2rem; font-weight: 700; margin-bottom: 6px;">Связь установлена</h3>
                            <p style="color: #94a3b8; font-size: 0.9rem; margin-bottom: 8px;">${data.phone ? '+' + data.phone : 'Сессия активна'}</p>
                            <span style="font-size: 0.8rem; color: #22c55e; background: rgba(34, 197, 94, 0.12); padding: 4px 14px; border-radius: 20px;">
                                ИИ-ассистент принимает и отправляет сообщения
                            </span>
                        </div>
                    `;
                    if (actions) actions.style.display = 'none';
                    setTimeout(() => {
                        closeQrModal();
                    }, 2400);
                    return;
                }

                // Normal connected view (DO NOT CLOSE MODAL - allow user to reconnect!)
                if (title) title.innerHTML = '<i class="fab fa-whatsapp" style="color: #25D366; margin-right: 6px;"></i> Управление WhatsApp';
                if (subtitle) subtitle.textContent = 'Шлюз WhatsApp Web привязан и работает штатно';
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
                            <i class="fas fa-circle" style="font-size: 7px;"></i> Подключен
                        </div>
                        <div style="font-size: 1.25rem; font-weight: 700; color: #f0f6fc; margin-bottom: 6px; letter-spacing: 0.5px;">${phoneDisplay}</div>
                        <p style="color: #94a3b8; font-size: 0.85rem; line-height: 1.4; max-width: 320px; margin-bottom: 20px;">
                            Бот и CRM синхронизированы. Если нужно привязать другой номер или обновить связь — нажмите «Переподключить».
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
                if (subtitle) subtitle.innerHTML = 'Откройте WhatsApp на телефоне: <b>Связанные устройства</b> ➔ <b>Привязать устройство</b>';
                container.innerHTML = `
                    <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 8px 0; width: 100%;">
                        <div style="padding: 12px; background: #ffffff; border-radius: 16px; box-shadow: 0 4px 24px rgba(0,0,0,0.5); margin-bottom: 14px;">
                            <img src="${data.qr}" alt="WhatsApp QR Code" style="width: 220px; height: 220px; display: block;" />
                        </div>
                        <div style="display: flex; align-items: center; gap: 8px; color: #94a3b8; font-size: 0.82rem; margin-bottom: 14px;">
                            <i class="fas fa-circle-notch fa-spin" style="color: #3b82f6;"></i> Ожидание сканирования камерой...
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
                if (subtitle) subtitle.textContent = 'Инициализация моста и генерация QR-кода...';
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
            if (subtitle) subtitle.textContent = 'Шлюз WhatsApp Web не отвечает или отключен';
            container.innerHTML = `
                <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 24px 12px; gap: 12px; width: 100%;">
                    <div style="width: 60px; height: 60px; border-radius: 50%; background: rgba(239, 68, 68, 0.12); border: 2px solid rgba(239, 68, 68, 0.3); display: flex; align-items: center; justify-content: center; margin-bottom: 4px;">
                        <i class="fas fa-plug" style="color: #ef4444; font-size: 26px;"></i>
                    </div>
                    <div style="font-size: 0.95rem; font-weight: 600; color: #f87171; text-align: center;">${data.message || 'Мост WhatsApp не активен'}</div>
                    <p style="font-size: 0.82rem; color: #94a3b8; text-align: center; max-width: 320px; line-height: 1.4; margin-bottom: 12px;">
                        Проверьте статус контейнера WhatsApp Bridge или попробуйте запустить перезапуск.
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
            if (!confirm('Вы уверены, что хотите переподключить WhatsApp? Текущая привязка устройства будет сброшена, и потребуется отсканировать новый QR-код.')) {
                return;
            }

            isResettingWhatsApp = true;
            isWaitingForQrScan = true;

            const container = document.getElementById('qr-container');
            const title = document.getElementById('qrModalTitle');
            const subtitle = document.getElementById('qrModalSubtitle');

            if (title) title.innerHTML = '<i class="fas fa-sync-alt fa-spin" style="color: #f59e0b; margin-right: 6px;"></i> Сброс сессии WhatsApp...';
            if (subtitle) subtitle.textContent = 'Удаление старой привязки и генерация нового QR-кода...';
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
                await fetch('/api/whatsapp/reset-session', { method: 'POST' });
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
            isResettingWhatsApp = true;
            const container = document.getElementById('qr-container');
            if (container) {
                container.innerHTML = `
                    <div style="display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 36px 12px; gap: 14px;">
                        <i class="fas fa-spinner fa-spin" style="font-size: 38px; color: #3b82f6;"></i>
                        <div style="font-size: 0.95rem; font-weight: 600; color: #f0f6fc;">Перезапуск шлюза WhatsApp...</div>
                    </div>
                `;
            }
            try {
                await fetch('/api/whatsapp/restart-bridge', { method: 'POST' });
            } catch (e) {
                console.error('Restart bridge failed:', e);
            }
            setTimeout(() => {
                isResettingWhatsApp = false;
                checkWhatsAppStatus(true);
            }, 3000);
        }

        function showQrModal() {
            const modal = document.getElementById('qrModal');
            if (modal) {
                modal.classList.add('active');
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

