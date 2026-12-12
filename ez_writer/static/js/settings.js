// Settings Page JavaScript

// Current selected API (default: gemini)
let currentSelectedAPI = 'gemini';

// Default model lists matching Amz_Tube_Pro
const defaultModels = {
    gemini: ['gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-2.0-flash-exp'],
    openai: ['gpt-4o', 'gpt-4o-mini', 'gpt-4.5-preview', 'gpt-4-turbo', 'gpt-4'],
    deepseek: ['deepseek-v4-flash', 'deepseek-chat', 'deepseek-reasoner'],
    longcat: ['LongCat-Flash-Chat', 'LongCat-Pro-Chat', 'LongCat-2.0-Preview'],
    openrouter: ['google/gemini-2.0-flash-001', 'deepseek/deepseek-chat', 'meta-llama/llama-3.3-70b-instruct', 'openai/gpt-4o-mini', 'anthropic/claude-3.5-sonnet', 'inclusionai/ling-2.6-flash'],
    groq: ['llama-3.3-70b-versatile', 'deepseek-r1-distill-llama-70b', 'qwen/qwen3-32b', 'openai/gpt-oss-20b']
};

let modelsState = JSON.parse(JSON.stringify(defaultModels));
let currentModelModalService = null;
let currentModelModalMode = null;
let currentModelModalTargetVal = null;
let pendingDeleteModelService = null;
let pendingDeleteModelValue = null;

// Custom providers state (user-defined OpenAI-compatible providers)
let customProviders = [];

// Load configuration on page load
window.addEventListener('DOMContentLoaded', () => {
    loadConfig();
    setupPAAPIToggle();
    setupImageSourceToggle();
    setupModalListeners();
});

function setupModalListeners() {
    // Close modals and custom dropdowns on Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.shadcn-custom-select-wrapper.open').forEach(w => {
                w.classList.remove('open');
                w.querySelector('.shadcn-custom-select-trigger')?.setAttribute('aria-expanded', 'false');
                const pc = w.closest('.glass-card') || w.closest('.shadcn-card');
                if (pc) pc.style.zIndex = '';
            });
            closeEditPartnerTagModal();
            closeDeletePartnerTagModal();
            closeDeleteWpSiteModal();
            closeWordPressModal();
            closeModelModal();
            closeDeleteModelModal();
            closeCustomProviderModal();
        }
    });

    // Close custom dropdowns when clicking outside
    document.addEventListener('click', (e) => {
        if (!e.target.closest('.shadcn-custom-select-wrapper')) {
            document.querySelectorAll('.shadcn-custom-select-wrapper.open').forEach(w => {
                w.classList.remove('open');
                w.querySelector('.shadcn-custom-select-trigger')?.setAttribute('aria-expanded', 'false');
                const pc = w.closest('.glass-card') || w.closest('.shadcn-card');
                if (pc) pc.style.zIndex = '';
            });
        }
    });

    // Save on Enter in edit modal
    document.getElementById('edit-partner-tag-id')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            saveEditPartnerTag();
        }
    });

    // Save on Enter in WordPress modal
    document.getElementById('wp-modal-site-name')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            saveWordPressSite();
        }
    });

    // Close modals when clicking outside
    document.getElementById('editPartnerTagModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'editPartnerTagModal') {
            closeEditPartnerTagModal();
        }
    });

    document.getElementById('deletePartnerTagModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'deletePartnerTagModal') {
            closeDeletePartnerTagModal();
        }
    });

    document.getElementById('deleteWpSiteModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'deleteWpSiteModal') {
            closeDeleteWpSiteModal();
        }
    });

    document.getElementById('wordpressSiteModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'wordpressSiteModal') {
            closeWordPressModal();
        }
    });

    document.getElementById('modelModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'modelModal') {
            closeModelModal();
        }
    });

    document.getElementById('deleteModelModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'deleteModelModal') {
            closeDeleteModelModal();
        }
    });
}

// Custom shadcn UI Select Implementation (Matching Amz_Tube_Pro)
function initShadcnSelect(selectEl, options = {}) {
    if (!selectEl) return;
    const isSearchable = options.searchable || false;
    const searchPlaceholder = options.searchPlaceholder || 'Search...';
    const wrapperClass = options.wrapperClass || '';

    selectEl.style.setProperty('display', 'none', 'important');
    let wrapper = selectEl.nextElementSibling;
    if (!wrapper || !wrapper.classList.contains('shadcn-custom-select-wrapper')) {
        wrapper = document.createElement('div');
        wrapper.className = `shadcn-custom-select-wrapper ${wrapperClass}`.trim();
        selectEl.parentNode.insertBefore(wrapper, selectEl.nextSibling);
    } else {
        const isOpen = wrapper.classList.contains('open');
        wrapper.className = (`shadcn-custom-select-wrapper ${wrapperClass}` + (isOpen ? ' open' : '')).trim();
    }

    function render() {
        const selectedOpt = selectEl.selectedOptions[0] || selectEl.options[0];
        const selectedText = selectedOpt ? selectedOpt.text : 'Select an option';
        const selectedVal = selectedOpt ? selectedOpt.value : '';

        const selIcon = selectedOpt ? selectedOpt.getAttribute('data-icon') : null;
        const selColor = selectedOpt ? (selectedOpt.getAttribute('data-color') || 'text-primary') : 'text-primary';
        const selBadge = selectedOpt ? selectedOpt.getAttribute('data-badge') : null;
        const isMono = selectedOpt && selectedOpt.getAttribute('data-mono') === 'true';
        const selSub = selectedOpt ? selectedOpt.getAttribute('data-sub') : null;

        function renderSelectIcon(iconName, iconColor) {
            if (!iconName) return '';
            if (iconName.startsWith('bi')) {
                return `<i class="${iconName} shrink-0 ${iconColor}"></i>`;
            }
            return `<i data-lucide="${iconName}" class="w-3.5 h-3.5 shrink-0 ${iconColor}"></i>`;
        }

        wrapper.innerHTML = `
            <button type="button" class="shadcn-custom-select-trigger" aria-haspopup="listbox" aria-expanded="false">
                <span class="select-label truncate text-left flex-1 flex items-center gap-2">
                    ${renderSelectIcon(selIcon, selColor)}
                    <span class="truncate ${isMono ? 'font-mono' : ''}">${selectedText}</span>
                    ${selSub ? `<span class="text-[11px] text-muted-foreground/80 font-mono truncate hidden sm:inline">(${selSub})</span>` : ''}
                    ${selBadge ? `<span class="px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded bg-primary/10 text-primary border border-primary/20 shrink-0">${selBadge}</span>` : ''}
                </span>
                <i data-lucide="${isSearchable ? 'chevrons-up-down' : 'chevron-down'}" class="chevron-icon w-3.5 h-3.5 shrink-0 ml-2 text-muted-foreground"></i>
            </button>
            <div class="shadcn-custom-select-content">
                ${isSearchable ? `
                <div class="shadcn-custom-select-search">
                    <i data-lucide="search" class="w-3.5 h-3.5 text-muted-foreground shrink-0"></i>
                    <input type="text" class="search-input" placeholder="${searchPlaceholder}" autocomplete="off">
                </div>
                ` : ''}
                <div class="shadcn-custom-select-items scrollbar-thin">
                    ${Array.from(selectEl.options).map(opt => {
            const optIcon = opt.getAttribute('data-icon');
            const optColor = opt.getAttribute('data-color') || 'text-primary';
            const optBadge = opt.getAttribute('data-badge');
            const optMono = opt.getAttribute('data-mono') === 'true';
            const optSub = opt.getAttribute('data-sub');
            return `
                        <div class="shadcn-custom-select-item ${opt.value === selectedVal ? 'selected' : ''}" data-value="${opt.value}" data-label="${(opt.text + (optSub ? ' ' + optSub : '')).replace(/"/g, '&quot;')}">
                            <div class="flex items-center gap-2 truncate flex-1 min-w-0">
                                ${renderSelectIcon(optIcon, optColor)}
                                <span class="truncate ${optMono ? 'font-mono' : ''}">${opt.text}</span>
                                ${optSub ? `<span class="text-[10px] text-muted-foreground/70 font-mono truncate">(${optSub})</span>` : ''}
                                ${optBadge ? `<span class="px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded bg-primary/10 text-primary border border-primary/20 shrink-0">${optBadge}</span>` : ''}
                            </div>
                            <i data-lucide="check" class="check-icon w-3.5 h-3.5 shrink-0 ml-2"></i>
                        </div>
                        `;
        }).join('')}
                    ${isSearchable ? `<div class="shadcn-custom-select-empty hidden">No matching options found.</div>` : ''}
                </div>
            </div>
        `;

        if (window.lucide) {
            lucide.createIcons({ root: wrapper });
        }

        const trigger = wrapper.querySelector('.shadcn-custom-select-trigger');
        const searchInput = wrapper.querySelector('.search-input');
        const items = wrapper.querySelectorAll('.shadcn-custom-select-item');
        const emptyEl = wrapper.querySelector('.shadcn-custom-select-empty');
        const parentCard = wrapper.closest('.glass-card') || wrapper.closest('.shadcn-card');

        trigger.onclick = (e) => {
            e.stopPropagation();
            const isOpen = wrapper.classList.contains('open');

            // Close any other open dropdowns
            document.querySelectorAll('.shadcn-custom-select-wrapper.open').forEach(w => {
                if (w !== wrapper) {
                    w.classList.remove('open');
                    w.querySelector('.shadcn-custom-select-trigger')?.setAttribute('aria-expanded', 'false');
                    const pc = w.closest('.glass-card') || w.closest('.shadcn-card');
                    if (pc) pc.style.zIndex = '';
                }
            });

            if (isOpen) {
                wrapper.classList.remove('open');
                trigger.setAttribute('aria-expanded', 'false');
                if (parentCard) parentCard.style.zIndex = '';
            } else {
                wrapper.classList.add('open');
                trigger.setAttribute('aria-expanded', 'true');
                if (parentCard) parentCard.style.zIndex = '50';
                if (searchInput) {
                    searchInput.value = '';
                    filterItems('');
                    setTimeout(() => searchInput.focus(), 60);
                }
            }
        };

        if (searchInput) {
            searchInput.onclick = (e) => e.stopPropagation();
            searchInput.oninput = (e) => {
                filterItems(e.target.value.trim().toLowerCase());
            };
            searchInput.onkeydown = (e) => {
                if (e.key === 'Escape') {
                    wrapper.classList.remove('open');
                    trigger.setAttribute('aria-expanded', 'false');
                    if (parentCard) parentCard.style.zIndex = '';
                    trigger.focus();
                } else if (e.key === 'Enter') {
                    e.preventDefault();
                    const visibleItems = Array.from(items).filter(it => it.style.display !== 'none');
                    if (visibleItems.length > 0) {
                        visibleItems[0].click();
                    }
                }
            };
        }

        function filterItems(query) {
            let count = 0;
            items.forEach(item => {
                const text = (item.getAttribute('data-label') || '').toLowerCase();
                if (!query || text.includes(query)) {
                    item.style.display = 'flex';
                    count++;
                } else {
                    item.style.display = 'none';
                }
            });
            if (emptyEl) {
                if (count === 0) {
                    emptyEl.classList.remove('hidden');
                } else {
                    emptyEl.classList.add('hidden');
                }
            }
        }

        items.forEach(item => {
            item.onclick = (e) => {
                e.stopPropagation();
                const val = item.getAttribute('data-value');
                selectEl.value = val;

                wrapper.classList.remove('open');
                trigger.setAttribute('aria-expanded', 'false');
                if (parentCard) parentCard.style.zIndex = '';

                render();

                // Dispatch change event to trigger native onchange handlers
                selectEl.dispatchEvent(new Event('change', { bubbles: true }));
            };
        });
    }

    render();
    selectEl._syncCustomSelect = render;
}

