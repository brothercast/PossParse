js_code = """
let currentGovernCosId = null;

function handleGovernPhase(cosRow, cosId) {
    currentGovernCosId = cosId;
    
    // Get COS content to display
    const contentDisplay = cosRow.querySelector('.cos-content-display');
    const modalTextContainer = document.getElementById('cosGovernanceTextContainer');
    if(contentDisplay && modalTextContainer) {
        modalTextContainer.innerHTML = contentDisplay.innerHTML;
    }
    
    // Clear previous diagnostics
    const resultsContainer = document.getElementById('cosDiagnosticsResults');
    if(resultsContainer) {
        resultsContainer.innerHTML = '<div class="text-center text-muted font-body small fst-italic py-4">Click "Run Diagnostics" to assess phase health.</div>';
        resultsContainer.style.pointerEvents = 'none';
        resultsContainer.classList.add('opacity-50');
    }
    
    // Clear previous chat
    const feed = document.getElementById('cosAdvocateFeed');
    if(feed) {
        feed.innerHTML = `
            <div class="d-flex gap-3 ai-message fade-in">
                <div class="flex-shrink-0"><div class="avatar shadow-sm d-flex align-items-center justify-content-center" style="width: 32px; height: 32px; border-radius: 50%; background: linear-gradient(135deg, var(--aviation-teal), #0097a7);"><i class="fas fa-robot text-white small"></i></div></div>
                <div class="p-3 rounded-4 shadow-sm font-body text-dark flex-grow-1" style="background: #f8fafc; border: 1px solid rgba(0,188,212,0.1); font-size: 0.9rem;">
                    Welcome to Phase Governance. I am here to help you resolve blockers and ensure this phase reaches completion. 
                    <br><br>
                    If action is stalled, run the <strong>Diagnostic Radar</strong> on the left, and I will analyze the dependencies to suggest a resolution pathway.
                </div>
            </div>
        `;
    }
    
    // Show Modal
    const modalEl = document.getElementById('cosGovernanceModal');
    if(modalEl) {
        const modal = new bootstrap.Modal(modalEl);
        modal.show();
    }
}

function runCosDiagnostics() {
    if(!currentGovernCosId) return;
    
    const loader = document.getElementById('cosDiagnosticsLoader');
    const resultsContainer = document.getElementById('cosDiagnosticsResults');
    const feed = document.getElementById('cosAdvocateFeed');
    
    loader.classList.remove('d-none');
    resultsContainer.innerHTML = '';
    
    fetch(`/api/cos/${currentGovernCosId}/diagnose`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
        if(data.success && data.diagnostics) {
            renderDiagnostics(data.diagnostics);
            if(data.diagnostics.advocate_message) {
                appendCosAdvocateMessage(data.diagnostics.advocate_message);
            }
        } else {
            throw new Error(data.error || "Failed to analyze diagnostics.");
        }
    })
    .catch(err => {
        resultsContainer.innerHTML = `<div class="text-danger small p-3 text-center">${err.message}</div>`;
    })
    .finally(() => {
        loader.classList.add('d-none');
    });
}

function renderDiagnostics(diag) {
    const resultsContainer = document.getElementById('cosDiagnosticsResults');
    resultsContainer.style.pointerEvents = 'auto';
    resultsContainer.classList.remove('opacity-50');
    
    let html = '';
    const axes = [
        { key: 'relatedness', label: 'RELATEDNESS', icon: 'fa-users', desc: 'Party alignment & presence' },
        { key: 'possibility', label: 'POSSIBILITY', icon: 'fa-eye', desc: 'Vision & shared goal' },
        { key: 'opportunity', label: 'OPPORTUNITY', icon: 'fa-map', desc: 'Available paths & options' },
        { key: 'action', label: 'ACTION', icon: 'fa-person-running', desc: 'Execution & blockers' },
        { key: 'completion', label: 'COMPLETION', icon: 'fa-flag-checkered', desc: 'Closure & finalization' }
    ];
    
    axes.forEach(axis => {
        const status = diag[axis.key] || 'Warning';
        let color = '#f59e0b'; // Warning (Yellow)
        let iconHtml = '<i class="fas fa-triangle-exclamation"></i>';
        
        if(status === 'Clear') {
            color = '#10b981'; // Green
            iconHtml = '<i class="fas fa-check-circle"></i>';
        } else if(status === 'Blocked') {
            color = '#ef4444'; // Red
            iconHtml = '<i class="fas fa-radiation"></i>';
        }
        
        html += `
            <div class="d-flex align-items-center justify-content-between p-3 rounded-3 border bg-white shadow-sm transition-all" style="border-left: 4px solid ${color} !important;">
                <div class="d-flex align-items-center gap-3">
                    <div class="rounded-circle d-flex align-items-center justify-content-center" style="width:32px;height:32px;background:${color}20;color:${color};">
                        <i class="fas ${axis.icon}"></i>
                    </div>
                    <div>
                        <div class="font-data x-small fw-bold tracking-widest text-dark">${axis.label}</div>
                        <div class="font-body x-small text-muted">${axis.desc}</div>
                    </div>
                </div>
                <div class="d-flex align-items-center gap-2 font-data small fw-bold" style="color:${color};">
                    ${iconHtml} ${status.toUpperCase()}
                </div>
            </div>
        `;
    });
    
    resultsContainer.innerHTML = html;
}

function appendCosAdvocateMessage(msg) {
    const feed = document.getElementById('cosAdvocateFeed');
    const msgHtml = `
        <div class="d-flex gap-3 ai-message fade-in mt-3">
            <div class="flex-shrink-0"><div class="avatar shadow-sm d-flex align-items-center justify-content-center" style="width: 32px; height: 32px; border-radius: 50%; background: linear-gradient(135deg, var(--aviation-teal), #0097a7);"><i class="fas fa-robot text-white small"></i></div></div>
            <div class="p-3 rounded-4 shadow-sm font-body text-dark flex-grow-1" style="background: #f8fafc; border: 1px solid rgba(0,188,212,0.1); font-size: 0.9rem;">
                ${msg}
            </div>
        </div>
    `;
    feed.insertAdjacentHTML('beforeend', msgHtml);
    feed.scrollTop = feed.scrollHeight;
}

document.addEventListener("DOMContentLoaded", () => {
    const btnRunDiag = document.getElementById('btnRunCosDiagnostics');
    if(btnRunDiag) {
        btnRunDiag.addEventListener('click', runCosDiagnostics);
    }
});
"""

with open(r'c:\work\PossParse\static\js\cos_table.js', 'a', encoding='utf-8') as f:
    f.write('\n\n' + js_code)
print('Successfully appended JS logic to cos_table.js')
