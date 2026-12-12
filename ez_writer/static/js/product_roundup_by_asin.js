// Socket.IO connection
const socket = io();

// Global state
let isGenerating = false;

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
            if (el) el.value = c.prompt_product_roundup_by_asin || '';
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
            config.prompt_product_roundup_by_asin = p;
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
    
    // Setup schedule options toggle first
    setupScheduleToggle();
    
    setDefaultDate();
    setupKeywordMethodToggle();
    setupFileUpload();
});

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
    const logOutput = document.getElementById('log-output');
    if (logOutput) {
        const logEntry = document.createElement('div');
        logEntry.className = 'py-0.5 border-b border-white/5 last:border-0';
        
        const msg = data.message || '';
        // Colorize logs based on content
        if (msg.includes('✅') || msg.includes('✓') || msg.toLowerCase().includes('complete') || msg.toLowerCase().includes('posted')) {
            logEntry.className += ' text-green-400';
        } else if (msg.includes('❌') || msg.includes('Error') || msg.includes('failed')) {
            logEntry.className += ' text-red-400';
        } else if (msg.includes('⚠️') || msg.includes('Warning') || msg.includes('⏹')) {
            logEntry.className += ' text-yellow-400';
        } else if (msg.includes('🚀') || msg.includes('📝') || msg.includes('📦') || msg.includes('⏳') || msg.includes('Article')) {
            logEntry.className += ' text-blue-400 font-semibold mt-1';
        } else {
            logEntry.className += ' text-gray-300';
        }
        
        logEntry.textContent = msg;
        logOutput.appendChild(logEntry);
        logOutput.scrollTop = logOutput.scrollHeight;
    }
});

socket.on('progress', (data) => {
    const progressBar = document.getElementById('progress-bar');
    const progressPercent = document.getElementById('progress-percent');
    const progressText = document.getElementById('progress-text');
    const articleCountDisplay = document.getElementById('articleCountDisplay') || document.getElementById('videoCountDisplay');

    if (progressBar && data.percent !== undefined) {
        progressBar.style.width = `${data.percent}%`;
    }
    if (progressPercent && data.percent !== undefined) {
        progressPercent.textContent = `${data.percent}%`;
    }
    if (progressText) {
        progressText.textContent = data.status || `Processing article ${data.current} of ${data.total}...`;
    }
    if (articleCountDisplay && data.total) {
        articleCountDisplay.textContent = `${data.current || 0}/${data.total}`;
    }
});

socket.on('generation_complete', (data) => {
    isGenerating = false;
    updateUIState();
    if (data && data.stopped) {
        showAlert('Generation stopped by user.', 'info');
        const progressText = document.getElementById('progress-text');
        if (progressText) progressText.textContent = 'Stopped by user';
    } else if (data && data.success) {
        showAlert('Generation completed successfully!', 'success');
        const progressText = document.getElementById('progress-text');
        if (progressText) progressText.textContent = 'Completed';
    }
});

function setupScheduleToggle() {
    const statusSelect = document.getElementById('post-status');
    const scheduleOptions = document.querySelector('.schedule-options');
    const scheduleDateInput = document.getElementById('schedule-date');
    const scheduleTimeInput = document.getElementById('schedule-time');

    if (!statusSelect || !scheduleOptions) return;

    const updateVisibility = () => {
        if (statusSelect.value === 'schedule') {
            scheduleOptions.classList.remove('hidden');
            scheduleOptions.classList.add('active');
            if (scheduleDateInput) scheduleDateInput.required = true;
            if (scheduleTimeInput) scheduleTimeInput.required = true;
        } else {
            scheduleOptions.classList.add('hidden');
            scheduleOptions.classList.remove('active');
            if (scheduleDateInput) scheduleDateInput.required = false;
            if (scheduleTimeInput) scheduleTimeInput.required = false;
        }
    };

    statusSelect.addEventListener('change', updateVisibility);
    updateVisibility(); // Initial call
}

function setupKeywordMethodToggle() {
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
    updateToggleStyles(); // Initial call
}

function setupFileUpload() {
    const fileInput = document.getElementById('keywords-file');
    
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
                
                // Convert to array of arrays to handle columns properly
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
    textarea.value = dataLines.join('\n');

    document.getElementById('file-name').textContent = fileName;
    document.getElementById('file-count').textContent = dataLines.length;
    document.getElementById('file-preview').classList.remove('hidden');
    
    showAlert(`Successfully loaded ${dataLines.length} entries from file`, 'success');
}

function startGeneration() {
    // Check activation first
    fetch('/api/check_activation')
        .then(res => res.json())
        .then(activationData => {
            if (!activationData.activated || activationData.quota_full) {
                showActivationWarning(activationData);
                return;
            }
            
            // Proceed with generation logic
            proceedWithGeneration();
        })
        .catch(err => {
            showAlert('Unable to verify activation. Please try again.', 'danger');
        });
}

