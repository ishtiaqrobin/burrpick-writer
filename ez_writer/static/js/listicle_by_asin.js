// Socket.IO connection
const socket = io();

// Global state
let isGenerating = false;
let startTime = null;

// Custom Prompt Functions
window.toggleCustomPrompt = function() {
    const container = document.getElementById('custom-prompt-container');
    if (container) container.classList.toggle('hidden');
}

window.loadCustomPrompt = function() {
    fetch('/api/config?_=' + Date.now())
        .then(r => r.json())
        .then(c => {
            const el = document.getElementById('custom-prompt');
            if (el) el.value = c.prompt_listicle_by_asin || '';
        })
        .catch(err => console.error('Error loading config:', err));
}

window.saveCustomPrompt = function() {
    const p = document.getElementById('custom-prompt').value.trim();
    const btn = event.currentTarget || event.target;
    if (!btn) return;
    const oldText = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'Saving...';
    
    fetch('/api/config?_=' + Date.now())
        .then(r => r.json())
        .then(config => {
            config.prompt_listicle_by_asin = p;
            return fetch('/api/config', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(config)
            });
        })
        .then(r => r.json())
        .then(data => {
            btn.textContent = 'Saved!';
            setTimeout(() => {
                btn.disabled = false;
                btn.textContent = oldText;
            }, 2000);
        })
        .catch(err => {
            alert('Error: ' + err.message);
            btn.disabled = false;
            btn.textContent = oldText;
        });
}

window.addEventListener('DOMContentLoaded', () => {
    window.loadCustomPrompt();
    setupScheduleToggle();
    setDefaultDate();
    setupToggle();
    setupFileUpload();
});

function setupScheduleToggle() {
    const statusSelect = document.getElementById('post-status');
    const scheduleOptions = document.querySelector('.schedule-options');
    
    if (statusSelect && scheduleOptions) {
        statusSelect.addEventListener('change', () => {
            if (statusSelect.value === 'schedule') {
                scheduleOptions.classList.remove('hidden');
                scheduleOptions.classList.add('active');
            } else {
                scheduleOptions.classList.add('hidden');
                scheduleOptions.classList.remove('active');
            }
        });
    }
}

function setDefaultDate() {
    const dateInput = document.getElementById('schedule-date');
    if (dateInput) {
        const tomorrow = new Date();
        tomorrow.setDate(tomorrow.getDate() + 1);
        dateInput.value = tomorrow.toISOString().split('T')[0];
    }
}

// Socket connection event handlers
socket.on('connect', () => {
    console.log('? Socket.IO connected');
});

socket.on('log', (data) => {
    const logContainer = document.getElementById('log-container');
    if (logContainer) {
        const logEntry = document.createElement('div');
        logEntry.className = 'py-0.5 border-b border-white/5 last:border-0';
        if (data.message.includes('?')) logEntry.className += ' text-green-400';
        else if (data.message.includes('?')) logEntry.className += ' text-red-400';
        else if (data.message.includes('??')) logEntry.className += ' text-yellow-400';
        else if (data.message.includes('??') || data.message.includes('??')) logEntry.className += ' text-pink-400 font-bold mt-2';
        else logEntry.className += ' text-gray-300';
        logEntry.textContent = data.message;
        logContainer.appendChild(logEntry);
        logContainer.scrollTop = logContainer.scrollHeight;
    }
});

socket.on('progress', (data) => {
    const progressBar = document.getElementById('progress-bar');
    const progressPercent = document.getElementById('progress-percent');
    if (progressBar) progressBar.style.width = `${data.percent}%`;
    if (progressPercent) progressPercent.textContent = `${data.percent}%`;
    const cur = document.getElementById('current-article');
    const tot = document.getElementById('total-articles');
    if (cur) cur.textContent = data.current;
    if (tot) tot.textContent = data.total;
    updateEstimatedTime(data.current, data.total);
});

socket.on('generation_complete', (data) => {
    isGenerating = false;
    updateUIState();
    if (data.success) showAlert('Generation completed successfully!', 'success');
});

function startGeneration() {
    if (isGenerating) return;
    fetch('/api/check_activation').then(r => r.json()).then(d => {
        if (!d.activated) { showActivationWarning(); return; }
        proceedWithGeneration();
    }).catch(() => showAlert('Unable to verify activation.'));
}

function proceedWithGeneration() {
    const method = document.querySelector('input[name="keywordMethod"]:checked')?.value || 'manual';
    let keywords = [];
    if (method === 'manual') keywords = document.getElementById('keywords').value.split('\n').filter(k => k.trim());
    else keywords = document.getElementById('file-keywords-text').value.split('\n').filter(k => k.trim());

    if (keywords.length === 0) { showAlert('Enter keywords!'); return; }

    const data = {
        keywords: keywords,
        post_status: document.getElementById('post-status').value,
        schedule_date: document.getElementById('schedule-date').value,
        schedule_time: document.getElementById('schedule-time').value,
        posts_per_day: parseInt(document.getElementById('posts-per-day').value) || 2,
        year: document.getElementById('article-year').value,
        include_year_in_title: document.getElementById('include-year-in-title').checked,
        show_featured_image: document.getElementById('show-featured-image')?.checked ?? true,
        delay_min: parseFloat(document.getElementById('delay-min').value) || 1.5,
        delay_max: parseFloat(document.getElementById('delay-max').value) || 3.0,
        default_category: document.getElementById('default-category').value.trim(),
        internal_linking_enabled: document.getElementById('internal-linking-toggle')?.checked ?? false
    };

    isGenerating = true;
    updateUIState();
    const lc = document.getElementById('log-container');
    if (lc) lc.innerHTML = '';
    const pc = document.getElementById('progress-card');
    if (pc) pc.classList.remove('hidden');

    fetch('/api/generate_listicle_by_asin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }).then(r => r.json()).then(d => {
        if (!d.success) { isGenerating = false; updateUIState(); showAlert(d.message); }
    });
}

