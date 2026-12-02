// Elementos DOM
            const selectTags = document.getElementById('select-tags');
            const btnOpenNewTagModal = document.getElementById('btn-open-new-tag-modal');
            const newTagSubmodal = document.getElementById('new-tag-submodal');
            const inputModalTagName = document.getElementById('input-modal-tag-name');
            const btnCloseSubmodal = document.getElementById('btn-close-submodal');
            const btnCancelNewTag = document.getElementById('btn-cancel-new-tag');
            const btnSaveNewTag = document.getElementById('btn-save-new-tag');

            const tableTagsBody = document.getElementById('table-tags-body');
            const statusDiv = document.getElementById('scrape-status');
            const btnToggleLive = document.getElementById('btn-toggle-live');
            const btnScrollBottom = document.getElementById('btn-scroll-bottom');
            const liveIndicator = document.getElementById('live-indicator-text');
            const headerDot = document.getElementById('header-status-indicator');

            const tagBuffers = new Map();

            function getActiveTag() {
                return selectTags.value || 'padaria';
            }

            // Renderiza tabela estritamente minimalista (apenas Nome, Total numerico limpo e Botoes)
            function renderTagsTable() {
                if (tagBuffers.size === 0) {
                    tableTagsBody.innerHTML = `
                        <tr>
                            <td colspan="3" style="padding: 18px 10px; text-align: center; color: #8b949e; font-size: 11px;">
                                Nenhuma tag extraída ainda.
                            </td>
                        </tr>
                    `;
                    return;
                }

                const rows = [];
                tagBuffers.forEach((itemsMap, tag) => {
                    const items = Array.from(itemsMap.values());
                    const phoneCount = items.filter(it => it.phone && it.phone.length > 0).length;

                    rows.push(`
                        <tr>
                            <td style="padding: 10px 12px; font-weight: 600; color: #f0f6fc;">
                                ${tag}
                            </td>
                            <td style="padding: 10px 12px; text-align: center;">
                                <span class="k-pill k-pill-green">${phoneCount}</span>
                            </td>
                            <td style="padding: 10px 12px; text-align: right;">
                                <div style="display: inline-flex; gap: 6px;">
                                    <button onclick="window.commitTag('${tag}')" title="Salvar tag '${tag}' no banco definitivo" class="k-btn k-btn-green" style="width: 28px; height: 28px; font-size: 15px;">
                                        &#43;
                                    </button>
                                    <button onclick="window.discardTag('${tag}')" title="Descartar tag '${tag}'" class="k-btn k-btn-red" style="width: 28px; height: 28px; font-size: 14px;">
                                        &times;
                                    </button>
                                </div>
                            </td>
                        </tr>
                    `);
                });

                tableTagsBody.innerHTML = rows.join('');
            }

            async function refreshTagSelect() {
                const tags = await window.py_get_tags();
                const currentVal = selectTags.value;
                selectTags.innerHTML = '';
                tags.forEach(t => {
                    const opt = document.createElement('option');
                    opt.value = t;
                    opt.innerText = t;
                    selectTags.appendChild(opt);
                });
                if (currentVal && tags.includes(currentVal)) {
                    selectTags.value = currentVal;
                } else if (tags.length > 0) {
                    selectTags.value = tags[0];
                }
            }
            refreshTagSelect();

            selectTags.onchange = () => {
                if (tagBuffers.size > 0) renderTagsTable();
            };

            btnOpenNewTagModal.onclick = () => {
                inputModalTagName.value = '';
                newTagSubmodal.style.display = 'flex';
                inputModalTagName.focus();
            };

            const closeSubmodal = () => {
                newTagSubmodal.style.display = 'none';
            };
            btnCloseSubmodal.onclick = closeSubmodal;
            btnCancelNewTag.onclick = closeSubmodal;

            btnSaveNewTag.onclick = async () => {
                const val = inputModalTagName.value.trim();
                if (!val) return;
                const res = await window.py_add_tag(val);
                await refreshTagSelect();
                selectTags.value = val;
                closeSubmodal();
                statusDiv.innerText = res.msg;
                statusDiv.style.color = res.success ? '#7ee787' : '#f85149';
            };

            const savedPhonesSet = new Set();
            const savedPlaceIdsSet = new Set();

            async function refreshExistingKeys() {
                try {
                    const data = await window.py_get_existing_keys();
                    savedPhonesSet.clear();
                    savedPlaceIdsSet.clear();
                    (data.phones || []).forEach(p => savedPhonesSet.add(p));
                    (data.place_ids || []).forEach(pid => savedPlaceIdsSet.add(pid));
                } catch(_) {}
            }
            refreshExistingKeys();

            window.commitTag = async (tag) => {
                const itemsMap = tagBuffers.get(tag);
                if (!itemsMap || itemsMap.size === 0) {
                    statusDiv.innerText = `Tag '${tag}' nao possui itens para salvar.`;
                    statusDiv.style.color = '#f85149';
                    return;
                }
                const items = Array.from(itemsMap.values());
                statusDiv.innerText = `Salvando ${items.length} itens da tag '${tag}'...`;
                statusDiv.style.color = '#58a6ff';

                const res = await window.py_commit_tag_items(items, tag);
                statusDiv.innerText = res.msg;
                statusDiv.style.color = res.success ? '#7ee787' : '#f85149';

                if (res.success) {
                    items.forEach(it => {
                        if (it.phone) {
                            savedPhonesSet.add(it.phone);
                            bufferPhonesSet.delete(it.phone);
                        }
                        if (it.place_id) savedPlaceIdsSet.add(it.place_id);
                    });
                    tagBuffers.delete(tag);
                    renderTagsTable();
                    await refreshTagSelect();
                }
            };

            window.discardTag = (tag) => {
                const buf = tagBuffers.get(tag);
                if (buf) {
                    buf.forEach(it => {
                        if (it.phone) bufferPhonesSet.delete(it.phone);
                    });
                }
                tagBuffers.delete(tag);
                renderTagsTable();
                statusDiv.innerText = `Tag '${tag}' descartada.`;
                statusDiv.style.color = '#8b949e';
            };

            let isLiveActive = false;
            let liveIntervalId = null;
            let feedObserver = null;
            let scanDebounceTimer = null;
            const bufferPhonesSet = new Set();

            function isPhoneInBuffers(phone) {
                return Boolean(phone && bufferPhonesSet.has(phone));
            }

            function scanVisibleDOM() {
                const currentTag = getActiveTag();
                const articles = document.querySelectorAll('div[role="article"]');
                let newFound = 0;

                articles.forEach(card => {
                    const link = card.querySelector('a.hfpxzc');
                    if (!link) return;
                    const url = link.href || '';
                    if (!url) return;

                    const titleEl = card.querySelector('div.qBF1Pd') || link;
                    const title = (titleEl ? (titleEl.innerText || titleEl.getAttribute('aria-label')) : '').trim();

                    const phoneEl = card.querySelector('span.UsdlK');
                    const phone = phoneEl ? phoneEl.innerText.replace(/[^\d]/g, '').trim() : '';

                    let category = '';
                    let address = '';
                    const lineInfo = card.querySelectorAll('div.W4Efsd');
                    if (lineInfo.length > 0) {
                        const spans = lineInfo[0].querySelectorAll('span');
                        if (spans.length > 0) category = spans[0].innerText.trim();
                        if (spans.length > 2) address = spans[2].innerText.replace(/^[·\s]+/, '').trim();
                    }

                    const ratingEl = card.querySelector('div.AJB7ye, span[role="img"]');
                    const rating = ratingEl ? ratingEl.innerText.trim() : '';

                    // Filtro opcional: apenas com telefone
                    const onlyPhones = document.getElementById('chk-only-phones')?.checked;
                    if (onlyPhones && !phone) return;

                    const latMatch = url.match(/!3d(-?\d+\.\d+)/);
                    const lngMatch = url.match(/!4d(-?\d+\.\d+)/);
                    const pidMatch = url.match(/!1s(0x[0-9a-fA-F]+:[0-9a-fA-F]+)/);
                    const placeId = pidMatch ? pidMatch[1] : '';
                    const key = placeId || url;

                    // Ignora se ja esta salvo no SQLite (telefone ou place_id)
                    if (phone && savedPhonesSet.has(phone)) return;
                    if (placeId && savedPlaceIdsSet.has(placeId)) return;

                    if (!tagBuffers.has(currentTag)) {
                        tagBuffers.set(currentTag, new Map());
                    }
                    const itemsMap = tagBuffers.get(currentTag);

                    // Ignora se ja esta no buffer atual (por key ou mesmo telefone)
                    if (itemsMap.has(key) || isPhoneInBuffers(phone)) return;

                    if (phone) bufferPhonesSet.add(phone);
                    itemsMap.set(key, {
                        phone: phone,
                        title: title,
                        category: category,
                        address: address,
                        rating: rating,
                        latitude: latMatch ? latMatch[1] : '',
                        longitude: lngMatch ? lngMatch[1] : '',
                        place_id: placeId,
                        url: url,
                        tag: currentTag
                    });
                    newFound++;
                });

                if (newFound > 0) {
                    renderTagsTable();
                    statusDiv.innerText = `+${newFound} novos numeros na tag '${currentTag}'.`;
                    statusDiv.style.color = '#7ee787';
                }
            }

            function startFeedObserver() {
                if (feedObserver) {
                    feedObserver.disconnect();
                    feedObserver = null;
                }
                const feedEl = document.querySelector('div[role="feed"]');
                if (!feedEl) return;
                feedObserver = new MutationObserver(() => {
                    if (!isLiveActive) return;
                    if (scanDebounceTimer) clearTimeout(scanDebounceTimer);
                    scanDebounceTimer = setTimeout(scanVisibleDOM, 180);
                });
                feedObserver.observe(feedEl, { childList: true, subtree: true });
            }

            btnToggleLive.onclick = () => {
                isLiveActive = !isLiveActive;
                const liveDotFooter = document.getElementById('live-dot-footer');
                if (isLiveActive) {
                    btnToggleLive.innerText = 'DESATIVAR';
                    btnToggleLive.className = 'k-btn k-btn-red';
                    liveIndicator.innerText = 'ACTIVE';
                    liveIndicator.style.color = '#2ecc71';
                    if (liveDotFooter) liveDotFooter.style.background = '#2ecc71';
                    headerDot.style.background = '#2ecc71';
                    scanVisibleDOM();
                    startFeedObserver();
                    const intervalMs = parseInt(document.getElementById('range-scan-speed')?.value || '1500', 10);
                    liveIntervalId = setInterval(async () => {
                        if (!feedObserver) startFeedObserver();
                        scanVisibleDOM();
                        if (document.getElementById('chk-auto-scroll')?.checked) {
                            await window.py_scroll_results_down(2);
                        }
                    }, intervalMs);
                } else {
                    btnToggleLive.innerText = 'ATIVAR EXTRAÇÃO';
                    btnToggleLive.className = 'k-btn k-btn-white';
                    liveIndicator.innerText = 'STANDBY';
                    liveIndicator.style.color = '#8e9299';
                    if (liveDotFooter) liveDotFooter.style.background = '#6b7078';
                    headerDot.style.background = '#6b7078';
                    if (liveIntervalId) clearInterval(liveIntervalId);
                    if (feedObserver) { feedObserver.disconnect(); feedObserver = null; }
                }
            };

            let isScrollingBottom = false;
            btnScrollBottom.onclick = async () => {
                if (isScrollingBottom) return;
                isScrollingBottom = true;
                btnScrollBottom.innerHTML = '<span>&darr;</span> ROLANDO...';
                statusDiv.innerText = 'Rolando itens para o final...';
                statusDiv.style.color = '#e4e6eb';

                // Dispara o scroll nativo do Playwright
                await window.py_scroll_results_down(6);

                // Dispara varredura dos novos itens carregados
                scanVisibleDOM();

                btnScrollBottom.innerHTML = '<span>&darr;</span> ROLAR FINAL';
                isScrollingBottom = false;
            };

            // Alternancia de abas
            const tabGetMap = document.getElementById('tab-btn-getmap');
            const tabGetNumber = document.getElementById('tab-btn-getnumber');
            const tabGraphs = document.getElementById('tab-btn-graphs');
            const tabMapGraph = document.getElementById('tab-btn-mapgraph');
            const tabConfigs = document.getElementById('tab-btn-configs');
            const contentGetMap = document.getElementById('tab-content-getmap');
            const contentGetNumber = document.getElementById('tab-content-getnumber');
            const contentGraphs = document.getElementById('tab-content-graphs');
            const contentMapGraph = document.getElementById('tab-content-mapgraph');
            const contentConfigs = document.getElementById('tab-content-configs');

            function resetTabButtons() {
                [tabGetMap, tabGetNumber, tabGraphs, tabMapGraph, tabConfigs].forEach(btn => {
                    btn.classList.remove('active');
                });
                [contentGetMap, contentGetNumber, contentGraphs, contentMapGraph, contentConfigs].forEach(c => c.style.display = 'none');
            }

            tabGetMap.onclick = () => {
                resetTabButtons();
                tabGetMap.classList.add('active');
                contentGetMap.style.display = 'flex';
            };
            tabGetNumber.onclick = async () => {
                resetTabButtons();
                tabGetNumber.classList.add('active');
                contentGetNumber.style.display = 'flex';
                await loadDbTotals();
            };
            tabGraphs.onclick = async () => {
                resetTabButtons();
                tabGraphs.classList.add('active');
                contentGraphs.style.display = 'flex';
                await loadGraphsData();
            };
            tabMapGraph.onclick = async () => {
                resetTabButtons();
                tabMapGraph.classList.add('active');
                contentMapGraph.style.display = 'flex';
                await loadMapGraphData();
            };
            tabConfigs.onclick = () => {
                resetTabButtons();
                tabConfigs.classList.add('active');
                contentConfigs.style.display = 'flex';
            };

            let lastMapGraphHash = '';
            async function loadMapGraphData(force = false) {
                const container = document.getElementById('mapgraph-container');
                const pillsDiv = document.getElementById('mapgraph-uf-pills');
                const filterSelect = document.getElementById('mapgraph-filter');
                const tagSelect = document.getElementById('mapgraph-tag-filter');
                const filterVal = filterSelect?.value || 'ALL';
                const tagVal = tagSelect?.value || 'ALL';

                const data = await window.py_get_mapgraph_data(filterVal, tagVal);
                const mgHash = filterVal + '|' + tagVal + '|' + JSON.stringify(data.by_uf) + '|' + (data.points ? data.points.length : 0);
                if (!force && mgHash === lastMapGraphHash) {
                    return;
                }
                lastMapGraphHash = mgHash;

                const states = data.states || [];
                const points = data.points || [];
                const byUf = data.by_uf || {};
                const availTags = data.tags || [];

                if (tagSelect) {
                    const prev = tagSelect.value || 'ALL';
                    tagSelect.innerHTML = '<option value="ALL">Todas Tags</option>' +
                        availTags.map(t => `<option value="${t}">${t}</option>`).join('');
                    tagSelect.value = availTags.includes(prev) ? prev : 'ALL';
                }

                if (states.length === 0) {
                    container.innerHTML = '<div style="padding: 20px; text-align: center; color: #f87171;">brazil_states.json nao encontrado.</div>';
                    return;
                }

                const projX = (lng) => (15 + ((lng - (-74.2)) / 40.0) * 470).toFixed(1);
                const projY = (lat) => (15 + ((5.5 - lat) / 39.5) * 450).toFixed(1);

                const maxUfCount = Math.max(1, ...Object.values(byUf).map(u => u.total));

                const statePaths = states.map(st => {
                    const ufInfo = byUf[st.uf];
                    const count = ufInfo ? ufInfo.total : 0;
                    const ratio = count > 0 ? Math.max(0.18, count / maxUfCount) : 0;
                    const fill = count > 0
                        ? `rgba(46, 204, 113, ${(0.14 + ratio * 0.52).toFixed(2)})`
                        : '#14161a';
                    const dStr = st.polys.map(poly =>
                        poly.map(ring =>
                            ring.map((pt, idx) => (idx === 0 ? 'M' : 'L') + projX(pt[0]) + ',' + projY(pt[1])).join(' ') + ' Z'
                        ).join(' ')
                    ).join(' ');
                    const tip = ufInfo
                        ? `${st.uf} (${st.name}): ${ufInfo.total} locais (${ufInfo.off} OFF / ${ufInfo.on} ON)`
                        : `${st.uf} (${st.name}): 0 locais`;
                    return `<path class="k-uf-path" d="${dStr}" fill="${fill}" stroke="rgba(255,255,255,0.18)" stroke-width="0.8" data-tip="${tip.replace(/"/g, '&quot;')}" style="transition: fill 0.15s; cursor: pointer;" />`;
                }).join('');

                const dotPins = points.map(pt => {
                    const cx = projX(pt.lng);
                    const cy = projY(pt.lat);
                    const dotColor = pt.msg === 'ON' ? '#ffffff' : '#2ecc71';
                    const tip = `${pt.title || 'Local'} ${pt.phone ? '• ' + pt.phone : ''} (${pt.tag} - ${pt.msg})`;
                    return `<circle class="k-map-pin" cx="${cx}" cy="${cy}" r="2.6" fill="${dotColor}" stroke="#0d0e10" stroke-width="0.7" data-tip="${tip.replace(/"/g, '&quot;')}" style="cursor: pointer;" />`;
                }).join('');

                container.innerHTML = `
                    <div id="mapgraph-tooltip" style="display: none; position: absolute; top: 10px; left: 10px; right: 10px; background: rgba(13,14,16,0.92); border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 6px 10px; font-size: 11px; color: #ffffff; pointer-events: none; z-index: 10; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;"></div>
                    <div style="position: relative; width: 100%; flex: 1; min-height: 0; overflow: hidden; border-radius: 8px; background: #0d0e10;">
                        <svg id="mapgraph-svg" viewBox="0 0 500 480" preserveAspectRatio="xMidYMid meet" style="width: 100%; height: 100%; display: block; cursor: grab; touch-action: none; user-select: none;">
                            <g id="mapgraph-viewport" transform="translate(0, 0) scale(1)">
                                ${statePaths}
                                ${dotPins}
                            </g>
                        </svg>
                        <div style="position: absolute; bottom: 8px; right: 8px; display: flex; gap: 4px; align-items: center; z-index: 11;">
                            <span id="mapgraph-zoom-label" style="font-size: 9.5px; color: #8e9299; background: rgba(13,14,16,0.85); border: 1px solid rgba(255,255,255,0.1); padding: 3px 6px; border-radius: 6px;">1.0x</span>
                            <button id="btn-map-zoom-in" title="Zoom In" class="k-btn k-btn-dark" style="width: 24px; height: 24px; border-radius: 6px; font-size: 13px; padding: 0;">+</button>
                            <button id="btn-map-zoom-out" title="Zoom Out" class="k-btn k-btn-dark" style="width: 24px; height: 24px; border-radius: 6px; font-size: 13px; padding: 0;">&minus;</button>
                            <button id="btn-map-zoom-reset" title="Resetar Zoom" class="k-btn k-btn-dark" style="height: 24px; border-radius: 6px; font-size: 10px; padding: 0 7px;">Reset</button>
                        </div>
                    </div>
                    <div style="display: flex; justify-content: space-between; align-items: center; font-size: 10px; color: #7c8088; padding: 0 4px;">
                        <span>${points.length} pontos plotados &bull; Arraste ou use o scroll</span>
                        <span style="display: inline-flex; gap: 10px;">
                            <span><span style="color:#2ecc71;">&#9679;</span> OFF</span>
                            <span><span style="color:#ffffff;">&#9679;</span> ON</span>
                        </span>
                    </div>
                `;

                const svgEl = document.getElementById('mapgraph-svg');
                const vpEl = document.getElementById('mapgraph-viewport');
                const zoomLabel = document.getElementById('mapgraph-zoom-label');
                let mapScale = 1, mapTx = 0, mapTy = 0;

                function applyMapTransform() {
                    vpEl.setAttribute('transform', `translate(${mapTx.toFixed(2)}, ${mapTy.toFixed(2)}) scale(${mapScale.toFixed(3)})`);
                    zoomLabel.innerText = mapScale.toFixed(1) + 'x';
                    const sw = Math.max(0.15, 0.8 / mapScale).toFixed(2);
                    const pr = Math.max(0.5, 2.6 / Math.sqrt(mapScale)).toFixed(2);
                    const psw = Math.max(0.15, 0.7 / Math.sqrt(mapScale)).toFixed(2);
                    vpEl.querySelectorAll('.k-uf-path').forEach(p => p.setAttribute('stroke-width', sw));
                    vpEl.querySelectorAll('.k-map-pin').forEach(c => {
                        c.setAttribute('r', pr);
                        c.setAttribute('stroke-width', psw);
                    });
                }

                function zoomAt(factor, cxSvg, cySvg) {
                    const nextScale = Math.min(16, Math.max(1, mapScale * factor));
                    if (nextScale === mapScale) return;
                    const ratio = nextScale / mapScale;
                    mapTx = cxSvg - (cxSvg - mapTx) * ratio;
                    mapTy = cySvg - (cySvg - mapTy) * ratio;
                    mapScale = nextScale;
                    if (mapScale === 1) { mapTx = 0; mapTy = 0; }
                    applyMapTransform();
                }

                svgEl.addEventListener('wheel', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    const rect = svgEl.getBoundingClientRect();
                    const svgW = 500, svgH = 480;
                    const scaleFit = Math.min(rect.width / svgW, rect.height / svgH);
                    const offX = (rect.width - svgW * scaleFit) / 2;
                    const offY = (rect.height - svgH * scaleFit) / 2;
                    const cx = (e.clientX - rect.left - offX) / scaleFit;
                    const cy = (e.clientY - rect.top - offY) / scaleFit;
                    zoomAt(e.deltaY < 0 ? 1.25 : 0.8, cx, cy);
                }, { passive: false });

                let isPanningMap = false, panStartX = 0, panStartY = 0, panInitTx = 0, panInitTy = 0;
                svgEl.addEventListener('pointerdown', (e) => {
                    if (e.button !== 0) return;
                    isPanningMap = true;
                    svgEl.setPointerCapture(e.pointerId);
                    svgEl.style.cursor = 'grabbing';
                    panStartX = e.clientX;
                    panStartY = e.clientY;
                    panInitTx = mapTx;
                    panInitTy = mapTy;
                });
                svgEl.addEventListener('pointermove', (e) => {
                    if (!isPanningMap) return;
                    const rect = svgEl.getBoundingClientRect();
                    const scaleFit = Math.min(rect.width / 500, rect.height / 480);
                    mapTx = panInitTx + (e.clientX - panStartX) / scaleFit;
                    mapTy = panInitTy + (e.clientY - panStartY) / scaleFit;
                    applyMapTransform();
                });
                const stopMapPan = (e) => {
                    if (!isPanningMap) return;
                    isPanningMap = false;
                    svgEl.style.cursor = 'grab';
                    try { svgEl.releasePointerCapture(e.pointerId); } catch(_) {}
                };
                svgEl.addEventListener('pointerup', stopMapPan);
                svgEl.addEventListener('pointercancel', stopMapPan);

                document.getElementById('btn-map-zoom-in').onclick = () => zoomAt(1.4, 250, 240);
                document.getElementById('btn-map-zoom-out').onclick = () => zoomAt(0.7, 250, 240);
                document.getElementById('btn-map-zoom-reset').onclick = () => {
                    mapScale = 1; mapTx = 0; mapTy = 0;
                    applyMapTransform();
                };

                const tooltipEl = document.getElementById('mapgraph-tooltip');
                container.querySelectorAll('[data-tip]').forEach(el => {
                    el.addEventListener('mouseenter', () => {
                        tooltipEl.innerText = el.getAttribute('data-tip');
                        tooltipEl.style.display = 'block';
                    });
                    el.addEventListener('mouseleave', () => {
                        tooltipEl.style.display = 'none';
                    });
                });

                const sortedUfs = Object.entries(byUf).sort((a, b) => b[1].total - a[1].total);
                if (sortedUfs.length === 0) {
                    pillsDiv.innerHTML = '<span style="font-size: 11px; color: #6b7078;">Nenhum estado identificado por DDD ainda.</span>';
                } else {
                    pillsDiv.innerHTML = sortedUfs.map(([uf, info]) =>
                        `<span class="k-pill k-pill-amber" style="font-size: 10.5px;">
                            <strong style="color:#ffffff;">${uf}</strong> ${info.total}
                            <span style="color:#2ecc71;">(${info.off})</span>
                        </span>`
                    ).join('');
                }
            }
            document.getElementById('mapgraph-filter').onchange = () => loadMapGraphData(true);
            document.getElementById('mapgraph-tag-filter').onchange = () => loadMapGraphData(true);
            setInterval(() => {
                if (contentMapGraph && contentMapGraph.style.display === 'flex') {
                    loadMapGraphData(false);
                }
            }, 2500);

            let chartStatusInst = null;
            let chartTagsInst = null;
            let chartCatsInst = null;
            let lastGraphsHash = '';

            async function loadGraphsData(force = false) {
                const container = document.getElementById('graphs-container');
                const data = await window.py_get_graphs_data();
                const currentHash = JSON.stringify(data);
                if (!force && currentHash === lastGraphsHash && (chartStatusInst || data.summary?.total_places === 0)) {
                    return;
                }
                lastGraphsHash = currentHash;

                const s = data.summary || { total_places: 0, total_phones: 0, total_no_phone: 0, total_on: 0, total_off: 0 };

                if (chartStatusInst) { chartStatusInst.destroy(); chartStatusInst = null; }
                if (chartTagsInst) { chartTagsInst.destroy(); chartTagsInst = null; }
                if (chartCatsInst) { chartCatsInst.destroy(); chartCatsInst = null; }

                if (s.total_places === 0) {
                    container.innerHTML = '<div style="padding: 20px; text-align: center; color: #8b949e;">Nenhum dado salvo no banco ainda.</div>';
                    return;
                }

                container.innerHTML = `
                    <!-- Cards Resumo -->
                    <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;">
                        <div class="k-card" style="padding: 9px 6px; text-align: center;">
                            <div style="font-size: 16px; font-weight: 700; color: #ffffff;">${s.total_places}</div>
                            <div style="font-size: 9px; letter-spacing: 0.8px; color: #7c8088; margin-top: 2px;">LOCAIS</div>
                        </div>
                        <div class="k-card" style="padding: 9px 6px; text-align: center;">
                            <div style="font-size: 16px; font-weight: 700; color: #e4e6eb;">${s.total_phones}</div>
                            <div style="font-size: 9px; letter-spacing: 0.8px; color: #7c8088; margin-top: 2px;">TELEFONES</div>
                        </div>
                        <div class="k-card" style="padding: 9px 6px; text-align: center;">
                            <div style="font-size: 16px; font-weight: 700; color: #2ecc71;">${s.total_off}</div>
                            <div style="font-size: 9px; letter-spacing: 0.8px; color: #7c8088; margin-top: 2px;">OFF</div>
                        </div>
                        <div class="k-card" style="padding: 9px 6px; text-align: center;">
                            <div style="font-size: 16px; font-weight: 700; color: #8e9299;">${s.total_on}</div>
                            <div style="font-size: 9px; letter-spacing: 0.8px; color: #7c8088; margin-top: 2px;">ON</div>
                        </div>
                    </div>

                    <!-- Grafico Donut: Status -->
                    <div class="k-card">
                        <div class="k-sec-title" style="margin-bottom: 8px;">Status dos Números</div>
                        <div style="height: 140px; position: relative;">
                            <canvas id="chart-status-donut"></canvas>
                        </div>
                    </div>

                    <!-- Grafico Barras Empilhadas: Por Tag -->
                    <div class="k-card">
                        <div class="k-sec-title" style="margin-bottom: 8px;">Distribuição por Tag</div>
                        <div style="height: 145px; position: relative;">
                            <canvas id="chart-tags-bar"></canvas>
                        </div>
                    </div>

                    <!-- Grafico Barras Horizontais: Top Categorias -->
                    <div class="k-card">
                        <div class="k-sec-title" style="margin-bottom: 8px;">Top Categorias</div>
                        <div style="height: 160px; position: relative;">
                            <canvas id="chart-cats-bar"></canvas>
                        </div>
                    </div>
                `;

                if (typeof window.Chart !== 'function') {
                    container.innerHTML += '<div style="color:#f87171;font-size:11px;">Chart.js nao carregado.</div>';
                    return;
                }

                const baseText = '#7c8088';
                const gridColor = 'rgba(255, 255, 255, 0.05)';

                chartStatusInst = new window.Chart(document.getElementById('chart-status-donut'), {
                    type: 'doughnut',
                    data: {
                        labels: ['OFF (Disponiveis)', 'ON (Usados)', 'Sem Telefone'],
                        datasets: [{
                            data: [s.total_off, s.total_on, s.total_no_phone],
                            backgroundColor: ['#2ecc71', '#ffffff', '#2c3036'],
                            borderColor: '#121417',
                            borderWidth: 2
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        cutout: '64%',
                        plugins: {
                            legend: { position: 'right', labels: { color: '#c4c7ce', boxWidth: 10, font: { size: 10 } } }
                        }
                    }
                });

                const byTag = data.by_tag || [];
                chartTagsInst = new window.Chart(document.getElementById('chart-tags-bar'), {
                    type: 'bar',
                    data: {
                        labels: byTag.map(t => t.tag),
                        datasets: [
                            { label: 'OFF', data: byTag.map(t => t.off), backgroundColor: '#2ecc71' },
                            { label: 'ON', data: byTag.map(t => t.on), backgroundColor: '#ffffff' },
                            { label: 'Sem Tel', data: byTag.map(t => t.no_phone), backgroundColor: '#2c3036' }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: {
                            x: { stacked: true, ticks: { color: baseText, font: { size: 10 } }, grid: { display: false } },
                            y: { stacked: true, ticks: { color: baseText, font: { size: 10 } }, grid: { color: gridColor } }
                        },
                        plugins: {
                            legend: { labels: { color: '#c4c7ce', boxWidth: 10, font: { size: 10 } } }
                        }
                    }
                });

                const byCat = data.by_category || [];
                chartCatsInst = new window.Chart(document.getElementById('chart-cats-bar'), {
                    type: 'bar',
                    data: {
                        labels: byCat.map(c => c.category.length > 18 ? c.category.slice(0, 18) + '...' : c.category),
                        datasets: [{
                            label: 'Locais',
                            data: byCat.map(c => c.count),
                            backgroundColor: '#a1a5ad',
                            borderRadius: 4
                        }]
                    },
                    options: {
                        indexAxis: 'y',
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: {
                            x: { ticks: { color: baseText, font: { size: 10 } }, grid: { color: gridColor } },
                            y: { ticks: { color: '#c9d1d9', font: { size: 10 } }, grid: { display: false } }
                        },
                        plugins: { legend: { display: false } }
                    }
                });
            }
            setInterval(() => {
                if (contentGraphs && contentGraphs.style.display === 'flex') {
                    loadGraphsData();
                }
            }, 2500);

            // Modal de Download HTML
            const downloadSubmodal = document.getElementById('download-submodal');
            const downloadModalTag = document.getElementById('download-modal-tag');
            const downloadModalAvail = document.getElementById('download-modal-avail');
            const inputDownloadQty = document.getElementById('input-download-qty');
            const btnCloseDownloadModal = document.getElementById('btn-close-download-modal');
            const btnCancelDownload = document.getElementById('btn-cancel-download');
            const btnConfirmDownload = document.getElementById('btn-confirm-download');
            const exportStatus = document.getElementById('export-status');

            let currentDownloadTag = null;
            let currentDownloadAvail = 0;

            window.openDownloadModalForTag = (tag, avail) => {
                currentDownloadTag = tag;
                currentDownloadAvail = avail;
                downloadModalTag.innerText = tag;
                downloadModalAvail.innerText = avail;
                inputDownloadQty.value = Math.min(avail > 0 ? avail : 10, 50);
                inputDownloadQty.max = avail;
                downloadSubmodal.style.display = 'flex';
                inputDownloadQty.focus();
            };

            const closeDownloadModal = () => {
                downloadSubmodal.style.display = 'none';
                currentDownloadTag = null;
            };
            btnCloseDownloadModal.onclick = closeDownloadModal;
            btnCancelDownload.onclick = closeDownloadModal;

            btnConfirmDownload.onclick = async () => {
                if (!currentDownloadTag) return;
                const qty = parseInt(inputDownloadQty.value, 10) || 10;
                const htmlFmt = document.getElementById('sel-html-format')?.value || 'plain';
                exportStatus.innerText = `Gerando download de ${qty} números da tag '${currentDownloadTag}'...`;
                exportStatus.style.color = '#e4e6eb';

                const res = await window.py_export_tag_html(currentDownloadTag, qty, true, htmlFmt);
                if (res.success) {
                    try {
                        const blob = new Blob([res.html], { type: 'text/html;charset=utf-8;' });
                        const blobUrl = URL.createObjectURL(blob);
                        const dlLink = document.createElement('a');
                        dlLink.href = blobUrl;
                        dlLink.download = 'numbers.html';
                        document.body.appendChild(dlLink);
                        dlLink.click();
                        document.body.removeChild(dlLink);
                        setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
                    } catch(e) {}

                    exportStatus.innerText = `${res.count} números baixados para numbers.html e marcados como ON!`;
                    exportStatus.style.color = '#2ecc71';
                    closeDownloadModal();
                    await loadDbTotals(true);
                } else {
                    exportStatus.innerText = res.msg;
                    exportStatus.style.color = '#f87171';
                }
            };

            // Gerenciador de numeros por tag (Ver / Toggle ON<->OFF / Reset ON->OFF / CSV)
            const placesSubmodal = document.getElementById('places-submodal');
            const placesModalTag = document.getElementById('places-modal-tag');
            const placesModalList = document.getElementById('places-modal-list');
            const inputPlacesSearch = document.getElementById('input-places-search');
            let currentPlacesTag = null;
            let currentPlacesRows = [];

            function renderPlacesModalList() {
                const q = (inputPlacesSearch.value || '').trim().toLowerCase();
                const filtered = q
                    ? currentPlacesRows.filter(r => r.title.toLowerCase().includes(q) || r.phone.toLowerCase().includes(q))
                    : currentPlacesRows;
                if (filtered.length === 0) {
                    placesModalList.innerHTML = '<div style="padding: 16px; text-align: center; color: #6b7078; font-size: 11px;">Nenhum número encontrado.</div>';
                    return;
                }
                placesModalList.innerHTML = `<table class="k-table" style="font-size: 11px;"><tbody>` + filtered.map(r => {
                    const isOff = r.msg !== 'ON';
                    return `
                        <tr>
                            <td style="padding: 7px 10px;">
                                <div style="color:#ffffff; font-weight:600; max-width:170px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${r.title || 'Sem nome'}</div>
                                <div style="color:#8e9299; font-size:10px;">${r.phone}</div>
                            </td>
                            <td style="padding: 7px 10px; text-align: right;">
                                <button onclick="window.togglePlaceStatus('${r.phone}', '${isOff ? 'ON' : 'OFF'}')" class="k-pill ${isOff ? 'k-pill-green' : 'k-pill-amber'}" style="cursor:pointer;">
                                    ${isOff ? 'OFF' : 'ON'}
                                </button>
                            </td>
                        </tr>
                    `;
                }).join('') + `</tbody></table>`;
            }

            window.openPlacesModalForTag = async (tag) => {
                currentPlacesTag = tag;
                placesModalTag.innerText = tag;
                inputPlacesSearch.value = '';
                placesModalList.innerHTML = '<div style="padding: 16px; text-align: center; color: #6b7078; font-size: 11px;">Carregando...</div>';
                placesSubmodal.style.display = 'flex';
                currentPlacesRows = await window.py_get_tag_places(tag);
                renderPlacesModalList();
            };

            window.togglePlaceStatus = async (phone, newMsg) => {
                await window.py_toggle_place_msg(phone, newMsg);
                const item = currentPlacesRows.find(r => r.phone === phone);
                if (item) item.msg = newMsg;
                renderPlacesModalList();
                await loadDbTotals(true);
            };

            document.getElementById('btn-close-places-modal').onclick = () => {
                placesSubmodal.style.display = 'none';
                currentPlacesTag = null;
            };
            inputPlacesSearch.oninput = renderPlacesModalList;

            window.exportCsvForTag = async (tag) => {
                const res = await window.py_export_tag_csv(tag);
                if (res.success && res.csv) {
                    try {
                        const blob = new Blob([res.csv], { type: 'text/csv;charset=utf-8;' });
                        const url = URL.createObjectURL(blob);
                        const a = document.createElement('a');
                        a.href = url;
                        a.download = res.filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        setTimeout(() => URL.revokeObjectURL(url), 1500);
                    } catch(_) {}
                    exportStatus.innerText = res.msg;
                    exportStatus.style.color = '#2ecc71';
                } else {
                    exportStatus.innerText = res.msg || 'Erro ao exportar CSV.';
                    exportStatus.style.color = '#f87171';
                }
            };

            let lastDbTotalsHash = '';
            async function loadDbTotals(force = false) {
                const rows = await window.py_get_db_totals();
                const hash = JSON.stringify(rows);
                if (!force && hash === lastDbTotalsHash) return;
                lastDbTotalsHash = hash;

                const tbody = document.getElementById('db-totals-body');
                if (rows.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="4" style="padding: 16px; text-align: center; color: #6b7078;">Nenhum dado definitivo no banco.</td></tr>';
                    return;
                }
                tbody.innerHTML = rows.map(r => {
                    const hasAvail = r.disponiveis > 0;
                    return `
                        <tr>
                            <td style="padding: 10px 12px; vertical-align: middle;">
                                <div style="color: #ffffff; font-weight: 600; font-size: 12px;">${r.tag}</div>
                                <div style="color: #6b7078; font-size: 10px; margin-top: 2px;">${r.phones} telefones</div>
                            </td>
                            <td style="padding: 10px 8px; text-align: center; vertical-align: middle;">
                                <span class="k-pill k-pill-green" style="min-width: 32px; text-align: center;">${r.disponiveis}</span>
                            </td>
                            <td style="padding: 10px 8px; text-align: center; vertical-align: middle;">
                                <span class="k-pill k-pill-amber" style="min-width: 32px; text-align: center;">${r.usados}</span>
                            </td>
                            <td style="padding: 10px 12px; text-align: right; vertical-align: middle;">
                                <div style="display: inline-flex; gap: 5px;">
                                    <button onclick="window.openPlacesModalForTag('${r.tag}')" class="k-btn k-btn-dark" style="padding: 5px 8px; font-size: 10.5px; border-radius: 7px;">Ver</button>
                                    <button onclick="window.exportCsvForTag('${r.tag}')" class="k-btn k-btn-dark" style="padding: 5px 8px; font-size: 10.5px; border-radius: 7px;">CSV</button>
                                    <button onclick="window.openDownloadModalForTag('${r.tag}', ${r.disponiveis})" class="k-btn ${hasAvail ? 'k-btn-white' : 'k-btn-dark'}" style="padding: 5px 10px; font-size: 10.5px; border-radius: 7px; ${hasAvail ? '' : 'opacity: 0.45;'}">Baixar</button>
                                </div>
                            </td>
                        </tr>
                    `;
                }).join('');
            }
            setInterval(() => {
                if (contentGetNumber && contentGetNumber.style.display === 'flex') {
                    loadDbTotals(false);
                }
            }, 2500);

            // Drag com Pointer Capture
            const header = document.getElementById('panel-header');
            let isDragging = false, startX, startY, initX, initY;
            header.addEventListener('pointerdown', (e) => {
                if (e.target.id === 'btn-toggle-body') return;
                isDragging = true;
                header.setPointerCapture(e.pointerId);
                startX = e.clientX; startY = e.clientY;
                initX = panel.offsetLeft; initY = panel.offsetTop;
            });
            header.addEventListener('pointermove', (e) => {
                if (!isDragging) return;
                panel.style.left = (initX + (e.clientX - startX)) + 'px';
                panel.style.top = (initY + (e.clientY - startY)) + 'px';
                panel.style.right = 'auto';
            });
            const stopDrag = (e) => {
                if (!isDragging) return;
                isDragging = false;
                try { header.releasePointerCapture(e.pointerId); } catch(_) {}
                header.style.cursor = 'grab';
            };
            header.addEventListener('pointerup', stopDrag);
            header.addEventListener('pointercancel', stopDrag);

            // Resize com Pointer Capture
            const resizer = document.getElementById('panel-resizer');
            let isResizing = false, rStartX, rStartY, initW, initH;
            resizer.addEventListener('pointerdown', (e) => {
                e.stopPropagation(); e.preventDefault();
                isResizing = true;
                resizer.setPointerCapture(e.pointerId);
                rStartX = e.clientX; rStartY = e.clientY;
                initW = panel.offsetWidth; initH = panel.offsetHeight;
                panel.style.left = panel.offsetLeft + 'px';
                panel.style.top = panel.offsetTop + 'px';
                panel.style.right = 'auto';
            });
            resizer.addEventListener('pointermove', (e) => {
                if (!isResizing) return;
                panel.style.width = Math.max(500, initW + (e.clientX - rStartX)) + 'px';
                panel.style.height = Math.max(380, initH + (e.clientY - rStartY)) + 'px';
            });
            const stopResize = (e) => {
                if (!isResizing) return;
                isResizing = false;
                try { resizer.releasePointerCapture(e.pointerId); } catch(_) {}
            };
            resizer.addEventListener('pointerup', stopResize);
            resizer.addEventListener('pointercancel', stopResize);

            // Minimizar / Expandir mantendo layout compacto no header
            let collapsed = false;
            document.getElementById('btn-toggle-body').onclick = () => {
                collapsed = !collapsed;
                const sidebar = panel.querySelector('.k-sidebar');
                const sidebarFoot = panel.querySelector('.k-sidebar-foot');
                const headerEl = document.getElementById('panel-header');
                if (collapsed) {
                    panel.dataset.prevW = panel.style.width || panel.offsetWidth + 'px';
                    panel.dataset.prevH = panel.style.height || panel.offsetHeight + 'px';
                    panel.style.minWidth = '170px';
                    panel.style.minHeight = '0px';
                    panel.style.width = '170px';
                    panel.style.height = 'auto';
                    if (sidebar) { sidebar.style.width = '100%'; sidebar.style.borderRight = 'none'; }
                    if (sidebarFoot) sidebarFoot.style.display = 'none';
                    if (headerEl) { headerEl.style.marginBottom = '0'; headerEl.style.borderBottom = 'none'; headerEl.style.paddingBottom = '4px'; }
                } else {
                    panel.style.minWidth = '500px';
                    panel.style.minHeight = '380px';
                    panel.style.width = panel.dataset.prevW || '640px';
                    panel.style.height = panel.dataset.prevH || '475px';
                    if (sidebar) { sidebar.style.width = '158px'; sidebar.style.borderRight = '1px solid rgba(255, 255, 255, 0.06)'; }
                    if (sidebarFoot) sidebarFoot.style.display = 'flex';
                    if (headerEl) { headerEl.style.marginBottom = '6px'; headerEl.style.borderBottom = '1px solid rgba(255, 255, 255, 0.05)'; headerEl.style.paddingBottom = '10px'; }
                }
                document.getElementById('tab-bar').style.display = collapsed ? 'none' : 'flex';
                document.getElementById('panel-content').style.display = collapsed ? 'none' : 'flex';
                document.getElementById('panel-statusbar').style.display = collapsed ? 'none' : 'flex';
                document.getElementById('panel-resizer').style.display = collapsed ? 'none' : 'flex';
                document.getElementById('btn-toggle-body').innerHTML = collapsed ? '&#43;' : '&minus;';
            };

            let cleanUiStyleEl = null;
            function applyCleanUi(enabled) {
                if (enabled) {
                    if (!cleanUiStyleEl) {
                        cleanUiStyleEl = document.createElement('style');
                        cleanUiStyleEl.innerHTML = `
                            div.bJzME.swiSze,
                            .bJzME.swiSze.IJUlqd,
                            ul.ODXihb,
                            .Hk4XGb,
                            .fp2VUc {
                                display: none !important;
                            }
                        `;
                        document.head.appendChild(cleanUiStyleEl);
                    }
                } else if (cleanUiStyleEl) {
                    cleanUiStyleEl.remove();
                    cleanUiStyleEl = null;
                }
            }

            const chkCleanUi = document.getElementById('chk-clean-ui');
            const chkBlockMedia = document.getElementById('chk-block-media');
            const chkOnlyPhones = document.getElementById('chk-only-phones');
            const chkAutoScroll = document.getElementById('chk-auto-scroll');
            const chkAutoPan = document.getElementById('chk-auto-pan');
            const selHtmlFormat = document.getElementById('sel-html-format');
            const rangeScanSpeed = document.getElementById('range-scan-speed');
            const labelScanSpeed = document.getElementById('label-scan-speed');

            chkCleanUi.onchange = (e) => {
                applyCleanUi(e.target.checked);
                window.py_save_setting('clean_ui', e.target.checked ? '1' : '0');
            };
            if (chkBlockMedia) {
                chkBlockMedia.onchange = (e) => {
                    window.py_save_setting('block_media', e.target.checked ? '1' : '0');
                    if (window.py_set_block_media) window.py_set_block_media(e.target.checked);
                };
            }
            chkOnlyPhones.onchange = (e) => window.py_save_setting('only_phones', e.target.checked ? '1' : '0');
            chkAutoScroll.onchange = (e) => window.py_save_setting('auto_scroll', e.target.checked ? '1' : '0');
            selHtmlFormat.onchange = (e) => window.py_save_setting('html_format', e.target.value);

            rangeScanSpeed.oninput = () => {
                const sec = (rangeScanSpeed.value / 1000).toFixed(1);
                labelScanSpeed.innerText = sec + 's';
                window.py_save_setting('scan_speed', rangeScanSpeed.value);
                if (isLiveActive) {
                    clearInterval(liveIntervalId);
                    liveIntervalId = setInterval(async () => {
                        scanVisibleDOM();
                        if (chkAutoScroll?.checked) {
                            await window.py_scroll_results_down(2);
                        }
                    }, parseInt(rangeScanSpeed.value, 10));
                }
            };

            chkAutoPan.onchange = (e) => {
                window.py_save_setting('auto_pan', e.target.checked ? '1' : '0');
                const btn = document.querySelector('button[jsaction*="queryOnPan.toggle"]');
                if (btn) btn.click();
            };

            (async function restoreSettings() {
                try {
                    const st = await window.py_get_settings();
                    if (st.only_phones !== undefined) chkOnlyPhones.checked = st.only_phones === '1';
                    if (st.auto_scroll !== undefined) chkAutoScroll.checked = st.auto_scroll === '1';
                    if (st.auto_pan !== undefined) chkAutoPan.checked = st.auto_pan === '1';
                    if (st.clean_ui !== undefined) {
                        chkCleanUi.checked = st.clean_ui === '1';
                        applyCleanUi(chkCleanUi.checked);
                    }
                    if (st.block_media !== undefined && chkBlockMedia) {
                        chkBlockMedia.checked = st.block_media === '1';
                    }
                    if (st.scan_speed) {
                        rangeScanSpeed.value = st.scan_speed;
                        labelScanSpeed.innerText = (parseInt(st.scan_speed, 10) / 1000).toFixed(1) + 's';
                    }
                    if (st.html_format) selHtmlFormat.value = st.html_format;
                } catch(_) {}
            })();

            const configsStatus = document.getElementById('configs-status');
            function showConfigsStatus(msg, ok = true) {
                if (!configsStatus) return;
                configsStatus.innerText = msg;
                configsStatus.style.color = ok ? '#2ecc71' : '#f87171';
            }

            document.getElementById('btn-export-db').onclick = async () => {
                const res = await window.py_export_db();
                if (res.success && res.b64) {
                    try {
                        const binStr = atob(res.b64);
                        const bytes = new Uint8Array(binStr.length);
                        for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
                        const blob = new Blob([bytes], { type: 'application/octet-stream' });
                        const url = URL.createObjectURL(blob);
                        const a = document.createElement('a');
                        a.href = url;
                        a.download = res.filename || 'getmap_backup.db';
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        setTimeout(() => URL.revokeObjectURL(url), 1500);
                    } catch(_) {}
                }
                showConfigsStatus(res.msg, res.success);
            };

            const inputImportDb = document.getElementById('input-import-db');
            document.getElementById('btn-import-db').onclick = () => {
                inputImportDb.value = '';
                inputImportDb.click();
            };
            inputImportDb.onchange = (e) => {
                const file = e.target.files && e.target.files[0];
                if (!file) return;
                const reader = new FileReader();
                reader.onload = async () => {
                    const res = await window.py_import_db(reader.result);
                    showConfigsStatus(res.msg, res.success);
                    if (res.success) {
                        await refreshExistingKeys();
                        await refreshTagSelect();
                        await loadDbTotals(true);
                    }
                };
                reader.readAsDataURL(file);
            };

            let resetConfirmTimer = null;
            let resetArmed = false;
            const btnResetDb = document.getElementById('btn-reset-db');
            btnResetDb.onclick = async () => {
                if (!resetArmed) {
                    resetArmed = true;
                    btnResetDb.innerText = 'Confirmar?';
                    showConfigsStatus('Clique novamente em Confirmar? para apagar tudo.', false);
                    if (resetConfirmTimer) clearTimeout(resetConfirmTimer);
                    resetConfirmTimer = setTimeout(() => {
                        resetArmed = false;
                        btnResetDb.innerText = 'Limpar';
                    }, 4000);
                    return;
                }
                resetArmed = false;
                if (resetConfirmTimer) clearTimeout(resetConfirmTimer);
                btnResetDb.innerText = 'Limpar';
                const res = await window.py_reset_db();
                savedPhonesSet.clear();
                savedPlaceIdsSet.clear();
                showConfigsStatus(res.msg, res.success);
                await loadDbTotals(true);
            };