function proceedWithGeneration() {
    const keywordMethod = document.querySelector('input[name="keywordMethod"]:checked').value;
    let keywords = [];

    if (keywordMethod === 'manual') {
        keywords = document.getElementById('keywords').value.split('\n').filter(k => k.trim());
    } else {
        keywords = document.getElementById('file-keywords-text').value.split('\n').filter(k => k.trim());
    }

    if (keywords.length === 0) {
        showAlert('Please enter at least one keyword and ASIN set', 'danger');
        return;
    }

    const postStatus = document.getElementById('post-status').value;
    const scheduleDate = document.getElementById('schedule-date').value;
    const scheduleTime = document.getElementById('schedule-time').value;

    if (postStatus === 'future' && !scheduleDate) {
        showAlert('Please select a schedule date', 'danger');
        return;
    }

    const data = {
        keywords: keywords,
        post_status: postStatus,
        schedule_date: scheduleDate,
        schedule_time: scheduleTime,
        posts_per_day: parseInt(document.getElementById('posts-per-day').value) || 2,
        year: document.getElementById('article-year').value,
        include_year_in_title: document.getElementById('include-year-in-title').checked,
        keyword_as_post_slug: document.getElementById('keyword-as-post-slug').checked,
        show_featured_image: document.getElementById('show-featured-image')?.checked ?? true,
        delay_min: parseFloat(document.getElementById('delay-min').value) || 1.5,
        delay_max: parseFloat(document.getElementById('delay-max').value) || 3.0,
        default_category: document.getElementById('default-category').value.trim(),
        internal_linking_enabled: document.getElementById('internal-linking-toggle')?.checked ?? false,
        show_reviews: document.getElementById('show-reviews-toggle')?.checked ?? true
    };

    isGenerating = true;
    updateUIState();
    
    // Clear logs and show progress
    const logOutput = document.getElementById('log-output');
    if (logOutput) logOutput.innerHTML = '<div class="text-gray-500 italic">Starting generation...</div>';
    
    const progressCard = document.getElementById('progress-card');
    if (progressCard) progressCard.classList.remove('hidden');
    
    const progressBar = document.getElementById('progress-bar');
    if (progressBar) {
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
    }

    fetch('/api/generate_product_roundup_by_asin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (!data.success) {
            isGenerating = false;
            updateUIState();
            showAlert(data.message, 'danger');
        }
    })
    .catch(error => {
        isGenerating = false;
        updateUIState();
        showAlert('Error starting generation', 'danger');
        console.error('Error:', error);
    });
}

function stopGeneration() {
    if (window.setStopButtonLoading) {
        window.setStopButtonLoading();
    } else {
        const stopBtn = document.getElementById('stop-btn');
        if (stopBtn) {
            stopBtn.disabled = true;
            stopBtn.innerHTML = '<i data-lucide="loader-2" class="w-4 h-4 animate-spin"></i> <span>Stopping...</span>';
            if (window.lucide) lucide.createIcons();
        }
    }
    
    fetch('/api/stop_product_roundup_by_asin', { method: 'POST' })
    .then(response => response.json())
    .then(data => {
        isGenerating = false;
        updateUIState();
        showAlert('Generation stopped by user.', 'info');
        const progressText = document.getElementById('progress-text');
        if (progressText) progressText.textContent = 'Stopped by user';
    })
    .catch(err => {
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
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    
    if (isGenerating) {
        if (startBtn) { startBtn.style.display = 'none'; startBtn.classList.add('hidden'); }
        if (stopBtn) { stopBtn.style.display = 'flex'; stopBtn.classList.remove('hidden'); stopBtn.disabled = false; }
    } else {
        if (startBtn) { startBtn.style.display = 'flex'; startBtn.classList.remove('hidden'); startBtn.disabled = false; }
        if (stopBtn) { stopBtn.style.display = 'none'; stopBtn.classList.add('hidden'); }
    }
    if (window.lucide) lucide.createIcons();
}

let startTime = null;
function updateEstimatedTime(current, total) {
    if (current === 1) startTime = Date.now();
    if (!startTime || current <= 1) return;

    const elapsed = Date.now() - startTime;
    const perArticle = elapsed / (current - 1);
    const remaining = (total - current + 1) * perArticle;
    
    const minutes = Math.floor(remaining / 60000);
    const seconds = Math.floor((remaining % 60000) / 1000);
    
    document.getElementById('estimated-time').textContent = `Est. remaining: ${minutes}m ${seconds}s`;
}

function showAlert(message, type = 'info') {
    if (typeof showToast === 'function') {
        showToast(message, type === 'danger' || type === 'error');
        return;
    } else if (window.showToast) {
        window.showToast(message, type === 'danger' || type === 'error');
        return;
    }
    alert(message);
}