function stopGeneration() {
    if (window.setStopButtonLoading) {
        window.setStopButtonLoading();
    }
    fetch('/api/stop_listicle_by_asin', { method: 'POST' }).then(() => {
        isGenerating = false;
        updateUIState();
        showAlert('Generation stopped by user.', 'info');
    }).catch(err => {
        console.error('Stop error:', err);
        isGenerating = false;
        updateUIState();
    });
}

function updateUIState() {
    if (window.setGenerationUIState) {
        window.setGenerationUIState(isGenerating);
        return;
    }
    const start = document.getElementById('start-btn') || document.getElementById('start-generation');
    const stop = document.getElementById('stop-btn') || document.getElementById('stop-generation');
    if (isGenerating) {
        if (start) { start.style.display = 'none'; start.classList.add('hidden'); }
        if (stop) { stop.style.display = 'flex'; stop.classList.remove('hidden'); stop.disabled = false; }
    } else {
        if (start) { start.style.display = 'flex'; start.classList.remove('hidden'); start.disabled = false; }
        if (stop) { stop.style.display = 'none'; stop.classList.add('hidden'); }
    }
    if (window.lucide && lucide.createIcons) lucide.createIcons();
}

function updateEstimatedTime(current, total) {
    if (current === 1) startTime = Date.now();
    if (!startTime || current <= 1) return;
    const elapsed = Date.now() - startTime;
    const perArticle = elapsed / (current - 1);
    const remaining = (total - current + 1) * perArticle;
    const min = Math.floor(remaining / 60000);
    const sec = Math.floor((remaining % 60000) / 1000);
    const est = document.getElementById('estimated-time');
    if (est) est.textContent = `Est. remaining: ${min}m ${sec}s`;
}

function showAlert(m, t = 'info') {
    if (typeof showToast === 'function') {
        showToast(m, t === 'danger' || t === 'error');
        return;
    }
    alert(m);
}

function setupToggle() {
    const manualRadio = document.getElementById('manualKeywords');
    const fileRadio = document.getElementById('fileKeywords');
    const manualSection = document.getElementById('manual-keywords-section');
    const fileSection = document.getElementById('file-keywords-section');
    if (!manualRadio || !fileRadio) return;

    function updateToggleStyles() {
        if (manualRadio.checked) {
            if (manualSection) manualSection.style.display = 'block';
            if (fileSection) fileSection.style.display = 'none';
        } else {
            if (manualSection) manualSection.style.display = 'none';
            if (fileSection) fileSection.style.display = 'block';
        }
    }

    manualRadio.addEventListener('change', updateToggleStyles);
    fileRadio.addEventListener('change', updateToggleStyles);
    updateToggleStyles();
}

function setupFileUpload() {
    const fileInput = document.getElementById('keywords-file');
    if (!fileInput) return;
    
    fileInput.addEventListener('change', (e) => {
        const file = e.target.files[0];
        if (!file) return;

        const reader = new FileReader();
        const fileExtension = file.name.split('.').pop().toLowerCase();

        if (fileExtension === 'csv' || fileExtension === 'txt') {
            reader.onload = (e) => {
                const text = e.target.result;
                processFileContent(text, file.name);
            };
            reader.readAsText(file);
        } else if (fileExtension === 'xlsx' || fileExtension === 'xls') {
            reader.onload = (e) => {
                const data = new Uint8Array(e.target.result);
                const workbook = XLSX.read(data, {type: 'array'});
                const firstSheet = workbook.Sheets[workbook.SheetNames[0]];
                const rows = XLSX.utils.sheet_to_json(firstSheet, {header: 1});
                const csv = rows.map(row => row.join(',')).join('\n');
                processFileContent(csv, file.name);
            };
            reader.readAsArrayBuffer(file);
        }
    });
}

function processFileContent(content, fileName) {
    const lines = content.split('\n').filter(line => line.trim());
    const dataLines = lines.filter(line => {
        const lower = line.toLowerCase();
        return !lower.startsWith('keyword') && !lower.startsWith('asin');
    });

    const textarea = document.getElementById('file-keywords-text');
    if (textarea) textarea.value = dataLines.join('\n');

    const fn = document.getElementById('file-name');
    if (fn) fn.textContent = fileName;
    const fc = document.getElementById('file-count');
    if (fc) fc.textContent = dataLines.length;
    const fp = document.getElementById('file-preview');
    if (fp) fp.classList.remove('hidden');
    
    showAlert(`Successfully loaded ${dataLines.length} entries from file`, 'success');
}

