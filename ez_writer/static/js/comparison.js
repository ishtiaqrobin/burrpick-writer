// Comparison Article Generator JavaScript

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
            if (el) el.value = c.prompt_comparison_article || '';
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
            config.prompt_comparison_article = p;
            return fetch('/api/config', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(config)
            });
        })
        .then(r => r.json())
        .then(data => {
            btn.textContent = 'Saved!';
            if (window.showToast) window.showToast('Custom prompt saved successfully!', 'success');
            setTimeout(() => {
                btn.disabled = false;
                btn.textContent = oldText;
            }, 2000);
        })
        .catch(err => {
            if (window.showToast) window.showToast('Error: ' + err.message, 'error');
            btn.disabled = false;
            btn.textContent = oldText;
        });
}

function setupScheduleToggle() {
    const statusSelect = document.getElementById('post-status');
    // Try both class and id selectors for better compatibility
    const scheduleOptions = document.getElementById('schedule-options-container') || document.querySelector('.schedule-options');
    const scheduleDateInput = document.getElementById('schedule-date');
    const scheduleTimeInput = document.getElementById('schedule-time');

    console.log('Setting up schedule toggle:', { statusSelect: !!statusSelect, scheduleOptions: !!scheduleOptions });

    if (!statusSelect || !scheduleOptions) return;

    const updateVisibility = () => {
        console.log('Post status changed:', statusSelect.value);
        if (statusSelect.value === 'schedule') {
            scheduleOptions.classList.remove('hidden');
            scheduleOptions.classList.add('active');
            scheduleOptions.style.display = 'block'; // Force display just in case
            if (scheduleDateInput) scheduleDateInput.required = true;
            if (scheduleTimeInput) scheduleTimeInput.required = true;
            
            // Set default date to tomorrow if not set
            if (scheduleDateInput && !scheduleDateInput.value) {
                const tomorrow = new Date();
                tomorrow.setDate(tomorrow.getDate() + 1);
                scheduleDateInput.value = tomorrow.toISOString().split('T')[0];
            }
        } else {
            scheduleOptions.classList.add('hidden');
            scheduleOptions.classList.remove('active');
            scheduleOptions.style.display = 'none'; // Force hide
            if (scheduleDateInput) scheduleDateInput.required = false;
            if (scheduleTimeInput) scheduleTimeInput.required = false;
        }
    };

    statusSelect.addEventListener('change', updateVisibility);
    updateVisibility(); // Initial call
}

