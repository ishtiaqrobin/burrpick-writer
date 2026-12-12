// Product Review Generator JavaScript

// Global state
let isGenerating = false;
const socket = io();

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
            if (el) el.value = c.prompt_product_review || '';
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
            config.prompt_product_review = p;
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
            showToast('Error: ' + err.message, true);
            btn.disabled = false;
            btn.textContent = oldText;
        });
}

window.addEventListener('DOMContentLoaded', () => {
    window.loadCustomPrompt();

    // DOM Elements
    const manualProductsRadio = document.getElementById('manualProducts');
    const fileProductsRadio = document.getElementById('fileProducts');
    const manualInput = document.getElementById('manual-input');
    const fileInput = document.getElementById('file-input');
    const postStatusSelect = document.getElementById('post-status');
    const scheduleOptions = document.querySelector('.schedule-options');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    const logOutput = document.getElementById('log-output');

    if (manualProductsRadio) {
        manualProductsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualInput) manualInput.classList.remove('hidden');
                if (fileInput) fileInput.classList.add('hidden');
            }
        });
    }

    if (fileProductsRadio) {
        fileProductsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualInput) manualInput.classList.add('hidden');
                if (fileInput) fileInput.classList.remove('hidden');
            }
        });
    }

    if (postStatusSelect) {
        postStatusSelect.addEventListener('change', function() {
            if (this.value === 'schedule') {
                if (scheduleOptions) {
                    scheduleOptions.classList.remove('hidden');
                    scheduleOptions.classList.add('active');
                }
                const tomorrow = new Date();
                tomorrow.setDate(tomorrow.getDate() + 1);
                const scheduleDateInput = document.getElementById('schedule-date');
                if (scheduleDateInput) scheduleDateInput.value = tomorrow.toISOString().split('T')[0];
            } else {
                if (scheduleOptions) {
                    scheduleOptions.classList.add('hidden');
                    scheduleOptions.classList.remove('active');
                }
            }
        });
    }

    socket.on('log', function(data) {
        if (logOutput) {
            const entry = document.createElement('div');
            entry.textContent = data.message;
            logOutput.appendChild(entry);
            logOutput.scrollTop = logOutput.scrollHeight;
        }
    });

    socket.on('progress', function(data) {
        const pb = document.getElementById('progress-bar');
        const pt = document.getElementById('progress-text');
        if (pb) pb.style.width = data.progress + '%';
        if (pt) pt.textContent = `Generating ${data.current} of ${data.total}...`;
    });

    socket.on('complete', function() {
        isGenerating = false;
        if (window.setGenerationUIState) {
            window.setGenerationUIState(false);
        } else {
            if (startBtn) {
                startBtn.style.display = 'flex';
                startBtn.classList.remove('hidden');
                startBtn.disabled = false;
            }
            if (stopBtn) {
                stopBtn.style.display = 'none';
                stopBtn.classList.add('hidden');
            }
        }
    });
});

async function startGeneration() {
    try {
        const res = await fetch('/api/check_activation');
        const data = await res.json();
        if (!data.activated) { showActivationWarning(); return; }
    } catch (e) { return; }

    const productsText = document.getElementById('products').value.trim();
    if (!productsText) { showToast('Please enter ASINs!', true); return; }

    const lines = productsText.split('\n').filter(l => l.trim());
    const asinsData = lines.map(l => {
        const p = l.split(',').map(s => s.trim());
        return { asin: p[0], category: p[1] || '' };
    }).filter(i => i.asin);

    if (asinsData.length === 0) return;

    const startBtn = document.getElementById('start-btn');
    if (startBtn) startBtn.disabled = true;

    fetch('/api/generate_review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            asins_data: asinsData,
            post_status: document.getElementById('post-status').value,
            schedule_date: document.getElementById('schedule-date').value,
            schedule_time: document.getElementById('schedule-time').value,
            posts_per_day: parseInt(document.getElementById('posts-per-day').value),
            word_count: document.getElementById('word-count').value,
            year: document.getElementById('article-year').value,
            include_year_in_title: document.getElementById('include-year-in-title').checked,
            show_featured_image: document.getElementById('show-featured-image').checked,
            delay_min: parseFloat(document.getElementById('delay-min').value),
            delay_max: parseFloat(document.getElementById('delay-max').value),
            default_category: document.getElementById('default-category').value.trim(),
            internal_linking_enabled: document.getElementById('internal-linking-toggle')?.checked ?? false
        })
    }).then(r => r.json()).then(d => {
        if (d.success) {
            isGenerating = true;
            if (window.setGenerationUIState) {
                window.setGenerationUIState(true);
            } else {
                if (startBtn) { startBtn.style.display = 'none'; startBtn.classList.add('hidden'); }
                const stopBtn = document.getElementById('stop-btn');
                if (stopBtn) { stopBtn.style.display = 'flex'; stopBtn.classList.remove('hidden'); stopBtn.disabled = false; }
            }
        } else {
            if (startBtn) startBtn.disabled = false;
            showToast(d.message || 'Generation failed', true);
        }
    }).catch((err) => {
        if (startBtn) startBtn.disabled = false;
        showToast('Error starting generation: ' + (err.message || 'Network error'), true);
    });
}

function stopGeneration() {
    if (window.setStopButtonLoading) {
        window.setStopButtonLoading();
    }
    fetch('/api/stop_review', { method: 'POST' }).then(() => {
        isGenerating = false;
        if (window.setGenerationUIState) {
            window.setGenerationUIState(false);
        } else {
            const startBtn = document.getElementById('start-btn');
            if (startBtn) {
                startBtn.style.display = 'flex';
                startBtn.classList.remove('hidden');
                startBtn.disabled = false;
            }
            const stopBtn = document.getElementById('stop-btn');
            if (stopBtn) {
                stopBtn.style.display = 'none';
                stopBtn.classList.add('hidden');
            }
        }
    }).catch(err => {
        console.error('Stop error:', err);
        isGenerating = false;
        if (window.setGenerationUIState) window.setGenerationUIState(false);
    });
}
