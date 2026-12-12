// Buying Guide II Generator JavaScript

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
            if (el) el.value = c.prompt_buying_guide_ii || '';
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
            config.prompt_buying_guide_ii = p;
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
    const manualTopicsRadio = document.getElementById('manualTopics');
    const fileTopicsRadio = document.getElementById('fileTopics');
    const manualInput = document.getElementById('manual-input');
    const fileInput = document.getElementById('file-input');
    const postStatusSelect = document.getElementById('post-status');
    const scheduleOptions = document.querySelector('.schedule-options');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');

    // Toggle between manual and file input
    if (manualTopicsRadio) {
        manualTopicsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualInput) manualInput.classList.remove('hidden');
                if (fileInput) fileInput.classList.add('hidden');
            }
        });
    }

    if (fileTopicsRadio) {
        fileTopicsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualInput) manualInput.classList.add('hidden');
                if (fileInput) fileInput.classList.remove('hidden');
            }
        });
    }

    // Post status change handler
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

    // Socket.IO event handlers
    socket.on('log', function(data) {
        addLog(data.message);
    });

    socket.on('progress', function(data) {
        updateProgress(data.progress, data.current, data.total);
    });

    socket.on('complete', function() {
        isGenerating = false;
        if (startBtn) {
            startBtn.disabled = false;
            startBtn.style.display = 'flex';
        }
        if (stopBtn) {
            stopBtn.disabled = true;
            stopBtn.style.display = 'none';
        }
        addLog('? Generation completed!');
    });

    function addLog(message) {
        const logsDiv = document.getElementById('log-output');
        if (!logsDiv) return;
        const logEntry = document.createElement('div');
        logEntry.className = 'text-gray-400';
        logEntry.textContent = message;
        logsDiv.appendChild(logEntry);
        logsDiv.scrollTop = logsDiv.scrollHeight;
    }

    function updateProgress(progress, current, total) {
        const progressBar = document.getElementById('progress-bar');
        const progressText = document.getElementById('progress-text');
        const progressSection = document.querySelector('.progress-section');
        if (progressSection) progressSection.classList.remove('hidden');
        if (progressBar) {
            progressBar.style.width = progress + '%';
            progressBar.textContent = progress + '%';
        }
        if (progressText) progressText.textContent = `Processing ${current} of ${total} guides...`;
    }

    window.startGeneration = async function() {
        if (isGenerating) return;
        try {
            const res = await fetch('/api/check_activation');
            const data = await res.json();
            if (!data.activated || data.quota_full) {
                showActivationWarning(data);
                return;
            }
        } catch (error) {
            showToast('Activation check failed.', true);
            return;
        }

        let topicsText = '';
        if (manualTopicsRadio && manualTopicsRadio.checked) {
            topicsText = document.getElementById('topics').value.trim();
        } else {
            const fileInputEl = document.getElementById('topics-file');
            if (fileInputEl.files.length === 0) { showToast('Please select a CSV file!', true); return; }
            topicsText = await fileInputEl.files[0].text();
        }

        const keywords = topicsText.split('\n').filter(l => l.trim()).map(l => {
            const p = l.split(',').map(s => s.trim());
            return { keyword: p[0], category: p[1] || 'Buying Guide' };
        }).filter(item => item.keyword);

        if (keywords.length === 0) { showToast('No valid topics found!', true); return; }

        if (startBtn) startBtn.disabled = true;
        try {
            const response = await fetch('/api/generate_buying_guide_ii', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    keywords: keywords,
                    post_status: postStatusSelect.value,
                    schedule_date: document.getElementById('schedule-date').value,
                    schedule_time: document.getElementById('schedule-time').value,
                    posts_per_day: parseInt(document.getElementById('posts-per-day').value),
                    word_count: document.getElementById('word-count').value,
                    year: document.getElementById('article-year').value || '2025',
                    include_year_in_title: document.getElementById('include-year-in-title').checked,
                    show_featured_image: document.getElementById('show-featured-image').checked,
                    delay_min: parseFloat(document.getElementById('delay-min').value),
                    delay_max: parseFloat(document.getElementById('delay-max').value),
                    default_category: document.getElementById('default-category').value.trim(),
                    internal_linking_enabled: document.getElementById('internal-linking-toggle')?.checked ?? false,
                    images_per_post: parseInt(document.getElementById('images-per-post')?.value || 3)
                })
            });
            const data = await response.json();
            if (data.success) {
                isGenerating = true;
                if (window.setGenerationUIState) {
                    window.setGenerationUIState(true);
                } else {
                    if (stopBtn) { stopBtn.disabled = false; stopBtn.style.display = 'flex'; stopBtn.classList.remove('hidden'); }
                    if (startBtn) { startBtn.style.display = 'none'; startBtn.classList.add('hidden'); }
                }
            } else {
                if (startBtn) startBtn.disabled = false;
                showToast(data.message || 'Failed', true);
            }
        } catch (e) {
            if (startBtn) startBtn.disabled = false;
            showToast('Error: ' + (e.message || 'Network error'), true);
        }
    };

    window.stopGeneration = async function() {
        if (!isGenerating) return;
        if (window.setStopButtonLoading) {
            window.setStopButtonLoading();
        }
        try {
            const res = await fetch('/api/stop_buying_guide_ii', { method: 'POST' });
            const data = await res.json();
            isGenerating = false;
            if (window.setGenerationUIState) {
                window.setGenerationUIState(false);
            } else {
                if (startBtn) {
                    startBtn.disabled = false;
                    startBtn.style.display = 'flex';
                    startBtn.classList.remove('hidden');
                }
                if (stopBtn) {
                    stopBtn.disabled = false;
                    stopBtn.style.display = 'none';
                    stopBtn.classList.add('hidden');
                }
            }
        } catch (e) {
            isGenerating = false;
            if (window.setGenerationUIState) window.setGenerationUIState(false);
        }
    };
});