window.addEventListener('DOMContentLoaded', () => {
    window.loadCustomPrompt();

    // 1. Setup schedule options toggle immediately
    setupScheduleToggle();

    // 2. DOM Elements
    const manualAsinsRadio = document.getElementById('manualAsins');
    const fileAsinsRadio = document.getElementById('fileAsins');
    const manualAsinsSection = document.getElementById('manual-asins-section');
    const fileAsinsSection = document.getElementById('file-asins-section');
    const asinPairsInput = document.getElementById('asin-pairs');
    const fileAsinsText = document.getElementById('file-asins-text');
    const fileUpload = document.getElementById('file-upload');
    const filePreview = document.getElementById('file-preview');
    const wordCountSelect = document.getElementById('word-count');
    const postStatusSelect = document.getElementById('post-status');
    const scheduleDateInput = document.getElementById('schedule-date');
    const scheduleTimeInput = document.getElementById('schedule-time');
    const postsPerDayInput = document.getElementById('posts-per-day');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    const progressSection = document.querySelector('.progress-section');
    const progressBar = document.getElementById('progress-bar');
    const progressText = document.getElementById('progress-text');
    const currentArticleSpan = document.getElementById('current-article');
    const totalArticlesSpan = document.getElementById('total-articles');
    const logsDiv = document.getElementById('logs');

    if (!startBtn) return; // Guard for pages where elements might be missing

    // Toggle between manual and file input
    if (manualAsinsRadio) {
        manualAsinsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualAsinsSection) manualAsinsSection.style.display = 'block';
                if (fileAsinsSection) fileAsinsSection.style.display = 'none';
            }
        });
    }

    if (fileAsinsRadio) {
        fileAsinsRadio.addEventListener('change', function() {
            if (this.checked) {
                if (manualAsinsSection) manualAsinsSection.style.display = 'none';
                if (fileAsinsSection) fileAsinsSection.style.display = 'block';
            }
        });
    }

    if (fileUpload) {
        fileUpload.addEventListener('change', async function(e) {
            const file = e.target.files[0];
            if (!file) return;
            try {
                const text = await file.text();
                let pairs = [];
                if (file.name.endsWith('.csv')) {
                    const lines = text.split('\n').filter(line => line.trim());
                    pairs = lines.map(line => {
                        const parts = line.split(/,|\t/).map(p => p.trim());
                        if (parts.length >= 2) {
                            return `${parts[0]}, ${parts[1]}, ${parts[2] || 'Product Comparison'}`;
                        }
                        return line.trim();
                    });
                } else {
                    if (window.showToast) window.showToast('Please copy the ASIN pairs from Excel and paste manually.', 'info');
                    return;
                }
                if (filePreview) filePreview.classList.remove('hidden');
                const fileNameEl = document.getElementById('file-name');
                const fileCountEl = document.getElementById('file-count');
                if (fileNameEl) fileNameEl.textContent = file.name;
                if (fileCountEl) fileCountEl.textContent = pairs.length;
                if (fileAsinsText) fileAsinsText.value = pairs.join('\n');
                if (window.showToast) window.showToast('File loaded successfully! ' + pairs.length + ' pairs imported.', 'success');
            } catch (error) {
                if (window.showToast) window.showToast('Error reading file: ' + error.message, 'error');
            }
        });
    }

    if (startBtn) {
        startBtn.addEventListener('click', async function(e) {
            e.preventDefault();
            if (isGenerating) return;
            try {
                const response = await fetch('/api/check_activation');
                const data = await response.json();
                if (!data.activated || data.quota_full) {
                    showActivationWarning(data);
                    return;
                }
            } catch (error) {
                if (window.showToast) window.showToast('Error checking activation: ' + error.message, 'error');
                return;
            }
            let asinPairsText = '';
            if (manualAsinsRadio && manualAsinsRadio.checked) asinPairsText = asinPairsInput.value.trim();
            else if (fileAsinsText) asinPairsText = fileAsinsText.value.trim();
            if (!asinPairsText) {
                if (window.showToast) window.showToast('Please enter at least one ASIN pair', 'error');
                return;
            }
            const asinPairs = asinPairsText.split('\n')
                .map(line => line.trim())
                .filter(line => line.includes(','))
                .map(line => {
                    const parts = line.split(',').map(p => p.trim());
                    return parts.length >= 2 ? { asin1: parts[0], asin2: parts[1], category: parts[2] || 'Product Comparison' } : null;
                })
                .filter(p => p !== null);
            if (asinPairs.length === 0) {
                if (window.showToast) window.showToast('Please enter valid ASIN pairs (ASIN1, ASIN2, Category)', 'error');
                return;
            }
            const postStatus = postStatusSelect ? postStatusSelect.value : 'draft';
            if ((postStatus === 'future' || postStatus === 'schedule') && (!scheduleDateInput || !scheduleDateInput.value)) {
                if (window.showToast) window.showToast('Please select a start date', 'error');
                return;
            }
            const formData = {
                asin_pairs: asinPairs,
                word_count: wordCountSelect ? wordCountSelect.value : '1000',
                post_status: postStatus,
                schedule_date: scheduleDateInput ? scheduleDateInput.value : '',
                schedule_time: scheduleTimeInput ? scheduleTimeInput.value : '',
                posts_per_day: postsPerDayInput ? parseInt(postsPerDayInput.value) : 2,
                delay_min: parseFloat(document.getElementById('delay-min')?.value || 1.5),
                delay_max: parseFloat(document.getElementById('delay-max')?.value || 3.0),
                default_category: document.getElementById('default-category')?.value.trim() || 'Uncategorized',
                year: document.getElementById('article-year')?.value.trim() || '2025',
                include_year_in_title: document.getElementById('include-year-in-title')?.checked ?? false,
                show_featured_image: document.getElementById('show-featured-image')?.checked ?? true,
                show_price: document.getElementById('show-price')?.checked ?? true,
                show_reviews: document.getElementById('show-reviews')?.checked ?? true,
                internal_linking_enabled: document.getElementById('internal-linking-toggle')?.checked ?? false
            };
            startBtn.disabled = true;
            try {
                const response = await fetch('/api/generate_comparison', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(formData)
                });
                const data = await response.json();
                if (data.success) {
                    isGenerating = true;
                    if (window.setGenerationUIState) {
                        window.setGenerationUIState(true);
                    } else {
                        if (startBtn) { startBtn.style.display = 'none'; startBtn.classList.add('hidden'); }
                        if (stopBtn) { stopBtn.style.display = 'flex'; stopBtn.classList.remove('hidden'); stopBtn.disabled = false; }
                    }
                    if (progressSection) progressSection.classList.remove('hidden');
                    if (logsDiv) logsDiv.innerHTML = '';
                    if (window.showToast) window.showToast('Comparison generation started!', 'success');
                } else {
                    startBtn.disabled = false;
                    if (window.showToast) window.showToast(data.message || 'Failed to start generation', 'error');
                }
            } catch (error) {
                startBtn.disabled = false;
                if (window.showToast) window.showToast('Error: ' + error.message, 'error');
            }
        });
    }

    if (stopBtn) {
        stopBtn.addEventListener('click', async function() {
            if (window.setStopButtonLoading) {
                window.setStopButtonLoading();
            }
            try {
                const response = await fetch('/api/stop_comparison', { method: 'POST' });
                const data = await response.json();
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
                if (window.showToast) window.showToast('Generation stopped', 'info');
            } catch (error) {
                isGenerating = false;
                if (window.setGenerationUIState) window.setGenerationUIState(false);
                if (window.showToast) window.showToast('Error: ' + error.message, 'error');
            }
        });
    }

    socket.on('progress', function(data) {
        if (progressBar) progressBar.style.width = data.progress + '%';
        if (progressText) progressText.textContent = data.progress + '%';
        if (currentArticleSpan) currentArticleSpan.textContent = data.current;
        if (totalArticlesSpan) totalArticlesSpan.textContent = data.total;
    });

    socket.on('log', function(data) {
        const logEntry = document.createElement('div');
        logEntry.textContent = data.message;
        if (logsDiv) {
            logsDiv.appendChild(logEntry);
            logsDiv.scrollTop = logsDiv.scrollHeight;
        }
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
        if (window.showToast) window.showToast('Comparison generation completed!', 'success');
    });
});

function showActivationWarning() {
    const modal = document.getElementById('activationWarningModal');
    if (modal) modal.classList.remove('hidden');
    else if (window.showToast) window.showToast('Please activate Ez Writer.', 'warning');
}