// Model dropdown rendering and management (Matching Amz_Tube_Pro)
function renderModelDropdown(service, selectedVal) {
    const select = document.getElementById(service + '_model');
    if (!select) return;
    const list = modelsState[service] || [];
    select.innerHTML = '';
    list.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m;
        opt.textContent = m;
        select.appendChild(opt);
    });
    if (selectedVal && list.includes(selectedVal)) {
        select.value = selectedVal;
    } else if (list.length > 0) {
        select.value = list[0];
    }
    initShadcnSelect(select);
}

function addNewModel(service) {
    currentModelModalService = service;
    currentModelModalMode = 'add';
    currentModelModalTargetVal = null;

    const titleEl = document.getElementById('modelModalTitleText');
    const subEl = document.getElementById('modelModalSubtitle');
    const inputEl = document.getElementById('modelModalInput');
    const modalEl = document.getElementById('modelModal');

    if (titleEl) titleEl.innerText = `Add New ${service.toUpperCase()} Model`;
    if (subEl) subEl.innerText = `Enter a model ID to add to your ${service} list.`;
    if (inputEl) inputEl.value = '';
    if (modalEl) modalEl.classList.remove('hidden');
    if (typeof lucide !== 'undefined') lucide.createIcons();
    setTimeout(() => inputEl?.focus(), 100);
}

function editSelectedModel(service) {
    const select = document.getElementById(service + '_model');
    if (!select || !select.value) return;

    currentModelModalService = service;
    currentModelModalMode = 'edit';
    currentModelModalTargetVal = select.value;

    const titleEl = document.getElementById('modelModalTitleText');
    const subEl = document.getElementById('modelModalSubtitle');
    const inputEl = document.getElementById('modelModalInput');
    const modalEl = document.getElementById('modelModal');

    if (titleEl) titleEl.innerText = `Edit ${service.toUpperCase()} Model`;
    if (subEl) subEl.innerText = `Rename or update model ID '${select.value}'.`;
    if (inputEl) inputEl.value = select.value;
    if (modalEl) modalEl.classList.remove('hidden');
    if (typeof lucide !== 'undefined') lucide.createIcons();
    setTimeout(() => inputEl?.focus(), 100);
}

function deleteSelectedModel(service) {
    const select = document.getElementById(service + '_model');
    if (!select || !select.value) return;
    const valToDelete = select.value;

    const list = modelsState[service] || [];
    if (list.length <= 1) {
        showAlert(`You must keep at least one model in the list for ${service.toUpperCase()}.`, 'warning');
        return;
    }

    pendingDeleteModelService = service;
    pendingDeleteModelValue = valToDelete;

    const targetNameEl = document.getElementById('deleteModelTargetName');
    const targetServiceEl = document.getElementById('deleteModelTargetService');
    const modalEl = document.getElementById('deleteModelModal');

    if (targetNameEl) targetNameEl.textContent = valToDelete;
    if (targetServiceEl) targetServiceEl.textContent = service.toUpperCase();
    if (modalEl) modalEl.classList.remove('hidden');
    if (typeof lucide !== 'undefined') lucide.createIcons();
    setTimeout(() => document.getElementById('confirmDeleteModelBtn')?.focus(), 80);
}

function closeDeleteModelModal() {
    const modalEl = document.getElementById('deleteModelModal');
    if (modalEl) modalEl.classList.add('hidden');
    pendingDeleteModelService = null;
    pendingDeleteModelValue = null;
}

function confirmDeleteModel() {
    if (!pendingDeleteModelService || !pendingDeleteModelValue) return;
    const service = pendingDeleteModelService;
    const valToDelete = pendingDeleteModelValue;

    const list = modelsState[service] || [];
    modelsState[service] = list.filter(m => m !== valToDelete);
    renderModelDropdown(service, modelsState[service][0]);
    closeDeleteModelModal();
    saveSettings();
    showAlert(`Model '${valToDelete}' removed successfully.`, 'success');
}

// ==========================================
// Custom AI Providers (Add / Manage / Test)
// ==========================================

function renderCustomProviders() {
    const listEl = document.getElementById('custom-provider-list');
    if (!listEl) return;

    if (!customProviders.length) {
        listEl.innerHTML = `<div class="text-xs text-muted-foreground text-center py-6 border border-dashed border-border rounded-lg">
            No custom providers yet. Click "Add Provider" to create one.
        </div>`;
        return;
    }

    listEl.innerHTML = customProviders.map(p => {
        const isActive = (document.getElementById('llm_service')?.value === p.id);
        const keyCount = (p.api_keys || []).length;
        return `
        <div class="flex items-center justify-between gap-3 p-3 rounded-lg border ${isActive ? 'border-emerald-500/40 bg-emerald-500/5' : 'border-border bg-muted/30'}">
            <div class="min-w-0 flex-1">
                <div class="flex items-center gap-2">
                    <span class="text-xs font-semibold text-foreground truncate">${escapeHtml(p.name || p.id)}</span>
                    ${isActive ? '<span class="text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-500">Active</span>' : ''}
                </div>
                <div class="text-[11px] text-muted-foreground font-mono truncate mt-0.5">${escapeHtml(p.model || 'no model')}</div>
                <div class="text-[10px] text-muted-foreground truncate">${escapeHtml(p.endpoint || '')} · ${keyCount} key${keyCount === 1 ? '' : 's'}</div>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
                <button type="button" onclick="testSavedProvider('${p.id}')"
                    class="shadcn-btn shadcn-btn-outline h-8 px-2 text-xs gap-1" title="Test Connection">
                    <i data-lucide="wifi" class="w-3 h-3"></i>
                </button>
                <button type="button" onclick="openCustomProviderModal('${p.id}')"
                    class="shadcn-btn shadcn-btn-outline h-8 px-2 text-xs gap-1" title="Edit Provider">
                    <i data-lucide="edit-2" class="w-3 h-3"></i>
                </button>
                <button type="button" onclick="deleteCustomProvider('${p.id}')"
                    class="shadcn-btn shadcn-btn-outline text-destructive hover:bg-destructive/10 border-destructive/30 h-8 px-2 text-xs gap-1" title="Delete Provider">
                    <i data-lucide="trash-2" class="w-3 h-3"></i>
                </button>
            </div>
        </div>`;
    }).join('');

    if (typeof lucide !== 'undefined') lucide.createIcons();
}

