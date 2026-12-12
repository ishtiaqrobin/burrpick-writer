// History Page JavaScript - Ez Writer (Modern Shadcn UI Redesign)

let currentPage = 1;
let totalPages = 1;
let perPage = 30;
let allCurrentPosts = [];

window.addEventListener('DOMContentLoaded', () => {
    loadHistory();
    setupHistorySearch();
    setupModalKeyListeners();
});

function loadHistory(page = 1) {
    currentPage = page;
    const url = `/api/history?page=${page}&per_page=${perPage}`;

    const tbody = document.getElementById('history-table');
    const badge = document.getElementById('history-total-badge');

    if (badge) badge.textContent = 'Loading...';

    fetch(url)
        .then(res => {
            if (!res.ok) throw new Error('Network error');
            return res.json();
        })
        .then(data => {
            const paginationContainer = document.getElementById('pagination-container');
            const total = data.pagination ? data.pagination.total : (data.posts ? data.posts.length : 0);

            if (badge) {
                badge.textContent = `${total} ${total === 1 ? 'Article' : 'Articles'}`;
            }

            allCurrentPosts = data.posts || [];
            totalPages = (data.pagination && data.pagination.total_pages) ? data.pagination.total_pages : 1;

            const searchInput = document.getElementById('history-search');
            const currentQuery = searchInput ? searchInput.value.trim().toLowerCase() : '';

            if (currentQuery) {
                filterAndRenderPosts(currentQuery);
            } else {
                renderPostsTable(allCurrentPosts);
            }

            if (data.pagination) {
                renderPagination(data.pagination);
            } else if (paginationContainer) {
                paginationContainer.innerHTML = '';
            }
        })
        .catch(err => {
            console.error('Error loading history:', err);
            if (badge) badge.textContent = 'Error';
            if (tbody) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="6" class="px-6 py-12 text-center">
                            <div class="flex flex-col items-center gap-3">
                                <div class="h-10 w-10 rounded-xl bg-destructive/10 text-destructive border border-destructive/20 flex items-center justify-center">
                                    <i data-lucide="alert-triangle" class="w-5 h-5"></i>
                                </div>
                                <div class="space-y-1">
                                    <p class="font-semibold text-foreground text-xs">Failed to load history</p>
                                    <p class="text-[11px] text-muted-foreground">Could not connect to the database or network error.</p>
                                </div>
                                <button onclick="loadHistory(currentPage)" class="shadcn-btn shadcn-btn-outline text-xs h-8 px-3 gap-1.5 mt-1">
                                    <i data-lucide="rotate-cw" class="w-3.5 h-3.5"></i>
                                    <span>Retry</span>
                                </button>
                            </div>
                        </td>
                    </tr>
                `;
                if (window.lucide) lucide.createIcons({ root: tbody });
            }
        });
}

function renderPostsTable(posts, searchQuery = '') {
    const tbody = document.getElementById('history-table');
    if (!tbody) return;

    if (!posts || posts.length === 0) {
        if (searchQuery) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" class="px-6 py-12 text-center text-muted-foreground">
                        <div class="flex flex-col items-center gap-2 max-w-sm mx-auto">
                            <div class="h-10 w-10 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
                                <i data-lucide="search-x" class="w-5 h-5"></i>
                            </div>
                            <p class="font-medium text-foreground text-xs">No matching articles found</p>
                            <p class="text-[11px] text-muted-foreground">No posts matched "${escapeHtml(searchQuery)}". Try searching another term.</p>
                            <button onclick="clearSearchFilter()" class="shadcn-btn shadcn-btn-outline text-xs h-7 px-2.5 mt-1">
                                Clear Search
                            </button>
                        </div>
                    </td>
                </tr>
            `;
        } else {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" class="px-6 py-16 text-center">
                        <div class="flex flex-col items-center justify-center max-w-sm mx-auto text-center space-y-3">
                            <div class="h-12 w-12 rounded-2xl bg-muted/80 text-muted-foreground border border-border flex items-center justify-center shadow-inner">
                                <i data-lucide="inbox" class="w-6 h-6"></i>
                            </div>
                            <div class="space-y-1">
                                <h4 class="text-sm font-semibold text-foreground">No Articles Recorded Yet</h4>
                                <p class="text-xs text-muted-foreground leading-relaxed">
                                    Once you generate articles and post them to WordPress, your full history log will be tracked here.
                                </p>
                            </div>
                            <a href="/" class="shadcn-btn shadcn-btn-outline text-xs h-8 px-3 gap-1.5 font-medium mt-1">
                                <i data-lucide="plus" class="w-3.5 h-3.5"></i>
                                <span>Generate New Article</span>
                            </a>
                        </div>
                    </td>
                </tr>
            `;
        }
        if (window.lucide) lucide.createIcons({ root: tbody });
        return;
    }

    tbody.innerHTML = posts.map(post => {
        const type = post.type || 'Product Roundup';
        const title = post.title || post.keyword || 'Untitled Article';
        const keyword = post.keyword || post.asin_pair || post.asin || 'N/A';
        const category = post.categories || post.category || '';
        const postUrl = post.url || post.link || '';
        const status = post.status || 'publish';
        const dateStr = post.date || 'N/A';

        return `
            <tr class="hover:bg-muted/40 transition-colors border-b border-border/60">
                <!-- Title & Category -->
                <td class="px-5 py-3.5 max-w-xs md:max-w-md">
                    <div class="flex flex-col min-w-0">
                        ${postUrl ? `
                            <a href="${escapeHtml(postUrl)}" target="_blank" rel="noopener noreferrer"
                               class="font-medium text-foreground hover:text-primary transition-colors truncate block text-xs"
                               title="${escapeHtml(title)}">
                                ${escapeHtml(title)}
                            </a>
                        ` : `
                            <span class="font-medium text-foreground truncate block text-xs" title="${escapeHtml(title)}">
                                ${escapeHtml(title)}
                            </span>
                        `}
                        ${category ? `
                            <span class="text-[10px] text-muted-foreground truncate mt-0.5 flex items-center gap-1">
                                <i data-lucide="folder" class="w-2.5 h-2.5 shrink-0 opacity-70"></i>
                                <span>${escapeHtml(category)}</span>
                            </span>
                        ` : ''}
                    </div>
                </td>

                <!-- Keyword / Target -->
                <td class="px-5 py-3.5 whitespace-nowrap">
                    <code class="font-mono text-[11px] px-2 py-0.5 rounded bg-muted text-foreground/80 border border-border/70 max-w-[170px] truncate block" 
                          title="${escapeHtml(keyword)}">
                        ${escapeHtml(keyword)}
                    </code>
                </td>

                <!-- Module Type -->
                <td class="px-5 py-3.5 text-center whitespace-nowrap">
                    ${getModuleBadge(type, post)}
                </td>

                <!-- Status -->
                <td class="px-5 py-3.5 text-center whitespace-nowrap">
                    ${getStatusBadge(status)}
                </td>

                <!-- Date -->
                <td class="px-5 py-3.5 whitespace-nowrap">
                    ${formatDate(dateStr)}
                </td>

                <!-- Actions -->
                <td class="px-5 py-3.5 text-right whitespace-nowrap">
                    ${getActionButtons(postUrl, title)}
                </td>
            </tr>
        `;
    }).join('');

    if (window.lucide) {
        lucide.createIcons({ root: tbody });
    }
}

function getModuleBadge(type, post) {
    const t = (type || '').toLowerCase();
    if (t.includes('roundup')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-blue-500/10 text-blue-500 border border-blue-500/20">
            <i data-lucide="shopping-bag" class="w-3 h-3 shrink-0"></i>
            <span>Roundup</span>
            ${post.products ? `<span class="px-1 py-0.2 rounded bg-blue-500/20 text-[10px] font-mono ml-0.5">${post.products}</span>` : ''}
        </span>`;
    }
    if (t.includes('info')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-purple-500/10 text-purple-500 border border-purple-500/20">
            <i data-lucide="book-open" class="w-3 h-3 shrink-0"></i>
            <span>Info</span>
        </span>`;
    }
    if (t.includes('comparison') || t.includes('vs')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-amber-500/10 text-amber-500 border border-amber-500/20">
            <i data-lucide="arrow-left-right" class="w-3 h-3 shrink-0"></i>
            <span>Compare</span>
        </span>`;
    }
    if (t.includes('qa') || t.includes('q&a')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-cyan-500/10 text-cyan-500 border border-cyan-500/20">
            <i data-lucide="help-circle" class="w-3 h-3 shrink-0"></i>
            <span>Q&A</span>
        </span>`;
    }
    if (t.includes('guide')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
            <i data-lucide="compass" class="w-3 h-3 shrink-0"></i>
            <span>Buying Guide</span>
        </span>`;
    }
    if (t.includes('review')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-rose-500/10 text-rose-500 border border-rose-500/20">
            <i data-lucide="star" class="w-3 h-3 shrink-0"></i>
            <span>Review</span>
        </span>`;
    }
    if (t.includes('listicle')) {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-indigo-500/10 text-indigo-500 border border-indigo-500/20">
            <i data-lucide="list-ordered" class="w-3 h-3 shrink-0"></i>
            <span>Listicle</span>
        </span>`;
    }
    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-semibold rounded bg-primary/10 text-primary border border-primary/20">
        <i data-lucide="file-text" class="w-3 h-3 shrink-0"></i>
        <span>${escapeHtml(type || 'Article')}</span>
    </span>`;
}

function getStatusBadge(status) {
    const s = (status || 'publish').toLowerCase();
    if (s === 'publish' || s === 'published' || s === 'live') {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider rounded bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
            <i data-lucide="send" class="w-2.5 h-2.5 shrink-0"></i>
            <span>Live</span>
        </span>`;
    }
    if (s === 'schedule' || s === 'scheduled' || s === 'future') {
        return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider rounded bg-blue-500/10 text-blue-500 border border-blue-500/20">
            <i data-lucide="calendar-check" class="w-2.5 h-2.5 shrink-0"></i>
            <span>Schedule</span>
        </span>`;
    }
    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider rounded bg-amber-500/10 text-amber-500 border border-amber-500/20">
        <i data-lucide="edit-3" class="w-2.5 h-2.5 shrink-0"></i>
        <span>Draft</span>
    </span>`;
}

function formatDate(dateStr) {
    if (!dateStr || dateStr === 'N/A') return '<span class="text-muted-foreground text-[11px]">N/A</span>';
    return `<div class="flex items-center gap-1.5 text-xs text-muted-foreground">
        <i data-lucide="calendar" class="w-3 h-3 text-muted-foreground/70 shrink-0"></i>
        <span>${escapeHtml(dateStr)}</span>
    </div>`;
}

function getActionButtons(postUrl, title) {
    if (!postUrl || postUrl === '#') {
        return `<span class="text-xs text-muted-foreground/60 italic">No URL</span>`;
    }
    return `
    <div class="inline-flex items-center gap-1.5">
        <button type="button" onclick="copyLink('${escapeHtml(postUrl)}')" 
                title="Copy article link"
                class="shadcn-btn shadcn-btn-outline h-7 w-7 p-0 text-muted-foreground hover:text-foreground">
            <i data-lucide="copy" class="w-3 h-3"></i>
        </button>
        <a href="${escapeHtml(postUrl)}" target="_blank" rel="noopener noreferrer"
           title="Open article in new tab"
           class="shadcn-btn shadcn-btn-outline text-xs h-7 px-2.5 gap-1.5 font-medium hover:bg-primary hover:text-primary-foreground hover:border-primary transition-all">
            <span>View</span>
            <i data-lucide="external-link" class="w-3 h-3"></i>
        </a>
    </div>
    `;
}

function renderPagination(pagination) {
    const container = document.getElementById('pagination-container');
    if (!container) return;

    const { page, total_pages, total, has_prev, has_next } = pagination;

    if (total_pages <= 1) {
        container.innerHTML = total > 0 ? `
            <div class="flex items-center justify-between px-5 py-3 text-xs text-muted-foreground">
                <span>Showing all ${total} ${total === 1 ? 'article' : 'articles'}</span>
                <span class="text-[11px]">Page 1 of 1</span>
            </div>
        ` : '';
        return;
    }

    const startItem = ((page - 1) * perPage) + 1;
    const endItem = Math.min(page * perPage, total);

    let paginationHtml = `
        <div class="flex flex-col sm:flex-row items-center justify-between px-5 py-3.5 gap-3 bg-muted/10">
            <div class="text-xs text-muted-foreground">
                Showing <span class="font-medium text-foreground">${startItem}</span> to <span class="font-medium text-foreground">${endItem}</span> of <span class="font-medium text-foreground">${total}</span> articles
            </div>
            <div class="flex items-center gap-1.5">
    `;

    // Previous button
    if (has_prev) {
        paginationHtml += `
            <button onclick="loadHistory(${page - 1})"
                    class="shadcn-btn shadcn-btn-outline text-xs h-8 px-2.5 gap-1 font-medium">
                <i data-lucide="chevron-left" class="w-3.5 h-3.5"></i>
                <span class="hidden sm:inline">Prev</span>
            </button>
        `;
    } else {
        paginationHtml += `
            <button disabled class="shadcn-btn shadcn-btn-outline text-xs h-8 px-2.5 gap-1 opacity-50 cursor-not-allowed">
                <i data-lucide="chevron-left" class="w-3.5 h-3.5"></i>
                <span class="hidden sm:inline">Prev</span>
            </button>
        `;
    }

    // Page range logic
    const startPage = Math.max(1, page - 2);
    const endPage = Math.min(total_pages, page + 2);

    if (startPage > 1) {
        paginationHtml += `<button onclick="loadHistory(1)" class="shadcn-btn shadcn-btn-outline text-xs h-8 w-8 p-0">1</button>`;
        if (startPage > 2) {
            paginationHtml += `<span class="px-1 text-muted-foreground text-xs">...</span>`;
        }
    }

    for (let i = startPage; i <= endPage; i++) {
        if (i === page) {
            paginationHtml += `<button class="shadcn-btn shadcn-btn-primary text-xs h-8 w-8 p-0 font-semibold shadow-sm">${i}</button>`;
        } else {
            paginationHtml += `<button onclick="loadHistory(${i})" class="shadcn-btn shadcn-btn-outline text-xs h-8 w-8 p-0">${i}</button>`;
        }
    }

    if (endPage < total_pages) {
        if (endPage < total_pages - 1) {
            paginationHtml += `<span class="px-1 text-muted-foreground text-xs">...</span>`;
        }
        paginationHtml += `<button onclick="loadHistory(${total_pages})" class="shadcn-btn shadcn-btn-outline text-xs h-8 w-8 p-0">${total_pages}</button>`;
    }

    // Next button
    if (has_next) {
        paginationHtml += `
            <button onclick="loadHistory(${page + 1})"
                    class="shadcn-btn shadcn-btn-outline text-xs h-8 px-2.5 gap-1 font-medium">
                <span class="hidden sm:inline">Next</span>
                <i data-lucide="chevron-right" class="w-3.5 h-3.5"></i>
            </button>
        `;
    } else {
        paginationHtml += `
            <button disabled class="shadcn-btn shadcn-btn-outline text-xs h-8 px-2.5 gap-1 opacity-50 cursor-not-allowed">
                <span class="hidden sm:inline">Next</span>
                <i data-lucide="chevron-right" class="w-3.5 h-3.5"></i>
            </button>
        `;
    }

    paginationHtml += `
            </div>
        </div>
    `;

    container.innerHTML = paginationHtml;
    if (window.lucide) {
        lucide.createIcons({ root: container });
    }
}

// ==========================================
// Search & Filter
// ==========================================
function setupHistorySearch() {
    const searchInput = document.getElementById('history-search');
    if (!searchInput) return;

    searchInput.addEventListener('input', (e) => {
        const query = e.target.value.trim().toLowerCase();
        filterAndRenderPosts(query);
    });
}

function filterAndRenderPosts(query) {
    if (!query) {
        renderPostsTable(allCurrentPosts);
        return;
    }
    const filtered = allCurrentPosts.filter(p => {
        const title = (p.title || p.keyword || '').toLowerCase();
        const keyword = (p.keyword || p.asin_pair || p.asin || '').toLowerCase();
        const type = (p.type || '').toLowerCase();
        const category = (p.categories || p.category || '').toLowerCase();
        const status = (p.status || '').toLowerCase();
        return title.includes(query) || keyword.includes(query) || type.includes(query) || category.includes(query) || status.includes(query);
    });
    renderPostsTable(filtered, query);
}

function clearSearchFilter() {
    const searchInput = document.getElementById('history-search');
    if (searchInput) {
        searchInput.value = '';
        renderPostsTable(allCurrentPosts);
    }
}

// ==========================================
// Modal Operations (Clear History Confirmation)
// ==========================================
function openClearHistoryModal() {
    const modal = document.getElementById('clearHistoryModal');
    if (!modal) return;
    modal.classList.remove('hidden');
    if (window.lucide) {
        lucide.createIcons({ root: modal });
    }
}

function closeClearHistoryModal() {
    const modal = document.getElementById('clearHistoryModal');
    if (!modal) return;
    modal.classList.add('hidden');
}

function confirmClearHistory() {
    const btn = document.getElementById('confirmClearHistoryBtn');
    const btnText = document.getElementById('confirmClearHistoryBtnText');
    const originalText = btnText ? btnText.textContent : 'Clear History';

    if (btn) btn.disabled = true;
    if (btnText) btnText.textContent = 'Clearing...';

    fetch('/api/history', {
        method: 'DELETE'
    })
    .then(res => res.json())
    .then(data => {
        closeClearHistoryModal();
        if (data.success) {
            showAlert('All post generation history cleared successfully!', 'success');
            loadHistory(1);
        } else {
            showAlert(data.message || 'Failed to clear history', 'danger');
        }
    })
    .catch(err => {
        closeClearHistoryModal();
        showAlert('Failed to clear history. Network error.', 'danger');
    })
    .finally(() => {
        if (btn) btn.disabled = false;
        if (btnText) btnText.textContent = originalText;
    });
}

function setupModalKeyListeners() {
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeClearHistoryModal();
        }
    });
}

