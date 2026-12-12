/**
 * Ez Writer - Global shadcn/ui Custom Select Component
 * Provides modern interactive dropdowns with rich icons, subtitles, and badges.
 */

(function() {
    'use strict';

    function getBadgeClass(badgeText, explicitColor) {
        if (explicitColor) {
            if (explicitColor === 'amber') return 'bg-amber-500/10 text-amber-500 border border-amber-500/20';
            if (explicitColor === 'emerald') return 'bg-emerald-500/10 text-emerald-500 border border-emerald-500/20';
            if (explicitColor === 'blue') return 'bg-blue-500/10 text-blue-500 border border-blue-500/20';
            if (explicitColor === 'cyan') return 'bg-cyan-500/10 text-cyan-500 border border-cyan-500/20';
            if (explicitColor === 'purple') return 'bg-purple-500/10 text-purple-500 border border-purple-500/20';
            if (explicitColor === 'rose') return 'bg-rose-500/10 text-rose-500 border border-rose-500/20';
            if (explicitColor === 'indigo') return 'bg-indigo-500/10 text-indigo-500 border border-indigo-500/20';
        }
        if (!badgeText) return 'bg-primary/10 text-primary border border-primary/20';
        const b = badgeText.toLowerCase();
        if (b.includes('draft') || b.includes('short') || b.includes('quick') || b.includes('compact')) return 'bg-amber-500/10 text-amber-500 border border-amber-500/20';
        if (b.includes('live') || b.includes('publish') || b.includes('success') || b.includes('popular') || b.includes('deep')) return 'bg-emerald-500/10 text-emerald-500 border border-emerald-500/20';
        if (b.includes('schedule') || b.includes('queue') || b.includes('future') || b.includes('standard')) return 'bg-blue-500/10 text-blue-500 border border-blue-500/20';
        if (b.includes('recommended') || b.includes('optimal')) return 'bg-cyan-500/10 text-cyan-500 border border-cyan-500/20';
        if (b.includes('pillar') || b.includes('master') || b.includes('in-depth') || b.includes('exhaustive')) return 'bg-purple-500/10 text-purple-500 border border-purple-500/20';
        return 'bg-primary/10 text-primary border border-primary/20';
    }

    function renderSelectIcon(iconName, iconColor) {
        if (!iconName) return '';
        const color = iconColor || 'text-primary';
        if (iconName.startsWith('bi')) {
            return `<i class="${iconName} shrink-0 ${color}"></i>`;
        }
        return `<i data-lucide="${iconName}" class="w-3.5 h-3.5 shrink-0 ${color}"></i>`;
    }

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
            const selBadgeColor = selectedOpt ? selectedOpt.getAttribute('data-badge-color') : null;
            const isMono = selectedOpt && selectedOpt.getAttribute('data-mono') === 'true';

            wrapper.innerHTML = `
                <button type="button" class="shadcn-custom-select-trigger" aria-haspopup="listbox" aria-expanded="false">
                    <span class="select-label truncate text-left flex-1 flex items-center gap-2">
                        ${renderSelectIcon(selIcon, selColor)}
                        <span class="truncate font-medium ${isMono ? 'font-mono' : ''}">${selectedText}</span>
                        ${selBadge ? `<span class="px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded ${getBadgeClass(selBadge, selBadgeColor)} shrink-0">${selBadge}</span>` : ''}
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
                            const optBadgeColor = opt.getAttribute('data-badge-color');
                            const optMono = opt.getAttribute('data-mono') === 'true';
                            const optSub = opt.getAttribute('data-sub');
                            const isSelected = opt.value === selectedVal;
                            return `
                            <div class="shadcn-custom-select-item ${isSelected ? 'selected' : ''}" data-value="${opt.value}" data-label="${(opt.text + (optSub ? ' ' + optSub : '')).replace(/"/g, '&quot;')}">
                                <div class="flex items-center gap-2.5 truncate flex-1 min-w-0">
                                    ${renderSelectIcon(optIcon, optColor)}
                                    <div class="flex flex-col min-w-0 flex-1 py-0.5">
                                        <div class="flex items-center gap-2">
                                            <span class="truncate font-medium ${optMono ? 'font-mono' : ''}">${opt.text}</span>
                                            ${optBadge ? `<span class="px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider rounded ${getBadgeClass(optBadge, optBadgeColor)} shrink-0">${optBadge}</span>` : ''}
                                        </div>
                                        ${optSub ? `<span class="text-[10px] text-muted-foreground truncate leading-tight mt-0.5">${optSub}</span>` : ''}
                                    </div>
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

                    // Dispatch change event to trigger native listeners
                    selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                };
            });
        }

        render();
        selectEl._syncCustomSelect = render;
    }

    // Global listener for closing dropdowns on outside click and Escape key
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

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.shadcn-custom-select-wrapper.open').forEach(w => {
                w.classList.remove('open');
                w.querySelector('.shadcn-custom-select-trigger')?.setAttribute('aria-expanded', 'false');
                const pc = w.closest('.glass-card') || w.closest('.shadcn-card');
                if (pc) pc.style.zIndex = '';
            });
        }
    });

    // Auto-initialize matching selects on page load
    function autoInit() {
        document.querySelectorAll('select.shadcn-select, select[data-shadcn="true"], select#post-status, select#word-count').forEach(sel => {
            initShadcnSelect(sel);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', autoInit);
    } else {
        autoInit();
    }

    window.initShadcnSelect = initShadcnSelect;
})();