function escapeHtml(str) {
    return String(str == null ? '' : str)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function openCustomProviderModal(providerId) {
    const modal = document.getElementById('customProviderModal');
    if (!modal) return;

    const titleEl = document.getElementById('customProviderModalTitle');
    const idEl = document.getElementById('custom-provider-id');
    const nameEl = document.getElementById('custom-provider-name');
    const epEl = document.getElementById('custom-provider-endpoint');
    const modelEl = document.getElementById('custom-provider-model');
    const keysEl = document.getElementById('custom-provider-keys');
    const resultEl = document.getElementById('custom-provider-test-result');

    if (resultEl) resultEl.classList.add('hidden');

    if (providerId) {
        const p = customProviders.find(x => x.id === providerId);
        if (!p) return;
        if (titleEl) titleEl.textContent = 'Edit Custom Provider';
        if (idEl) idEl.value = p.id;
        if (nameEl) nameEl.value = p.name || '';
        if (epEl) epEl.value = p.endpoint || '';
        if (modelEl) modelEl.value = p.model || '';
        if (keysEl) keysEl.value = (p.api_keys || []).join('\n');
    } else {
        if (titleEl) titleEl.textContent = 'Add Custom Provider';
        if (idEl) idEl.value = '';
        if (nameEl) nameEl.value = '';
        if (epEl) epEl.value = '';
        if (modelEl) modelEl.value = '';
        if (keysEl) keysEl.value = '';
    }

    modal.classList.remove('hidden');
    if (typeof lucide !== 'undefined') lucide.createIcons();
    setTimeout(() => nameEl?.focus(), 100);
}

function closeCustomProviderModal() {
    const modal = document.getElementById('customProviderModal');
    if (modal) modal.classList.add('hidden');
}

function readCustomProviderForm() {
    return {
        id: document.getElementById('custom-provider-id')?.value?.trim() || '',
        name: document.getElementById('custom-provider-name')?.value?.trim() || '',
        endpoint: document.getElementById('custom-provider-endpoint')?.value?.trim() || '',
        model: document.getElementById('custom-provider-model')?.value?.trim() || '',
        api_keys: (document.getElementById('custom-provider-keys')?.value || '')
            .split('\n').map(k => k.trim()).filter(k => k)
    };
}

function saveCustomProvider() {
    const form = readCustomProviderForm();

    if (!form.name) { showAlert('Provider name is required.', 'danger'); return; }
    if (!form.endpoint) { showAlert('API endpoint is required.', 'danger'); return; }
    if (!form.model) { showAlert('Model ID is required.', 'danger'); return; }
    if (!form.api_keys.length) { showAlert('At least one API key is required.', 'danger'); return; }

    if (form.id) {
        // Edit existing
        const idx = customProviders.findIndex(p => p.id === form.id);
        if (idx !== -1) {
            customProviders[idx] = { ...customProviders[idx], ...form };
        }
    } else {
        // Create new - generate a unique id
        const base = form.name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'provider';
        let id = 'custom_' + base;
        let n = 1;
        while (customProviders.some(p => p.id === id)) {
            id = 'custom_' + base + '_' + (++n);
        }
        form.id = id;
        customProviders.push(form);
    }

    closeCustomProviderModal();
    renderCustomProviders();
    saveSettings();
    showAlert(`Provider "${form.name}" saved successfully.`, 'success');
}

function deleteCustomProvider(providerId) {
    const p = customProviders.find(x => x.id === providerId);
    if (!p) return;
    if (!confirm(`Delete provider "${p.name}"? This cannot be undone.`)) return;

    customProviders = customProviders.filter(x => x.id !== providerId);

    // If the deleted provider was the active one, fall back to deepseek
    const llmSelect = document.getElementById('llm_service');
    if (llmSelect && llmSelect.value === providerId) {
        llmSelect.value = 'deepseek';
        currentSelectedAPI = 'deepseek';
        if (llmSelect._syncCustomSelect) llmSelect._syncCustomSelect();
    }

    renderCustomProviders();
    toggleLLMSettings();
    saveSettings();
    showAlert(`Provider "${p.name}" deleted.`, 'success');
}

async function testCustomProvider() {
    const form = readCustomProviderForm();
    const resultEl = document.getElementById('custom-provider-test-result');
    const btnText = document.getElementById('custom-provider-test-btn-text');

    if (!form.endpoint) { showAlert('API endpoint is required to test.', 'danger'); return; }
    if (!form.model) { showAlert('Model ID is required to test.', 'danger'); return; }
    if (!form.api_keys.length) { showAlert('At least one API key is required to test.', 'danger'); return; }

    if (btnText) btnText.textContent = 'Testing...';
    if (resultEl) {
        resultEl.className = 'p-3 rounded-lg text-xs font-medium bg-muted text-muted-foreground';
        resultEl.textContent = 'Connecting to provider...';
        resultEl.classList.remove('hidden');
    }

    try {
        const res = await fetch('/api/test_provider', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: form.name,
                endpoint: form.endpoint,
                model: form.model,
                api_keys: form.api_keys
            })
        });

        // Guard against non-JSON responses (e.g. 404 HTML from a stale server)
        const raw = await res.text();
        let data;
        try {
            data = JSON.parse(raw);
        } catch (parseErr) {
            throw new Error(
                res.status === 404
                    ? 'Test endpoint not found (404). Please restart the app so the new route loads.'
                    : `Server returned ${res.status} with a non-JSON response. Please restart the app.`
            );
        }

        if (resultEl) {
            if (data.success) {
                resultEl.className = 'p-3 rounded-lg text-xs font-medium bg-emerald-500/10 border border-emerald-500/30 text-emerald-500';
            } else {
                resultEl.className = 'p-3 rounded-lg text-xs font-medium bg-destructive/10 border border-destructive/30 text-destructive';
            }
            resultEl.textContent = data.message || (data.success ? 'Connection successful!' : 'Connection failed.');
            resultEl.classList.remove('hidden');
        }
    } catch (err) {
        if (resultEl) {
            resultEl.className = 'p-3 rounded-lg text-xs font-medium bg-destructive/10 border border-destructive/30 text-destructive';
            resultEl.textContent = 'Network error: ' + err.message;
            resultEl.classList.remove('hidden');
        }
    } finally {
        if (btnText) btnText.textContent = 'Test Connection';
    }
}

async function testSavedProvider(providerId) {
    const p = customProviders.find(x => x.id === providerId);
    if (!p) return;

    showAlert(`Testing "${p.name}"...`, 'success');

    try {
        const res = await fetch('/api/test_provider', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: p.name,
                endpoint: p.endpoint,
                model: p.model,
                api_keys: p.api_keys || []
            })
        });

        const raw = await res.text();
        let data;
        try {
            data = JSON.parse(raw);
        } catch (parseErr) {
            throw new Error(
                res.status === 404
                    ? 'Test endpoint not found (404). Please restart the app so the new route loads.'
                    : `Server returned ${res.status} with a non-JSON response. Please restart the app.`
            );
        }

        showAlert(data.message || (data.success ? 'Connection successful!' : 'Connection failed.'),
            data.success ? 'success' : 'danger');
    } catch (err) {
        showAlert('Network error: ' + err.message, 'danger');
    }
}

function closeModelModal() {
    const modalEl = document.getElementById('modelModal');
    if (modalEl) modalEl.classList.add('hidden');
}

function submitModelModal() {
    const inputEl = document.getElementById('modelModalInput');
    const inputVal = inputEl ? inputEl.value.trim() : '';
    if (!inputVal) {
        alert("Model name cannot be empty.");
        return;
    }

    const service = currentModelModalService;
    if (!service || !modelsState[service]) return;

    if (currentModelModalMode === 'add') {
        if (!modelsState[service].includes(inputVal)) {
            modelsState[service].push(inputVal);
        }
        renderModelDropdown(service, inputVal);
    } else if (currentModelModalMode === 'edit') {
        const oldVal = currentModelModalTargetVal;
        const idx = modelsState[service].indexOf(oldVal);
        if (idx !== -1) {
            modelsState[service][idx] = inputVal;
        } else if (!modelsState[service].includes(inputVal)) {
            modelsState[service].push(inputVal);
        }
        renderModelDropdown(service, inputVal);
    }

    closeModelModal();
    saveSettings();
    showAlert(`Model saved successfully.`, 'success');
}

function toggleLLMSettings() {
    const llmSelect = document.getElementById('llm_service');
    const service = llmSelect ? llmSelect.value : currentSelectedAPI;
    currentSelectedAPI = service;

    const configs = ['gemini', 'openai', 'deepseek', 'longcat', 'openrouter', 'groq'];
    configs.forEach(s => {
        const el = document.getElementById(s + '_settings') || document.getElementById(s + '-section');
        if (el) el.classList.toggle('hidden', s !== service);

        // Update segmented toggle buttons
        const btn = document.getElementById('toggle-' + s);
        if (btn) {
            btn.classList.toggle('active', s === service);
        }
    });

    // Custom provider section: visible when "__custom__" is selected OR a custom provider id is active
    const customSection = document.getElementById('custom_settings');
    if (customSection) {
        const isCustom = service === '__custom__' || customProviders.some(p => p.id === service);
        customSection.classList.toggle('hidden', !isCustom);
    }

    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }
}

function selectAPI(apiName) {
    currentSelectedAPI = apiName;
    const llmSelect = document.getElementById('llm_service');
    if (llmSelect) {
        llmSelect.value = apiName;
        if (llmSelect._syncCustomSelect) {
            llmSelect._syncCustomSelect();
        }
    }
    toggleLLMSettings();
}