// ==========================================
// Copy Link Helper
// ==========================================
function copyLink(url) {
    if (!url) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url)
            .then(() => showAlert('Article URL copied to clipboard!', 'success'))
            .catch(() => fallbackCopy(url));
    } else {
        fallbackCopy(url);
    }
}

function fallbackCopy(text) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try {
        document.execCommand('copy');
        showAlert('Article URL copied to clipboard!', 'success');
    } catch (e) {
        showAlert('Unable to copy URL', 'danger');
    }
    document.body.removeChild(ta);
}

// ==========================================
// Toast / Alert Notification (Amz_Tube_Pro style)
// ==========================================
function showAlert(message, type) {
    if (typeof showToast === 'function') {
        const isError = type === 'danger' || type === 'error';
        showToast(message, isError);
        return;
    }
    const isError = type === 'danger' || type === 'error';
    const alertDiv = document.createElement('div');
    alertDiv.className = `fixed top-20 right-4 px-4 py-3 rounded-lg shadow-xl z-50 flex items-center gap-2.5 text-xs font-semibold border ${
        isError ? 'bg-destructive/10 text-destructive border-destructive/20' : 'bg-emerald-500/10 text-emerald-500 border-emerald-500/20'
    }`;
    alertDiv.innerHTML = `
        <i data-lucide="${isError ? 'alert-circle' : 'check-circle-2'}" class="w-4 h-4 shrink-0"></i>
        <span>${escapeHtml(message)}</span>
    `;
    document.body.appendChild(alertDiv);
    if (window.lucide) lucide.createIcons({ root: alertDiv });
    setTimeout(() => alertDiv.remove(), 3500);
}

function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    const map = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;'
    };
    return String(text).replace(/[&<>"']/g, m => map[m]);
}