function loadConfig() {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            // Load all AI Providers model lists, active model, keys and endpoints
            const aiServices = ['gemini', 'openai', 'deepseek', 'longcat', 'openrouter', 'groq'];
            aiServices.forEach(service => {
                // Models list
                const listKey = service + '_models_list';
                const altListKey = service + '_models';
                if (Array.isArray(config[listKey]) && config[listKey].length > 0) {
                    modelsState[service] = [...config[listKey]];
                } else if (Array.isArray(config[altListKey]) && config[altListKey].length > 0) {
                    modelsState[service] = [...config[altListKey]];
                }

                // Active model
                let activeModel = config[service + '_model'];
                if (service === 'deepseek' && config.deepseek_selected_model) {
                    activeModel = config.deepseek_selected_model;
                }

                if (activeModel && !modelsState[service].includes(activeModel)) {
                    modelsState[service].unshift(activeModel);
                }

                renderModelDropdown(service, activeModel);

                // API Keys
                const keysEl = document.getElementById(service + '_api_key') || document.getElementById(service + '-keys');
                if (keysEl) {
                    keysEl.value = (config[service + '_api_keys'] || []).join('\n');
                }

                // Endpoint
                const epEl = document.getElementById(service + '_endpoint') || document.getElementById(service + '-endpoint');
                if (epEl) {
                    let epVal = config[service + '_endpoint'];
                    if (service === 'deepseek' && config.deepseek_selected_endpoint) {
                        epVal = config.deepseek_selected_endpoint;
                    }
                    if (epVal) epEl.value = epVal;
                }
            });

            // Load OpenRouter Image keys and model
            const orImgKeys = document.getElementById('openrouter-image-keys');
            if (orImgKeys) orImgKeys.value = (config.openrouter_image_api_keys || []).join('\n');
            const googImgKeys = document.getElementById('google-image-keys');
            if (googImgKeys) googImgKeys.value = (config.google_image_api_keys || []).join('\n');
            const orImgModel = document.getElementById('openrouter-image-model');
            if (orImgModel) orImgModel.value = config.openrouter_image_model || 'black-forest-labs/flux.2-klein-4b';
            const googImgModel = document.getElementById('google-image-model');
            if (googImgModel) googImgModel.value = config.google_image_model || 'imagen-3.0-generate-001';

            // Load Image Generation config
            const imageSource = config.image_generation_source || 'bing';
            const imgRadio = document.getElementById('image-source-' + imageSource.replace('_', '-')) || document.querySelector(`input[name="image-source"][value="${imageSource}"]`);
            if (imgRadio) imgRadio.checked = true;
            toggleImageSource(imageSource);

            // Load Image Overlay config
            const overlayEl = document.getElementById('enable-image-overlay');
            if (overlayEl) overlayEl.checked = config.enable_image_overlay || false;

            // Load WordPress config
            loadWordPressSites(config);

            // Load Amazon config
            loadPartnerTags(config);

            // Load YouTube API config
            const ytEl = document.getElementById('youtube-api-key');
            if (ytEl) ytEl.value = config.youtube_api_key || '';

            // Load PA API settings
            const usePaapi = config.use_paapi || false;
            const paScrapeEl = document.getElementById('scrapeWithPA');
            const noPaScrapeEl = document.getElementById('scrapeWithoutPA');
            const paapiFields = document.getElementById('paapi-fields');
            if (usePaapi) {
                if (paScrapeEl) paScrapeEl.checked = true;
                if (paapiFields) {
                    paapiFields.style.display = 'block';
                    paapiFields.classList.remove('hidden');
                }
            } else {
                if (noPaScrapeEl) noPaScrapeEl.checked = true;
                if (paapiFields) {
                    paapiFields.style.display = 'none';
                    paapiFields.classList.add('hidden');
                }
            }
            const paAccEl = document.getElementById('pa-access-key') || document.getElementById('pa_access_key');
            if (paAccEl) paAccEl.value = config.pa_access_key || '';
            const paSecEl = document.getElementById('pa-secret-key') || document.getElementById('pa_secret_key');
            if (paSecEl) paSecEl.value = config.pa_secret_key || '';
            const paRegEl = document.getElementById('pa-region') || document.getElementById('pa_region');
            if (paRegEl) {
                paRegEl.value = config.pa_region || 'us-east-1';
                initShadcnSelect(paRegEl);
                if (paRegEl._syncCustomSelect) {
                    paRegEl._syncCustomSelect();
                }
            }

            // Load Sitemap URL
            const fullSitemapUrl = config.sitemap_url || '';
            const sitemapUrlEl = document.getElementById('sitemap-url');
            if (sitemapUrlEl) sitemapUrlEl.value = fullSitemapUrl;
            const sitemapFileEl = document.getElementById('sitemap-filename');
            if (sitemapFileEl && fullSitemapUrl) {
                try {
                    const url = new URL(fullSitemapUrl);
                    const filename = url.pathname.startsWith('/') ? url.pathname.substring(1) : url.pathname;
                    sitemapFileEl.value = filename;
                } catch (e) {
                    sitemapFileEl.value = fullSitemapUrl;
                }
            }

            // Load custom providers
            customProviders = Array.isArray(config.custom_providers) ? config.custom_providers : [];
            renderCustomProviders();

            // Set selected API and update UI
            const selectedAPI = config.selected_api || 'deepseek';
            currentSelectedAPI = selectedAPI;
            const llmSelect = document.getElementById('llm_service');
            if (llmSelect) {
                // If the saved selection is a custom provider, show the custom section
                const isCustom = customProviders.some(p => p.id === selectedAPI);
                llmSelect.value = isCustom ? '__custom__' : selectedAPI;
                initShadcnSelect(llmSelect);
                if (llmSelect._syncCustomSelect) {
                    llmSelect._syncCustomSelect();
                }
            }
            toggleLLMSettings();
        })
        .catch(err => {
            console.error(err);
            showAlert('Failed to load configuration', 'danger');
        });
}

function saveSettings() {
    const usePaapi = document.getElementById('scrapeWithPA')?.checked || false;

    const getKeys = (service) => {
        const el = document.getElementById(service + '_api_key') || document.getElementById(service + '-keys');
        return el ? el.value.split('\n').map(k => k.trim()).filter(k => k) : [];
    };
    const getModel = (service) => {
        const select = document.getElementById(service + '_model') || document.getElementById(service + '-model');
        return select ? select.value.trim() : (modelsState[service]?.[0] || '');
    };
    const getEndpoint = (service, fallback = '') => {
        const el = document.getElementById(service + '_endpoint') || document.getElementById(service + '-endpoint');
        return el ? el.value.trim() : fallback;
    };

    const llmSelect = document.getElementById('llm_service');
    if (llmSelect) currentSelectedAPI = llmSelect.value;

    // Resolve "__custom__" to the first custom provider id (or keep existing custom selection)
    let resolvedApi = currentSelectedAPI;
    if (resolvedApi === '__custom__') {
        const stillExists = customProviders.some(p => p.id === currentSelectedAPI);
        resolvedApi = stillExists ? currentSelectedAPI : (customProviders[0]?.id || 'deepseek');
    }

    const config = {
        selected_api: resolvedApi,
        custom_providers: customProviders,

        gemini_api_keys: getKeys('gemini'),
        gemini_model: getModel('gemini'),
        gemini_models_list: modelsState.gemini || [],
        gemini_endpoint: getEndpoint('gemini', 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'),

        openai_api_keys: getKeys('openai'),
        openai_model: getModel('openai'),
        openai_models_list: modelsState.openai || [],
        openai_endpoint: getEndpoint('openai', 'https://api.openai.com/v1/chat/completions'),

        deepseek_api_keys: getKeys('deepseek'),
        deepseek_model: getModel('deepseek'),
        deepseek_selected_model: getModel('deepseek'),
        deepseek_models_list: modelsState.deepseek || [],
        deepseek_models: modelsState.deepseek || [],
        deepseek_endpoint: getEndpoint('deepseek', 'https://api.deepseek.com'),
        deepseek_selected_endpoint: getEndpoint('deepseek', 'https://api.deepseek.com/v1'),

        longcat_api_keys: getKeys('longcat'),
        longcat_model: getModel('longcat'),
        longcat_models_list: modelsState.longcat || [],
        longcat_endpoint: getEndpoint('longcat', 'https://api.longcat.chat/openai/v1/chat/completions'),

        openrouter_api_keys: getKeys('openrouter'),
        openrouter_image_api_keys: (document.getElementById('openrouter-image-keys')?.value || '').split('\n').map(k => k.trim()).filter(k => k),
        openrouter_model: getModel('openrouter'),
        openrouter_image_model: document.getElementById('openrouter-image-model')?.value?.trim() || 'black-forest-labs/flux.2-klein-4b',
        openrouter_models_list: modelsState.openrouter || [],
        openrouter_endpoint: getEndpoint('openrouter', 'https://openrouter.ai/api/v1/chat/completions'),

        groq_api_keys: getKeys('groq'),
        groq_model: getModel('groq'),
        groq_models_list: modelsState.groq || [],
        groq_endpoint: getEndpoint('groq', 'https://api.groq.com/openai/v1'),

        google_image_api_keys: (document.getElementById('google-image-keys')?.value || '').split('\n').map(k => k.trim()).filter(k => k),
        google_image_model: document.getElementById('google-image-model')?.value?.trim() || 'imagen-3.0-generate-001',
        image_generation_source: document.querySelector('input[name="image-source"]:checked')?.value || 'bing',
        enable_image_overlay: document.getElementById('enable-image-overlay')?.checked || false,
        nextjs_sites: [],
        selected_nextjs_site: 0,
        partner_tags: [],
        selected_partner_tag: '',
        youtube_api_key: document.getElementById('youtube-api-key')?.value?.trim() || '',
        use_paapi: usePaapi,
        pa_access_key: document.getElementById('pa_access_key')?.value?.trim() || document.getElementById('pa-access-key')?.value?.trim() || '',
        pa_secret_key: document.getElementById('pa_secret_key')?.value?.trim() || document.getElementById('pa-secret-key')?.value?.trim() || '',
        pa_region: document.getElementById('pa_region')?.value?.trim() || document.getElementById('pa-region')?.value?.trim() || 'us-east-1',
        sitemap_url: ''
    };

    const prefix = document.getElementById('sitemap-url-prefix')?.textContent?.trim() || 'https://burrpick.com/';
    const filename = document.getElementById('sitemap-filename')?.value?.trim() || 'sitemap.xml';
    config.sitemap_url = prefix + filename.replace(/^\/+/, '');

    // Get current config to preserve Next.js sites, partner tags, and custom prompts
    fetch('/api/config')
        .then(res => res.json())
        .then(currentConfig => {
            config.nextjs_sites = currentConfig.nextjs_sites || [];
            config.selected_nextjs_site = parseInt(document.getElementById('wp-site-select')?.value) || 0;
            if (currentConfig.wp_sites) config.wp_sites = currentConfig.wp_sites;
            if (typeof currentConfig.selected_wp_site === 'number') config.selected_wp_site = currentConfig.selected_wp_site;
            config.partner_tags = currentConfig.partner_tags || [];
            config.selected_partner_tag = document.getElementById('selected-partner-tag')?.value || '';

            // Preserve all custom prompt fields so they aren't lost after saving settings
            const promptKeys = [
                'prompt_product_roundup', 'prompt_product_roundup_by_asin',
                'prompt_info_article', 'prompt_qa_article', 'prompt_howto_article',
                'prompt_comparison_article', 'prompt_buying_guide', 'prompt_buying_guide_ii',
                'prompt_product_review', 'prompt_listicle', 'prompt_listicle_by_asin'
            ];
            promptKeys.forEach(key => {
                if (currentConfig[key]) {
                    config[key] = currentConfig[key];
                }
            });

            // Preserve readability settings
            const readabilityKeys = [
                'readability_enabled', 'reading_level', 'readability_target_avg_sentence_len',
                'readability_log_score', 'readability_local_simplify', 'readability_human_tone'
            ];
            readabilityKeys.forEach(key => {
                if (currentConfig.hasOwnProperty(key)) {
                    config[key] = currentConfig[key];
                }
            });

            return fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
        })
        .then(res => res.json())
        .then(data => {
            showAlert('Settings saved successfully!', 'success');
        })
        .catch(err => {
            showAlert('Failed to save settings', 'danger');
        });
}

function setupPAAPIToggle() {
    const scrapeWithPA = document.getElementById('scrapeWithPA');
    const scrapeWithoutPA = document.getElementById('scrapeWithoutPA');
    const paapiFields = document.getElementById('paapi-fields');

    if (scrapeWithPA && scrapeWithoutPA && paapiFields) {
        scrapeWithPA.addEventListener('change', () => {
            if (scrapeWithPA.checked) {
                paapiFields.style.display = 'block';
                paapiFields.classList.remove('hidden');
                const paRegEl = document.getElementById('pa-region') || document.getElementById('pa_region');
                if (paRegEl) {
                    initShadcnSelect(paRegEl);
                    if (paRegEl._syncCustomSelect) {
                        paRegEl._syncCustomSelect();
                    }
                }
                if (typeof lucide !== 'undefined') {
                    lucide.createIcons({ root: paapiFields });
                }
            }
        });

        scrapeWithoutPA.addEventListener('change', () => {
            if (scrapeWithoutPA.checked) {
                paapiFields.style.display = 'none';
                paapiFields.classList.add('hidden');
            }
        });
    }
}

function toggleImageSource(source) {
    if (!source) {
        const checked = document.querySelector('input[name="image-source"]:checked');
        source = checked ? checked.value : 'bing';
    }
    const imgOpenRouterConfig = document.getElementById('openrouter-image-config');
    const imgGoogleConfig = document.getElementById('google-image-config');
    if (imgOpenRouterConfig) {
        imgOpenRouterConfig.classList.toggle('hidden', source !== 'openrouter');
    }
    if (imgGoogleConfig) {
        imgGoogleConfig.classList.toggle('hidden', source !== 'google');
    }
    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }
}
window.toggleImageSource = toggleImageSource;

function setupImageSourceToggle() {
    document.querySelectorAll('input[name="image-source"]').forEach(radio => {
        radio.addEventListener('change', (e) => {
            toggleImageSource(e.target.value);
        });
    });
}

// Utility functions - Toast Notification (Matching Amz_Tube_Pro)
function showAlert(message, type) {
    if (typeof showToast === 'function') {
        const isError = type === 'danger' || type === 'error';
        showToast(message, isError);
        return;
    }

    // Fallback if toast element is not yet initialized
    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
    alertDiv.style.position = 'fixed';
    alertDiv.style.bottom = '20px';
    alertDiv.style.left = '50%';
    alertDiv.style.transform = 'translateX(-50%)';
    alertDiv.style.zIndex = '9999';
    alertDiv.style.minWidth = '320px';
    alertDiv.style.padding = '12px 18px';
    alertDiv.style.backgroundColor = 'hsl(var(--card))';
    alertDiv.style.border = '1px solid hsl(var(--border))';
    alertDiv.style.borderRadius = 'var(--radius)';
    alertDiv.style.boxShadow = '0 8px 32px rgba(0, 0, 0, 0.2)';
    alertDiv.style.color = 'hsl(var(--foreground))';
    alertDiv.style.fontSize = '12px';
    alertDiv.style.fontWeight = '500';
    alertDiv.textContent = message;
    document.body.appendChild(alertDiv);

    setTimeout(() => {
        alertDiv.remove();
    }, 2000);
}

function loadWordPressSites(config) {
    // Render sites as cards
    renderWordPressSites();
}

function renderWordPressSites() {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];
            const selectedIndex = typeof config.selected_nextjs_site === 'number' ? config.selected_nextjs_site : 0;

            // Update counter badge
            const countBadge = document.getElementById('wp-sites-count-badge');
            if (countBadge) {
                countBadge.textContent = `${sites.length} ${sites.length === 1 ? 'Site' : 'Sites'}`;
            }

            // Populate the dropdown
            const siteSelect = document.getElementById('wp-site-select');
            if (siteSelect) {
                siteSelect.innerHTML = '';

                if (sites.length === 0) {
                    const option = document.createElement('option');
                    option.value = '';
                    option.textContent = 'No sites configured';
                    option.setAttribute('data-icon', 'globe');
                    option.setAttribute('data-color', 'text-muted-foreground');
                    option.disabled = true;
                    siteSelect.appendChild(option);
                } else {
                    sites.forEach((site, index) => {
                        const option = document.createElement('option');
                        option.value = index;
                        option.textContent = site.name || `Site ${index + 1}`;
                        option.setAttribute('data-icon', 'globe');
                        option.setAttribute('data-color', 'text-emerald-500');
                        if (site.url) {
                            try {
                                const parsed = new URL(site.url);
                                option.setAttribute('data-sub', parsed.hostname);
                            } catch (e) {
                                option.setAttribute('data-sub', site.url.replace(/^https?:\/\//, '').replace(/\/$/, ''));
                            }
                        }
                        if (index === selectedIndex) {
                            option.setAttribute('data-badge', 'Active');
                            option.selected = true;
                        }
                        siteSelect.appendChild(option);
                    });
                }

                siteSelect.value = sites.length > 0 ? selectedIndex : '';
                initShadcnSelect(siteSelect, {
                    searchable: sites.length > 3,
                    searchPlaceholder: 'Search Next.js site...'
                });
                if (siteSelect._syncCustomSelect) {
                    siteSelect._syncCustomSelect();
                }
            }

            // Render sites as cards
            const sitesList = document.getElementById('wp-sites-list');
            if (!sitesList) return;
            sitesList.innerHTML = '';

            // Update Sitemap URL Prefix based on selected site
            const prefixSpan = document.getElementById('sitemap-url-prefix');
            if (prefixSpan && sites.length > 0 && sites[selectedIndex]) {
                let baseUrl = sites[selectedIndex].url || '';
                if (baseUrl && !baseUrl.endsWith('/')) {
                    baseUrl += '/';
                }
                prefixSpan.textContent = baseUrl || 'https://burrpick.com/';
            } else if (prefixSpan) {
                prefixSpan.textContent = 'https://burrpick.com/';
            }

            if (sites.length === 0) {
                sitesList.innerHTML = `
                    <div class="text-center py-10 px-4 border border-border rounded-xl bg-muted/10">
                        <div class="w-12 h-12 mx-auto mb-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-500 shadow-sm">
                            <i data-lucide="globe" class="w-6 h-6"></i>
                        </div>
                        <h4 class="text-xs font-semibold text-foreground">No Next.js sites configured</h4>
                        <p class="text-[11px] text-muted-foreground mt-1 max-w-sm mx-auto">
                            Add your BurrPick Next.js site URL and Bearer API key to publish articles and upload images to Cloudflare R2.
                        </p>
                        <button type="button" onclick="openWordPressModal()" 
                                class="mt-4 shadcn-btn shadcn-btn-primary text-xs h-8 px-3.5 gap-1.5 font-medium shadow-sm inline-flex items-center">
                            <i data-lucide="plus" class="w-3.5 h-3.5"></i>
                            <span>Add Next.js Site</span>
                        </button>
                    </div>
                `;
                if (window.lucide) {
                    lucide.createIcons({ root: sitesList });
                }
                return;
            }

            sites.forEach((site, index) => {
                const isSelected = index === selectedIndex;
                const siteDiv = document.createElement('div');
                siteDiv.className = `group relative p-3.5 rounded-xl border transition-all duration-200 cursor-pointer ${isSelected
                        ? 'bg-primary/5 border-primary/50 shadow-sm ring-1 ring-primary/20'
                        : 'bg-card hover:bg-muted/40 border-border hover:border-border/80'
                    }`;

                siteDiv.onclick = () => selectWordPressSite(index);

                let displayUrl = site.url || 'No URL set';
                let hostname = displayUrl;
                try {
                    if (site.url) {
                        const parsed = new URL(site.url);
                        hostname = parsed.hostname;
                    }
                } catch (e) { }

                const hasKey = !!(site.api_key && site.api_key.trim());

                siteDiv.innerHTML = `
                    <div class="flex items-center justify-between gap-3">
                        <div class="flex items-center gap-3.5 min-w-0 flex-1">
                            <div class="w-10 h-10 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center shrink-0 transition-colors ${isSelected
                        ? 'text-emerald-500'
                        : 'text-muted-foreground group-hover:text-emerald-500'
                    }">
                                <i data-lucide="globe" class="w-5 h-5"></i>
                            </div>
                            <div class="min-w-0 flex-1 space-y-1">
                                <div class="flex items-center gap-2 flex-wrap">
                                    <span class="text-xs font-semibold text-foreground truncate">${site.name || `Site ${index + 1}`}</span>
                                    ${isSelected
                        ? '<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[9px] font-bold uppercase tracking-wider rounded-full bg-primary text-primary-foreground shrink-0"><i data-lucide="check" class="w-2.5 h-2.5"></i>Active</span>'
                        : '<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[9px] font-medium tracking-wider rounded-full bg-muted text-muted-foreground/80 shrink-0 opacity-0 group-hover:opacity-100 transition-opacity">Click to activate</span>'
                    }
                                </div>
                                <div class="flex items-center gap-2.5 flex-wrap text-muted-foreground">
                                    <a href="${site.url || '#'}" target="_blank" rel="noopener noreferrer" 
                                       onclick="event.stopPropagation();" 
                                       class="inline-flex items-center gap-1 text-[11px] font-mono text-muted-foreground hover:text-emerald-500 transition-colors truncate group/link" 
                                       title="Open ${site.url}">
                                        <i data-lucide="globe" class="w-3 h-3 text-muted-foreground/70 shrink-0"></i>
                                        <span class="truncate">${hostname}</span>
                                        <i data-lucide="external-link" class="w-2.5 h-2.5 opacity-0 group-hover/link:opacity-100 transition-opacity shrink-0"></i>
                                    </a>
                                    <span class="text-border">&bull;</span>
                                    <span class="inline-flex items-center gap-1 text-[10px] ${hasKey ? 'text-emerald-500' : 'text-amber-500'}">
                                        <i data-lucide="${hasKey ? 'key-round' : 'alert-circle'}" class="w-2.5 h-2.5"></i>
                                        <span>${hasKey ? 'API Key Configured' : 'Missing API Key'}</span>
                                    </span>
                                </div>
                            </div>
                        </div>
                        <div class="flex items-center gap-1.5 shrink-0 opacity-90 group-hover:opacity-100 transition-opacity">
                            <button type="button" onclick="event.stopPropagation(); testNextJsSiteCard(${index})" 
                                    class="shadcn-btn shadcn-btn-outline h-8 px-2.5 text-[11px] gap-1 text-foreground hover:bg-muted transition-colors" 
                                    title="Test API Connection">
                                <i data-lucide="wifi" class="w-3.5 h-3.5"></i>
                                <span class="hidden sm:inline">Test</span>
                            </button>
                            <button type="button" onclick="event.stopPropagation(); editWordPressSite(${index})" 
                                    class="shadcn-btn shadcn-btn-outline h-8 w-8 p-0 text-muted-foreground hover:text-foreground hover:bg-muted transition-colors" 
                                    title="Edit Site">
                                <i data-lucide="edit-2" class="w-3.5 h-3.5"></i>
                            </button>
                            <button type="button" onclick="event.stopPropagation(); deleteWordPressSite(${index})" 
                                    class="shadcn-btn shadcn-btn-outline h-8 w-8 p-0 text-destructive hover:bg-destructive/10 border-destructive/30 hover:border-destructive/60 transition-colors" 
                                    title="Delete Site">
                                <i data-lucide="trash-2" class="w-3.5 h-3.5"></i>
                            </button>
                        </div>
                    </div>
                `;
                sitesList.appendChild(siteDiv);
            });

            if (window.lucide) {
                lucide.createIcons({ root: sitesList });
            }
        })
        .catch(err => {
            console.error('Failed to load Next.js sites:', err);
            showAlert('Failed to load Next.js sites', 'danger');
        });
}

function testNextJsSiteCard(index) {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];
            const site = sites[index];
            if (!site || !site.url || !site.api_key) {
                showAlert('Please configure both Site URL and API Key first (click Edit).', 'warning');
                return null;
            }
            showAlert(`Testing connection to ${site.url}...`, 'info');
            return fetch('/api/test_nextjs_site', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url: site.url, api_key: site.api_key })
            });
        })
        .then(res => res ? res.json() : null)
        .then(data => {
            if (!data) return;
            if (data.success) {
                showAlert(`✅ ${data.message}`, 'success');
            } else {
                showAlert(`❌ ${data.message}`, 'danger');
            }
        })
        .catch(err => {
            showAlert('Connection test failed: ' + err.message, 'danger');
        });
}

function testNextJsModalConnection() {
    const url = document.getElementById('wp-modal-url')?.value?.trim() || '';
    const apiKey = document.getElementById('wp-modal-password')?.value?.trim() || '';
    const resultEl = document.getElementById('nextjs-site-test-result');
    const btnText = document.getElementById('nextjs-modal-test-btn-text');

    if (!url || !apiKey) {
        if (resultEl) {
            resultEl.className = 'p-3 rounded-lg text-xs font-medium border border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400';
            resultEl.textContent = 'Enter both the Site URL and Bearer API Key before testing.';
            resultEl.classList.remove('hidden');
        }
        return;
    }

    if (btnText) btnText.textContent = 'Testing...';
    if (resultEl) {
        resultEl.className = 'p-3 rounded-lg text-xs font-medium border border-border bg-muted text-muted-foreground';
        resultEl.textContent = `Connecting to ${url.replace(/\/+$/, '')}/api/v1/health ...`;
        resultEl.classList.remove('hidden');
    }

    fetch('/api/test_nextjs_site', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, api_key: apiKey })
    })
        .then(res => res.json())
        .then(data => {
            if (resultEl) {
                if (data.success) {
                    resultEl.className = 'p-3 rounded-lg text-xs font-medium border border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400';
                    resultEl.textContent = '✅ ' + data.message;
                } else {
                    resultEl.className = 'p-3 rounded-lg text-xs font-medium border border-destructive/30 bg-destructive/10 text-destructive';
                    resultEl.textContent = '❌ ' + data.message;
                }
            }
        })
        .catch(err => {
            if (resultEl) {
                resultEl.className = 'p-3 rounded-lg text-xs font-medium border border-destructive/30 bg-destructive/10 text-destructive';
                resultEl.textContent = '❌ Network error: ' + err.message;
            }
        })
        .finally(() => {
            if (btnText) btnText.textContent = 'Test Connection';
        });
}

function selectWordPressSite(index) {
    if (isNaN(index) || index < 0) return;
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            config.selected_nextjs_site = index;
            const sites = config.nextjs_sites || [];
            if (sites[index] && sites[index].url) {
                const base = sites[index].url.replace(/\/+$/, '');
                const currentFile = document.getElementById('sitemap-filename')?.value?.trim() || 'sitemap.xml';
                config.sitemap_url = `${base}/${currentFile.replace(/^\/+/, '')}`;
            }

            return fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
        })
        .then(res => res.json())
        .then(data => {
            const siteSelect = document.getElementById('wp-site-select');
            if (siteSelect) {
                siteSelect.value = index;
                if (siteSelect._syncCustomSelect) {
                    siteSelect._syncCustomSelect();
                }
            }
            renderWordPressSites();
            showAlert('Active Next.js site updated!', 'success');
        })
        .catch(err => {
            console.error('Failed to select Next.js site:', err);
            showAlert('Failed to select Next.js site', 'danger');
        });
}

function editWordPressSite(index) {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];
            if (index >= 0 && index < sites.length) {
                const site = sites[index];
                isEditingWpSite = true;
                currentEditWpSiteIndex = index;

                document.getElementById('wp-modal-title').textContent = 'Edit Next.js Site';
                document.getElementById('wp-modal-site-name').value = site.name || '';
                document.getElementById('wp-modal-url').value = site.url || '';
                const userEl = document.getElementById('wp-modal-user');
                if (userEl) userEl.value = '';
                document.getElementById('wp-modal-password').value = site.api_key || '';
                const testRes = document.getElementById('nextjs-site-test-result');
                if (testRes) testRes.classList.add('hidden');
                resetWpPasswordVisibility();

                document.getElementById('wordpressSiteModal').classList.remove('hidden');
                if (typeof lucide !== 'undefined') {
                    lucide.createIcons({ root: document.getElementById('wordpressSiteModal') });
                }
            }
        })
        .catch(err => {
            showAlert('Failed to load Next.js site data', 'danger');
        });
}

function deleteWordPressSite(index) {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];

            if (sites.length <= 1) {
                showAlert('Cannot delete the last site', 'warning');
                return;
            }

            if (index >= 0 && index < sites.length) {
                currentDeleteWpSiteIndex = index;
                const site = sites[index];
                const siteName = site.name || `Site ${index + 1}`;
                const siteUrl = site.url || '';

                const displayEl = document.getElementById('delete-wp-site-display');
                if (displayEl) displayEl.textContent = siteName;
                const urlEl = document.getElementById('delete-wp-site-url');
                if (urlEl) urlEl.textContent = siteUrl;

                const modal = document.getElementById('deleteWpSiteModal');
                if (modal) {
                    modal.classList.remove('hidden');
                    if (window.lucide) {
                        lucide.createIcons({ root: modal });
                    }
                }
            }
        })
        .catch(err => {
            console.error('Error in deleteWordPressSite:', err);
            showAlert('Failed to load site information', 'danger');
        });
}

function closeDeleteWpSiteModal() {
    const modal = document.getElementById('deleteWpSiteModal');
    if (modal) {
        modal.classList.add('hidden');
    }
    currentDeleteWpSiteIndex = -1;
}

function confirmDeleteWpSite(siteIndex) {
    const targetIndex = (typeof siteIndex === 'number' && siteIndex >= 0) ? siteIndex : currentDeleteWpSiteIndex;

    if (targetIndex < 0) {
        showAlert('No site selected for deletion', 'warning');
        return;
    }

    const confirmBtn = document.getElementById('confirmDeleteWpSiteBtn');
    const confirmBtnText = document.getElementById('confirmDeleteWpSiteBtnText');
    const originalText = confirmBtnText ? confirmBtnText.textContent : 'Delete Site';
    if (confirmBtn) confirmBtn.disabled = true;
    if (confirmBtnText) confirmBtnText.textContent = 'Deleting...';

    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];

            if (sites.length <= 1) {
                showAlert('Cannot delete the last site', 'warning');
                closeDeleteWpSiteModal();
                return;
            }

            if (targetIndex >= 0 && targetIndex < sites.length) {
                sites.splice(targetIndex, 1);
                config.nextjs_sites = sites;

                let curSelected = typeof config.selected_nextjs_site === 'number' ? config.selected_nextjs_site : 0;
                if (sites.length === 0) {
                    config.selected_nextjs_site = 0;
                } else if (curSelected >= sites.length) {
                    config.selected_nextjs_site = sites.length - 1;
                } else if (curSelected === targetIndex) {
                    config.selected_nextjs_site = Math.max(0, Math.min(targetIndex, sites.length - 1));
                }

                return fetch('/api/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(config)
                });
            } else {
                throw new Error('Invalid site selection');
            }
        })
        .then(res => {
            if (!res.ok) throw new Error('Failed to save configuration');
            return res.json();
        })
        .then(data => {
            showAlert('Next.js site deleted successfully!', 'success');
            closeDeleteWpSiteModal();
            renderWordPressSites();
        })
        .catch(err => {
            console.error('Delete error:', err);
            showAlert('Failed to delete Next.js site', 'danger');
            closeDeleteWpSiteModal();
        })
        .finally(() => {
            if (confirmBtn) confirmBtn.disabled = false;
            if (confirmBtnText) confirmBtnText.textContent = originalText;
        });
}

// Partner Tag Management Functions
let currentEditTagIndex = -1;
let currentDeleteTagIndex = -1;

// Next.js Site Management
let currentEditWpSiteIndex = -1;
let currentDeleteWpSiteIndex = -1;
let isEditingWpSite = false;

function toggleWpPasswordVisibility() {
    const pwdInput = document.getElementById('wp-modal-password');
    const eyeIcon = document.getElementById('toggle-wp-password-icon-eye');
    const eyeOffIcon = document.getElementById('toggle-wp-password-icon-eye-off');
    const btn = document.getElementById('toggle-wp-password-btn');
    if (!pwdInput) return;

    const isPassword = pwdInput.type === 'password';
    pwdInput.type = isPassword ? 'text' : 'password';

    if (eyeIcon) eyeIcon.classList.toggle('hidden', isPassword);
    if (eyeOffIcon) eyeOffIcon.classList.toggle('hidden', !isPassword);
    if (btn) btn.title = isPassword ? 'Hide API key' : 'Show API key';
}

function resetWpPasswordVisibility() {
    const pwdInput = document.getElementById('wp-modal-password');
    const eyeIcon = document.getElementById('toggle-wp-password-icon-eye');
    const eyeOffIcon = document.getElementById('toggle-wp-password-icon-eye-off');
    const btn = document.getElementById('toggle-wp-password-btn');
    if (pwdInput) pwdInput.type = 'password';
    if (eyeIcon) eyeIcon.classList.remove('hidden');
    if (eyeOffIcon) eyeOffIcon.classList.add('hidden');
    if (btn) btn.title = 'Show API key';
}

function openWordPressModal() {
    isEditingWpSite = false;
    currentEditWpSiteIndex = -1;

    document.getElementById('wp-modal-title').textContent = 'Add Next.js Site';
    document.getElementById('wp-modal-site-name').value = '';
    document.getElementById('wp-modal-url').value = 'https://burrpick.com';
    const userEl = document.getElementById('wp-modal-user');
    if (userEl) userEl.value = '';
    document.getElementById('wp-modal-password').value = '';
    const testRes = document.getElementById('nextjs-site-test-result');
    if (testRes) testRes.classList.add('hidden');
    resetWpPasswordVisibility();

    document.getElementById('wordpressSiteModal').classList.remove('hidden');
    if (typeof lucide !== 'undefined') {
        lucide.createIcons({ root: document.getElementById('wordpressSiteModal') });
    }
}

function closeWordPressModal() {
    document.getElementById('wordpressSiteModal').classList.add('hidden');
    isEditingWpSite = false;
    currentEditWpSiteIndex = -1;
    resetWpPasswordVisibility();
}

function saveWordPressSite() {
    const siteName = document.getElementById('wp-modal-site-name').value.trim();
    const siteUrl = document.getElementById('wp-modal-url').value.trim().replace(/\/+$/, '');
    const apiKey = document.getElementById('wp-modal-password').value.trim();

    if (!siteName || !siteUrl) {
        showAlert('Site name and URL are required', 'warning');
        return;
    }

    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const sites = config.nextjs_sites || [];

            if (isEditingWpSite && currentEditWpSiteIndex >= 0) {
                if (sites.some((site, index) => index !== currentEditWpSiteIndex && site.name === siteName)) {
                    showAlert('A site with this name already exists', 'warning');
                    return;
                }

                sites[currentEditWpSiteIndex] = {
                    name: siteName,
                    url: siteUrl,
                    api_key: apiKey
                };
            } else {
                if (sites.some(site => site.name === siteName)) {
                    showAlert('A site with this name already exists', 'warning');
                    return;
                }

                sites.push({
                    name: siteName,
                    url: siteUrl,
                    api_key: apiKey
                });
            }

            config.nextjs_sites = sites;
            if (typeof config.selected_nextjs_site !== 'number') {
                config.selected_nextjs_site = 0;
            }
            // Keep sitemap URL synced if active site updated
            const activeSite = sites[config.selected_nextjs_site] || sites[0];
            if (activeSite && activeSite.url && !config.sitemap_url) {
                config.sitemap_url = activeSite.url.replace(/\/+$/, '') + '/sitemap.xml';
            }

            return fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
        })
        .then(res => res ? res.json() : null)
        .then(data => {
            if (!data) return;
            showAlert(isEditingWpSite ? 'Next.js site updated successfully!' : 'Next.js site added successfully!', 'success');
            closeWordPressModal();
            renderWordPressSites();
        })
        .catch(err => {
            showAlert('Failed to save Next.js site', 'danger');
        });
}
function loadPartnerTags(config) {
    let partnerTags = config.partner_tags || [];

    // Migration: Update any tags that still have "Tag {number}" names to use ID as name
    let needsUpdate = false;
    partnerTags.forEach(tag => {
        if (tag.name && tag.name.startsWith('Tag ') && tag.name !== tag.id) {
            tag.name = tag.id;
            needsUpdate = true;
        }
    });

    // If migration was needed, save the updated config
    if (needsUpdate) {
        config.partner_tags = partnerTags;
        fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        }).then(() => {
            // Continue with rendering using migrated data
            renderPartnerTags(partnerTags, config.selected_partner_tag);
            document.getElementById('selected-partner-tag').value = config.selected_partner_tag || '';
        });
    } else {
        renderPartnerTags(partnerTags, config.selected_partner_tag);
        document.getElementById('selected-partner-tag').value = config.selected_partner_tag || '';
    }
}

function renderPartnerTags(tags, selectedTagId = '') {
    const tagsList = document.getElementById('partner-tags-list');
    const dropdown = document.getElementById('selected-partner-tag');
    if (!dropdown) return;

    // Clear existing tags
    if (tagsList) tagsList.innerHTML = '';
    dropdown.innerHTML = '';

    // Default placeholder option
    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = tags.length === 0 ? 'No partner tags configured' : 'Select active partner tag...';
    defaultOpt.setAttribute('data-icon', 'tag');
    defaultOpt.setAttribute('data-color', 'text-muted-foreground');
    dropdown.appendChild(defaultOpt);

    // Render each tag
    tags.forEach((tag, index) => {
        // Add to dropdown - show ID
        const option = document.createElement('option');
        option.value = tag.id;
        option.textContent = tag.id;
        option.setAttribute('data-icon', 'tag');
        option.setAttribute('data-color', 'text-amber-500');
        option.setAttribute('data-mono', 'true');
        if (tag.id === selectedTagId) {
            option.setAttribute('data-badge', 'Active');
            option.selected = true;
        }
        dropdown.appendChild(option);

        // Check if this tag is selected
        const isSelected = tag.id === selectedTagId;

        // Add to list - modern shadcn card design
        if (tagsList) {
            const tagDiv = document.createElement('div');
            tagDiv.className = `group relative p-2.5 rounded-lg border transition-all duration-200 cursor-pointer flex items-center justify-between ${isSelected
                    ? 'bg-primary/10 border-primary text-foreground shadow-sm'
                    : 'bg-card hover:bg-muted/50 border-border text-foreground'
                }`;

            tagDiv.onclick = () => selectPartnerTag(tag.id);

            tagDiv.innerHTML = `
                <div class="flex items-center gap-2.5 min-w-0">
                    <div class="w-7 h-7 rounded-md ${isSelected ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'} flex items-center justify-center shrink-0">
                        <i data-lucide="tag" class="w-3.5 h-3.5"></i>
                    </div>
                    <div class="flex items-center gap-2 truncate">
                        <span class="font-mono text-xs font-semibold text-foreground truncate">${tag.id}</span>
                        ${isSelected ? '<span class="px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded bg-primary text-primary-foreground shrink-0">Active</span>' : ''}
                    </div>
                </div>
                <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                    <button type="button" onclick="event.stopPropagation(); editPartnerTag(${index})" 
                            class="shadcn-btn shadcn-btn-outline h-7 w-7 p-0 text-muted-foreground hover:text-foreground" title="Edit Tag">
                        <i data-lucide="edit-2" class="w-3 h-3"></i>
                    </button>
                    <button type="button" onclick="event.stopPropagation(); deletePartnerTag(${index})" 
                            class="shadcn-btn shadcn-btn-outline h-7 w-7 p-0 text-destructive hover:bg-destructive/10 border-destructive/30" title="Delete Tag">
                        <i data-lucide="trash-2" class="w-3 h-3"></i>
                    </button>
                </div>
            `;
            tagsList.appendChild(tagDiv);
        }
    });

    if (tags.length === 0 && tagsList) {
        tagsList.innerHTML = `
            <div class="text-center py-6 text-muted-foreground border border-dashed border-border rounded-lg">
                <i data-lucide="tag" class="w-6 h-6 mx-auto mb-2 opacity-50"></i>
                <p class="text-xs font-medium">No partner tags configured</p>
                <p class="text-[11px] text-muted-foreground/80 mt-0.5">Enter a partner tag ID above and click "Add Tag"</p>
            </div>
        `;
    }

    if (window.lucide && tagsList) {
        lucide.createIcons({ root: tagsList });
    }

    dropdown.value = selectedTagId || '';
    initShadcnSelect(dropdown, {
        searchable: tags.length > 4,
        searchPlaceholder: 'Search partner tag...',
        wrapperClass: 'mb-3'
    });
    if (dropdown._syncCustomSelect) {
        dropdown._syncCustomSelect();
    }
}

function selectPartnerTag(tagId) {
    const dropdown = document.getElementById('selected-partner-tag');
    if (dropdown) {
        dropdown.value = tagId;
        if (dropdown._syncCustomSelect) {
            dropdown._syncCustomSelect();
        }
        updateSelectedPartnerTag();
    }
}

function addPartnerTag() {
    const newTagInput = document.getElementById('new-partner-tag');
    const tagId = newTagInput.value.trim();

    if (!tagId) {
        showAlert('Please enter a partner tag ID', 'warning');
        return;
    }

    // Get current config
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const partnerTags = config.partner_tags || [];

            // Check if tag already exists
            if (partnerTags.some(tag => tag.id === tagId)) {
                showAlert('This partner tag already exists', 'warning');
                return;
            }

            // Add new tag
            const tagName = tagId; // Use ID as name
            partnerTags.push({ id: tagId, name: tagName });

            // Update config
            config.partner_tags = partnerTags;
            if (!config.selected_partner_tag && partnerTags.length === 1) {
                config.selected_partner_tag = tagId;
            }

            return fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
        })
        .then(() => {
            // Fetch updated config and reload
            return fetch('/api/config');
        })
        .then(res => res.json())
        .then(data => {
            newTagInput.value = '';
            loadPartnerTags(data); // Reload tags
            showAlert('Partner tag added successfully!', 'success');
        })
        .catch(err => {
            showAlert('Failed to delete partner tag', 'danger');
        });
}

function updateSelectedPartnerTag() {
    const selectedTagId = document.getElementById('selected-partner-tag').value;

    // Get current config
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            // Update selected partner tag
            config.selected_partner_tag = selectedTagId;

            // Save config
            return fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
        })
        .then(() => {
            // Update visual state without full reload
            updatePartnerTagVisualState(selectedTagId);
            showAlert('Active partner tag updated successfully!', 'success');
        })
        .catch(err => {
            showAlert('Failed to update selected partner tag', 'danger');
        });
}

function updatePartnerTagVisualState(selectedTagId) {
    const dropdown = document.getElementById('selected-partner-tag');
    if (dropdown) {
        Array.from(dropdown.options).forEach(opt => {
            if (opt.value === selectedTagId && opt.value !== '') {
                opt.setAttribute('data-badge', 'Active');
            } else {
                opt.removeAttribute('data-badge');
            }
        });
        if (dropdown._syncCustomSelect) {
            dropdown._syncCustomSelect();
        }
    }

    const tagCards = document.querySelectorAll('#partner-tags-list > div');
    tagCards.forEach(card => {
        const tagSpan = card.querySelector('span.font-mono');
        if (!tagSpan) return;
        const isCurrent = tagSpan.textContent.trim() === selectedTagId;

        card.className = `group relative p-2.5 rounded-lg border transition-all duration-200 cursor-pointer flex items-center justify-between ${isCurrent
                ? 'bg-primary/10 border-primary text-foreground shadow-sm'
                : 'bg-card hover:bg-muted/50 border-border text-foreground'
            }`;

        const iconDiv = card.querySelector('.w-7.h-7');
        if (iconDiv) {
            iconDiv.className = `w-7 h-7 rounded-md ${isCurrent ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'} flex items-center justify-center shrink-0`;
        }

        let badge = card.querySelector('.rounded.bg-primary.text-primary-foreground');
        if (isCurrent && !badge) {
            const badgeContainer = card.querySelector('.flex.items-center.gap-2');
            if (badgeContainer) {
                const b = document.createElement('span');
                b.className = 'px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded bg-primary text-primary-foreground shrink-0';
                b.textContent = 'Active';
                badgeContainer.appendChild(b);
            }
        } else if (!isCurrent && badge) {
            badge.remove();
        }
    });

    if (window.lucide) {
        const listEl = document.getElementById('partner-tags-list');
        if (listEl) lucide.createIcons({ root: listEl });
    }
}

// Modal Functions
function closeEditPartnerTagModal() {
    document.getElementById('editPartnerTagModal').classList.add('hidden');
    currentEditTagIndex = -1;
}

function saveEditPartnerTag() {
    const newId = document.getElementById('edit-partner-tag-id').value.trim();
    if (!newId) {
        showAlert('Please enter a partner tag ID', 'warning');
        return;
    }

    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const partnerTags = config.partner_tags || [];
            if (currentEditTagIndex >= 0 && currentEditTagIndex < partnerTags.length) {
                const oldId = partnerTags[currentEditTagIndex].id;
                partnerTags[currentEditTagIndex].id = newId;
                partnerTags[currentEditTagIndex].name = newId; // Update name to match ID
                config.partner_tags = partnerTags;

                // If this was the selected tag, update the selection
                if (config.selected_partner_tag === oldId) {
                    config.selected_partner_tag = newId;
                }

                return fetch('/api/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(config)
                });
            }
        })
        .then(() => {
            // Fetch updated config and reload
            return fetch('/api/config');
        })
        .then(res => res.json())
        .then(data => {
            loadPartnerTags(data);
            closeEditPartnerTagModal();
            showAlert('Partner tag updated successfully!', 'success');
        })
        .catch(err => {
            showAlert('Failed to update partner tag', 'danger');
        });
}

function closeDeletePartnerTagModal() {
    document.getElementById('deletePartnerTagModal').classList.add('hidden');
    currentDeleteTagIndex = -1;
}

function confirmDeletePartnerTag() {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const partnerTags = config.partner_tags || [];
            if (currentDeleteTagIndex >= 0 && currentDeleteTagIndex < partnerTags.length) {
                const deletedTag = partnerTags.splice(currentDeleteTagIndex, 1)[0];
                config.partner_tags = partnerTags;

                // If deleted tag was selected, clear selection
                if (config.selected_partner_tag === deletedTag.id) {
                    config.selected_partner_tag = partnerTags.length > 0 ? partnerTags[0].id : '';
                }

                return fetch('/api/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(config)
                });
            }
        })
        .then(() => {
            // Fetch updated config and reload
            return fetch('/api/config');
        })
        .then(res => res.json())
        .then(data => {
            loadPartnerTags(data);
            closeDeletePartnerTagModal();
            showAlert('Partner tag deleted successfully!', 'success');
        })
        .catch(err => {
            showAlert('Failed to delete partner tag', 'danger');
        });
}

function editPartnerTag(index) {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const partnerTags = config.partner_tags || [];
            if (index >= 0 && index < partnerTags.length) {
                currentEditTagIndex = index;
                document.getElementById('edit-partner-tag-id').value = partnerTags[index].id;
                document.getElementById('editPartnerTagModal').classList.remove('hidden');
            }
        })
        .catch(err => {
            showAlert('Failed to load partner tag data', 'danger');
        });
}

function deletePartnerTag(index) {
    fetch('/api/config')
        .then(res => res.json())
        .then(config => {
            const partnerTags = config.partner_tags || [];
            if (index >= 0 && index < partnerTags.length) {
                currentDeleteTagIndex = index;
                document.getElementById('delete-tag-display').textContent = partnerTags[index].id;
                document.getElementById('deletePartnerTagModal').classList.remove('hidden');
            }
        })
        .catch(err => {
            showAlert('Failed to load partner tag data', 'danger');
        });
}

function getDeepSeekSelectedModel() {
    const modelSelect = document.getElementById('deepseek-model-select');
    const customModelInput = document.getElementById('deepseek-model-custom');

    if (modelSelect.value === 'custom') {
        return customModelInput.value.trim() || 'deepseek-reasoner';
    }
    return modelSelect.value;
}

function getDeepSeekSelectedEndpoint() {
    const endpointSelect = document.getElementById('deepseek-endpoint-select');
    const customEndpointInput = document.getElementById('deepseek-endpoint-custom');

    if (endpointSelect.value === 'custom') {
        return customEndpointInput.value.trim() || 'https://api.deepseek.com/v1';
    }
    return endpointSelect.value;
}

function toggleCustomDeepSeekModel() {
    const modelSelect = document.getElementById('deepseek-model-select');
    const customModelInput = document.getElementById('deepseek-model-custom');

    if (modelSelect.value === 'custom') {
        customModelInput.style.display = 'block';
        customModelInput.focus();
    } else {
        customModelInput.style.display = 'none';
    }
}

function toggleCustomDeepSeekEndpoint() {
    const endpointSelect = document.getElementById('deepseek-endpoint-select');
    const customEndpointInput = document.getElementById('deepseek-endpoint-custom');

    if (endpointSelect.value === 'custom') {
        customEndpointInput.style.display = 'block';
        customEndpointInput.focus();
    } else {
        customEndpointInput.style.display = 'none';
    }
}
