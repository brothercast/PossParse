// cos_table.js — SSPEC Horizon Phase Table (Card Layout v2)
import { displayCEModal } from './ce_cards.js';
import { showLoadingSpinner, hideLoadingSpinner } from './base_functions.js';
import { initCosWorkbench, openCosWorkbench, statusMeta } from './cos_workbench.js';
import { swapModals, withoutFade, setBusy, bindArrowKeys, buildMiniMap, pulseCard } from './workspace_nav.js';

// --- Utility Functions ---

const STATUS_CYCLE = ['Proposed', 'Active', 'Completed', 'Rejected'];

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// The card's status lives in data-status; the block shows its label
// (Proposed = DRAFT, Active = VERIFIED, Completed = SOLIDIFIED).
function statusBlockHtml(status) {
    const meta = statusMeta(status);
    return (meta.icon ? `<i class="fas ${meta.icon} me-1"></i> ` : '') + meta.label;
}

function setCardStatus(cosCard, status) {
    cosCard.dataset.status = status;
    const statusBlock = cosCard.querySelector('.status-block');
    if (statusBlock) {
        statusBlock.innerHTML = statusBlockHtml(status);
        statusBlock.style.backgroundColor = statusMeta(status).color;
    }
    const select = cosCard.querySelector('.status-edit-select');
    if (select) select.value = status;
}

function handleApiResponse(response) {
    if (!response.ok) {
        return response.json().then(errorData => {
            const message = errorData.error || errorData.message || JSON.stringify(errorData);
            throw new Error(`Server responded with ${response.status}: ${message}`);
        });
    }
    return response.json();
}

// --- Phase Progress Tracking ---

function updatePhaseProgress(accordionItem) {
    if (!accordionItem) return;
    const cards = accordionItem.querySelectorAll('.cos-card');
    const total = cards.length;
    let satisfied = 0;

    // A condition counts toward the phase once it is recorded as true (Completed)
    cards.forEach(card => {
        if (card.dataset.status === 'Completed') satisfied++;
    });

    // Update progress pill
    const countEl = accordionItem.querySelector('.phase-progress-count');
    const totalEl = accordionItem.querySelector('.phase-progress-total');
    if (countEl) countEl.textContent = satisfied;
    if (totalEl) totalEl.textContent = total;

    // Update progress bar
    const progressBar = accordionItem.querySelector('.phase-progress-bar');
    if (progressBar) {
        const pct = total > 0 ? (satisfied / total) * 100 : 0;
        progressBar.style.width = `${pct}%`;
    }

    // Toggle phase-complete class on header
    const header = accordionItem.querySelector('.module-header');
    if (header) {
        if (total > 0 && satisfied === total) {
            header.classList.add('phase-complete');
        } else {
            header.classList.remove('phase-complete');
        }
    }
}

function updateAllPhaseProgress() {
    document.querySelectorAll('.accordion-item').forEach(item => {
        updatePhaseProgress(item);
    });
}

// --- DOM Manipulation & State ---

function storeOriginalValues(cosCard) {
    const statusBlock = cosCard.querySelector('.status-block');
    const contentDisplay = cosCard.querySelector('.cos-content-display');
    const stakeholderTags = cosCard.querySelectorAll('.cos-stakeholder-tag');
    const datePill = cosCard.querySelector('.cos-date-pill');

    // Extract accountable parties from tags
    const parties = Array.from(stakeholderTags)
        .map(tag => tag.textContent.trim())
        .filter(t => t && t !== 'Assign');

    cosCard.dataset.originalValues = JSON.stringify({
        status: statusBlock ? statusBlock.textContent.trim() : 'PROPOSED',
        statusColor: statusBlock ? statusBlock.style.backgroundColor : '#17a2b8',
        contentHTML: contentDisplay ? contentDisplay.innerHTML : '',
        accountable: parties.join(', '),
        date: datePill ? datePill.textContent.replace(/[^\w\s/-]/g, '').trim() : ''
    });
}

function revertToOriginalValues(cosCard) {
    if (!cosCard.dataset.originalValues) return;
    const original = JSON.parse(cosCard.dataset.originalValues);

    // Revert Status (the saved status is still in data-status)
    setCardStatus(cosCard, cosCard.dataset.status || 'Proposed');

    // Revert Content
    const contentDisplay = cosCard.querySelector('.cos-content-display');
    if (contentDisplay) contentDisplay.innerHTML = original.contentHTML;

    toggleEditModeUI(cosCard, false);
}

function updateRowDisplay(cosCard, cosData) {
    // 1. Update Status Block
    setCardStatus(cosCard, cosData.status);
    if (typeof cosData.is_holographic === 'boolean') {
        cosCard.dataset.holographic = cosData.is_holographic ? 'true' : 'false';
    }
    const accountableInput = cosCard.querySelector('.cos-accountable-party-edit');
    if (accountableInput) accountableInput.value = cosData.accountable_party || '';
    const dateInput = cosCard.querySelector('.cos-completion-date-edit');
    if (dateInput) dateInput.value = cosData.completion_date || '';

    // 2. Update Content
    const contentDisplay = cosCard.querySelector('.cos-content-display');
    if (contentDisplay) contentDisplay.innerHTML = cosData.content;

    // 3. Update Stakeholder Tags
    const metaLeft = cosCard.querySelector('.cos-meta-left');
    if (metaLeft) {
        // Remove old tags
        metaLeft.querySelectorAll('.cos-stakeholder-tag').forEach(t => t.remove());

        // Build new tags
        const parties = (cosData.accountable_party || '').split(',').map(s => s.trim()).filter(Boolean);
        const datePill = metaLeft.querySelector('.cos-date-pill');

        if (parties.length > 0) {
            parties.forEach(party => {
                const tag = document.createElement('span');
                tag.className = 'cos-stakeholder-tag';
                tag.innerHTML = `<i class="fas fa-user-circle"></i> ${escapeHtml(party)}`;
                metaLeft.insertBefore(tag, datePill);
            });
        } else {
            const tag = document.createElement('span');
            tag.className = 'cos-stakeholder-tag';
            tag.style.opacity = '0.4';
            tag.innerHTML = `<i class="fas fa-user-plus"></i> Assign`;
            metaLeft.insertBefore(tag, datePill);
        }

        // Update date pill text
        if (datePill) {
            const dateText = cosData.completion_date || 'TBD';
            datePill.innerHTML = `<i class="fas fa-calendar"></i> ${escapeHtml(dateText)}`;
        }
    }

    // 4. Update phase progress
    const accItem = cosCard.closest('.accordion-item');
    updatePhaseProgress(accItem);
}

function toggleEditModeUI(cosCard, editing) {
    cosCard.dataset.editing = editing.toString();

    // Show/hide content display vs edit panel
    const contentDisplay = cosCard.querySelector('.cos-content-display');
    const editPanel = cosCard.querySelector('.cos-edit-panel');
    const metaBar = cosCard.querySelector('.cos-card-meta');

    if (editing) {
        // Pre-populate textarea
        const textarea = cosCard.querySelector('.cos-content-edit-textarea');
        if (contentDisplay && textarea) {
            textarea.value = stripHtmlForTextarea(contentDisplay.innerHTML);
        }
        if (contentDisplay) contentDisplay.style.display = 'none';
        if (editPanel) editPanel.style.display = 'block';
        if (metaBar) metaBar.style.display = 'none';
        
        // Add NRDL Workshop active state
        cosCard.classList.add('nrdl-workshop-active');
    } else {
        if (contentDisplay) contentDisplay.style.display = '';
        if (editPanel) editPanel.style.display = '';
        if (metaBar) metaBar.style.display = '';
        cosCard.dataset.editing = 'false';
        
        // Remove NRDL Workshop active state
        cosCard.classList.remove('nrdl-workshop-active');
    }
}

function stripHtmlForTextarea(htmlString) {
    const tempDiv = document.createElement('div');
    tempDiv.innerHTML = htmlString;

    // Find any cos-badge spans and replace with bracket text from title attribute
    const badges = tempDiv.querySelectorAll('.cos-badge');
    badges.forEach(badge => {
        const title = (badge.getAttribute('title') || '').toUpperCase();
        let bracketText = '';
        if (title.includes('COMMITTED') || title.includes('IMMUTABLE')) {
            bracketText = '[CONSTRAINT]';
        } else if (title.includes('FLEXIBLE') || title.includes('RECOMMENDATION')) {
            bracketText = '[SOFT GUIDELINE]';
        } else if (title.includes('PROPOSED') || title.includes('DIRECTION')) {
            bracketText = '[GUIDELINE]';
        }
        if (bracketText) {
            const textNode = document.createTextNode(`${bracketText} `);
            badge.parentNode.replaceChild(textNode, badge);
        } else {
            badge.remove();
        }
    });

    return tempDiv.textContent || tempDiv.innerText || "";
}

// --- Status Cycling ---

function handleStatusCycle(statusBlock, cosCard) {
    const previousStatus = cosCard.dataset.status || 'Proposed';
    const currentIndex = STATUS_CYCLE.indexOf(previousStatus);
    const nextStatus = STATUS_CYCLE[(currentIndex + 1) % STATUS_CYCLE.length];

    // Update display immediately for responsiveness
    setCardStatus(cosCard, nextStatus);

    // Animate
    statusBlock.style.transform = 'scale(1.15)';
    setTimeout(() => { statusBlock.style.transform = ''; }, 200);

    // Persist to server
    const cosId = cosCard.dataset.cosId;
    fetch(`/update_cos/${cosId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: nextStatus })
    })
    .then(handleApiResponse)
    .then(data => {
        if (data.success) {
            // Update phase progress
            const accItem = cosCard.closest('.accordion-item');
            updatePhaseProgress(accItem);
        }
    })
    .catch(err => {
        // Revert on failure
        setCardStatus(cosCard, previousStatus);
        console.error('Status cycle failed:', err);
    });
}

// --- EVENT HANDLERS ---

function handlePhaseTableBodyClick(event) {
    const target = event.target;

    // 1. CE Pill Click (Launch Modal)
    const pill = target.closest('.ce-pill, .ce-capsule');
    if (pill) {
        event.preventDefault();
        handleCEPillClick(pill);
        return;
    }

    // 2. Status Cycle Click
    const statusBlock = target.closest('.status-block[data-status-cycle]');
    if (statusBlock) {
        event.preventDefault();
        const cosCard = statusBlock.closest('.cos-card');
        if (cosCard) handleStatusCycle(statusBlock, cosCard);
        return;
    }

    // 3. Action Buttons
    const button = target.closest('button');
    if (!button) return;

    const cosCard = button.closest('.cos-card');
    if (!cosCard) return;

    event.preventDefault();
    const cosId = cosCard.dataset.cosId;

    if (button.classList.contains('edit-cos-button')) {
        handleEditCOS(cosCard);
    } else if (button.classList.contains('workshop-accountable-btn')) {
        handleWorkshopAccountable(cosCard, cosId);
    } else if (button.classList.contains('update-cos-button')) {
        handleUpdateCOS(cosCard, cosId);
    } else if (button.classList.contains('cancel-cos-button')) {
        revertToOriginalValues(cosCard);
    } else if (button.classList.contains('delete-cos-button')) {
        handleDeleteCOS(cosCard, cosId);
    } else if (button.classList.contains('govern-phase-button')) {
        openCosWorkbench(cosCard);
    }
}

function handleEditCOS(cosCard) {
    if (cosCard.dataset.editing === 'true') return;
    storeOriginalValues(cosCard);
    toggleEditModeUI(cosCard, true);
}

function handleUpdateCOS(cosCard, cosId) {
    // Gather Data from edit panel
    const newContent = cosCard.querySelector('.cos-content-edit-textarea')?.value.trim() || '';
    const newStatus = cosCard.querySelector('.status-edit-select')?.value || 'Proposed';
    const newAccountable = cosCard.querySelector('.cos-accountable-party-edit')?.value.trim();
    const newDate = cosCard.querySelector('.cos-completion-date-edit')?.value;

    // UI Feedback
    const btn = cosCard.querySelector('.update-cos-button');
    const origHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<i class="fas fa-circle-notch fa-spin"></i>`;

    fetch(`/update_cos/${cosId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            content: newContent,
            status: newStatus,
            accountable_party: newAccountable,
            completion_date: newDate
        })
    })
    .then(handleApiResponse)
    .then(data => {
        if (data.success && data.cos) {
            updateRowDisplay(cosCard, data.cos);
            toggleEditModeUI(cosCard, false);
        } else {
            throw new Error('Failed to return COS data');
        }
    })
    .catch(err => alert(err.message))
    .finally(() => {
        btn.disabled = false;
        btn.innerHTML = origHtml;
    });
}

function handleDeleteCOS(cosCard, cosId) {
    if (!confirm('Are you sure? This will delete the Condition and all its internal logic nodes.')) return;

    fetch(`/delete_cos/${cosId}`, { method: 'DELETE' })
    .then(handleApiResponse)
    .then(() => {
        const accItem = cosCard.closest('.accordion-item');
        cosCard.remove();
        updatePhaseProgress(accItem);
    })
    .catch(err => alert(err.message));
}

function handleAddCOSButtonClick(event) {
    const button = event.currentTarget;

    // 1. Locate Context
    const container = button.closest('.phase-table-container');
    if (!container) return console.error("Phase container not found.");

    const ssolId = container.dataset.ssolId;
    if (!ssolId) return alert("System Error: SSOL Context Missing.");

    const accItem = button.closest('.accordion-item');
    const allItems = Array.from(document.querySelectorAll('.accordion-item'));
    const phaseIndex = accItem ? allItems.indexOf(accItem) : 0;

    // 2. Visual Feedback (Loading State)
    const originalHtml = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<i class="fas fa-circle-notch fa-spin me-2"></i> INITIALIZING...`;

    // 3. Construct Payload
    const payload = {
        content: "New Condition of Satisfaction - Click edit to define parameters.",
        status: "Proposed",
        ssol_id: ssolId,
        phase: button.dataset.phase || null
    };

    // 4. Network Request
    fetch(`/create_cos`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
    .then(handleApiResponse)
    .then(data => {
        if (data.success && data.cos) {
            // 5. Inject into DOM
            const cardList = container.querySelector('.cos-card-list');
            const newCardHtml = createCardHTML(data.cos, phaseIndex);

            if (cardList) {
                // SCENARIO A: Card list exists, append
                cardList.insertAdjacentHTML('beforeend', newCardHtml);
            } else {
                // SCENARIO B: Empty State — build card list
                const emptyState = container.querySelector('.text-center.text-muted');
                if (emptyState) emptyState.remove();

                const listHtml = `<div class="cos-card-list">${newCardHtml}</div>`;
                // Insert before the footer
                const footer = container.querySelector('.add-cos-footer');
                if (footer) {
                    footer.insertAdjacentHTML('beforebegin', listHtml);
                } else {
                    container.insertAdjacentHTML('afterbegin', listHtml);
                }
            }

            // Update phase progress
            updatePhaseProgress(accItem);
        }
    })
    .catch(err => {
        console.error("COS Creation Failed:", err);
        alert("Failed to initialize new Condition. Check console.");
    })
    .finally(() => {
        button.disabled = false;
        button.innerHTML = originalHtml;
    });
}


// --- HTML Generator for New Cards (Matches outcome.html card structure) ---
function createCardHTML(cos, phaseIndex = 0) {
    const status = cos.status || 'Proposed';
    const content = cos.content || '';          // sanitized by the server
    const rawContent = escapeHtml(stripHtmlForTextarea(content));
    const accountable = cos.accountable_party || '';
    const date = cos.completion_date || '';
    const holographic = cos.is_holographic === false ? 'false' : 'true';

    // Build stakeholder tags
    let stakeholderHtml = '';
    accountable.split(',').forEach(party => {
        const p = party.trim();
        if (p) stakeholderHtml += `<span class="cos-stakeholder-tag"><i class="fas fa-user-circle"></i> ${escapeHtml(p)}</span>`;
    });
    if (!stakeholderHtml) {
        stakeholderHtml = `<span class="cos-stakeholder-tag" style="opacity: 0.4;"><i class="fas fa-user-plus"></i> Assign</span>`;
    }
    const option = value => `<option value="${value}" ${status === value ? 'selected' : ''}>${value}</option>`;

    return `
    <div class="cos-card" data-cos-id="${escapeHtml(cos.id)}" data-status="${escapeHtml(status)}" data-editing="false" data-holographic="${holographic}" style="--row-phase-color: var(--phase-${Number(phaseIndex) || 0});">
        <!-- Tier 1: Status + Content -->
        <div class="cos-card-content">
            <span class="status-block font-data tracking-widest fw-bold shadow-sm" data-status-cycle="true" style="background-color: ${statusMeta(status).color};" title="Click to change status">${statusBlockHtml(status)}</span>
            <div class="cos-content-text">
                <div class="cos-content-display">${content}</div>
            </div>
        </div>
        <!-- Tier 2: Metadata -->
        <div class="cos-card-meta">
            <div class="cos-meta-left">
                ${stakeholderHtml}
                <span class="cos-date-pill"><i class="fas fa-calendar"></i> ${escapeHtml(date || 'TBD')}</span>
            </div>
            <div class="cos-meta-actions">
                <button class="btn btn-sm btn-link text-muted edit-cos-button" title="Edit"><i class="fas fa-pen"></i></button>
                <button class="btn btn-sm btn-link text-danger delete-cos-button" title="Delete"><i class="fas fa-trash"></i></button>
                <button class="btn btn-sm govern-phase-button" title="Manage"><i class="fas fa-shield-halved me-1"></i>MANAGE</button>
            </div>
        </div>
        <!-- Edit Panel (hidden by default) -->
        <div class="cos-edit-panel">
            <textarea class="cos-content-edit-textarea">${rawContent}</textarea>
            <div class="cos-edit-fields">
                <label><i class="fas fa-user-circle"></i> Accountable:
                    <input type="text" class="cos-accountable-party-edit" value="${escapeHtml(accountable)}" placeholder="e.g. Marketing Team, Product Lead">
                </label>
                <label><i class="fas fa-calendar"></i> Target:
                    <input type="date" class="cos-completion-date-edit" value="${escapeHtml(date)}">
                </label>
                <label><i class="fas fa-flag"></i> Status:
                    <select class="status-edit-select" style="border-radius: 9999px; border: 1px solid #cbd5e1; padding: 4px 12px; font-family: var(--font-data); font-size: 0.75rem;">
                        ${['Proposed', 'Active', 'Completed', 'Rejected'].map(option).join('')}
                    </select>
                </label>
            </div>
            <div class="cos-edit-actions">
                <button class="btn cancel-cos-button"><i class="fas fa-times me-1"></i>Cancel</button>
                <button class="btn update-cos-button"><i class="fas fa-check me-1"></i>Save</button>
            </div>
        </div>
    </div>`;
}

// --- MAIN: Launch the CE Modal Application ---

// --- Opening an element's workspace, and moving around from inside it ---

function requestElementModal(pill) {
    const ceType = pill.dataset.ceType || "Default";
    const cosCard = pill.closest('.cos-card');
    const accItem = cosCard?.closest('.accordion-item');
    const allItems = Array.from(document.querySelectorAll('.accordion-item'));

    return fetch(`/get_ce_modal/${encodeURIComponent(ceType)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            ce_id: pill.dataset.ceId,
            cos_content: cosCard?.querySelector('.cos-content-display')?.innerHTML || '',
            phase_name: accItem?.querySelector('.phase-title-text')?.textContent.trim() || "Unknown",
            phase_index: accItem ? allItems.indexOf(accItem) : 0,
            ssol_goal: document.getElementById('ssol-goal')?.textContent.trim() || "Goal"
        })
    }).then(handleApiResponse);
}

/**
 * Opens an element's workspace.
 *
 * origin  'workbench' if the person came through the Condition workbench
 *         (closing the element takes them back there), otherwise 'roadmap'.
 * hop     when another workspace is already open: { fromEl, direction, point,
 *         onLeave }. That workspace stays on screen until the element is
 *         ready, then the two are swapped in one motion.
 */
export async function handleCEPillClick(pill, origin = 'roadmap', hop = null) {
    const ceId = pill.dataset.ceId;
    const ceType = pill.dataset.ceType || "Default";
    const hopping = Boolean(hop?.fromEl?.classList.contains('show'));

    if (hopping) {
        setBusy(hop.fromEl, true);
    } else {
        const iconClass = (window.NODES && window.NODES[ceType]?.icon) || 'fas fa-cube';
        showLoadingSpinner(`INITIALIZING ${ceType.toUpperCase()} NODE...`, iconClass);
    }

    try {
        const data = await requestElementModal(pill);
        if (!data.modal_html) throw new Error('No workspace returned');

        const open = instant => {
            displayCEModal(instant ? withoutFade(data.modal_html) : data.modal_html, ceId, ceType, data.ce_data);
            attachElementNavigation(pill, origin);
            return document.getElementById(`ceModal-${ceId}`);
        };
        if (hopping) {
            hop.onLeave?.();
            await swapModals(hop.fromEl, hop.direction || 'deeper', () => open(true), hop.point);
        } else {
            open(false);
        }
    } catch (err) {
        console.error(err);
        alert("System Error: Could not load node application.");
    } finally {
        if (hopping) setBusy(hop.fromEl, false);
        else hideLoadingSpinner();
    }
}

// Adds to the element workspace: a way back to its condition, a mini-map of
// the condition's other elements, previous/next, and the arrow keys.
function attachElementNavigation(pill, origin) {
    const cosCard = pill.closest('.cos-card');
    const modalEl = document.getElementById(`ceModal-${pill.dataset.ceId}`);
    const actions = modalEl?.querySelector('.ce-modal-header .d-flex.gap-2');
    if (!cosCard || !modalEl || !actions) return;

    const siblings = [...cosCard.querySelectorAll('.cos-content-display [data-ce-id]')];
    const index = siblings.indexOf(pill);
    let leaving = false;        // true once a hop away from this workspace has started

    const goToCondition = () => {
        if (leaving) return;
        leaving = true;
        swapModals(modalEl, 'up', () => {
            openCosWorkbench(cosCard, { instant: true });        // shows at once; its data follows
            return document.getElementById('cosWorkbenchModal');
        });
    };
    const goToSibling = target => {
        if (leaving || !target || target === pill) return;
        const direction = siblings.indexOf(target) > index ? 'forward' : 'back';
        handleCEPillClick(target, origin, { fromEl: modalEl, direction, onLeave: () => { leaving = true; } });
    };
    const step = delta => goToSibling(siblings[(index + delta + siblings.length) % siblings.length]);

    // Closing an element reached through the workbench (Done, the X, Esc or a
    // click outside) goes back up to the workbench in the same motion.
    modalEl.addEventListener('hide.bs.modal', event => {
        if (leaving || origin !== 'workbench') return;
        event.preventDefault();
        goToCondition();
    });
    modalEl.addEventListener('hidden.bs.modal', () => { if (!leaving) pulseCard(cosCard); }, { once: true });

    // --- Header: back to the condition, previous / next ---
    const nav = document.createElement('div');
    nav.className = 'ce-nav d-flex align-items-center gap-1';
    nav.setAttribute('role', 'navigation');
    nav.setAttribute('aria-label', 'Condition and its elements');

    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'btn btn-glass font-data d-flex align-items-center gap-2';
    back.title = 'Back to the condition this element belongs to';
    back.innerHTML = '<i class="fas fa-arrow-turn-up fa-flip-horizontal"></i> <span class="ce-nav-label">CONDITION</span>';
    back.addEventListener('click', goToCondition);
    nav.append(back);

    if (siblings.length > 1 && index !== -1) {
        const stepButton = (delta, iconClass, word, key) => {
            const target = siblings[(index + delta + siblings.length) % siblings.length];
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-glass ce-nav-step';
            button.title = `${word} element: ${target.textContent.trim()} (${key})`;
            button.setAttribute('aria-label', button.title);
            button.innerHTML = `<i class="fas ${iconClass}"></i>`;
            button.addEventListener('click', () => step(delta));
            return button;
        };
        nav.append(stepButton(-1, 'fa-chevron-left', 'Previous', '←'), stepButton(1, 'fa-chevron-right', 'Next', '→'));
        bindArrowKeys(modalEl, { prev: () => step(-1), next: () => step(1) });

        // --- Rail: the condition's elements as a mini-map ---
        const rail = modalEl.querySelector('.ce-progress-bar > .d-flex');
        if (rail) {
            const map = document.createElement('div');
            map.className = 'ws-map';
            buildMiniMap(map, siblings.map((sibling, i) => {
                const node = (window.NODES && window.NODES[sibling.dataset.ceType]) || {};
                return {
                    label: `${sibling.textContent.trim()} (${sibling.dataset.ceType || 'Element'})`,
                    color: node.color, icon: node.icon || 'fa-solid fa-cube',
                    current: i === index, filled: true,
                    onSelect: () => goToSibling(sibling),
                };
            }), 'Elements of this condition');
            rail.insertBefore(map, rail.lastElementChild);
        }
    }

    const divider = document.createElement('div');
    divider.className = 'vr bg-white opacity-50 mx-1 d-none d-md-block';
    divider.style.height = '24px';
    actions.prepend(nav, divider);
}

// --- GLOBAL LISTENERS ---

document.addEventListener('DOMContentLoaded', () => {
    // Card Actions (Delegated)
    document.querySelectorAll('.phase-table-container').forEach(container => {
        container.addEventListener('click', handlePhaseTableBodyClick);
    });

    // Add COS Buttons
    document.querySelectorAll('.add-cos').forEach(btn => {
        btn.addEventListener('click', handleAddCOSButtonClick);
    });

    // PDF Export
    const pdfBtn = document.getElementById('save-as-pdf-button');
    if(pdfBtn) {
        pdfBtn.addEventListener('click', (e) => {
            const id = e.currentTarget.dataset.ssolId;
            alert("Generating PDF report...");
        });
    }

    // Calculate initial phase progress
    updateAllPhaseProgress();
});


// --- CONDITION WORKBENCH ---
// The MANAGE button opens the workbench (cos_workbench.js). It reports back
// here so the card behind it always shows what the workbench shows.

document.addEventListener('DOMContentLoaded', () => {
    initCosWorkbench({
        onOpenElement: (pill, hop) => handleCEPillClick(pill, 'workbench', hop),
        onCosChanged: updateRowDisplay,
    });
});

// --- WORKSHOP ACCOUNTABLE MODAL ---

let currentWorkshopInput = null;
let currentWorkshopCosId = null;

function handleWorkshopAccountable(cosCard, cosId) {
    currentWorkshopInput = cosCard.querySelector('.cos-accountable-party-edit');
    currentWorkshopCosId = cosId;
    
    // Clear previous suggestions
    const aiContainer = document.getElementById('advocate-suggestions-container');
    if (aiContainer) {
        aiContainer.innerHTML = `<span class="text-muted small font-body opacity-50"><i class="fas fa-info-circle me-1"></i>Click 'Ask Advocate' to analyze this condition and suggest roles.</span>`;
    }
    
    // Gather existing stakeholders from the table
    const existingContainer = document.getElementById('existing-stakeholders-container');
    if (existingContainer) {
        existingContainer.innerHTML = '';
        
        // Find all unique stakeholder tags currently rendered in the table
        const uniqueStakeholders = new Set();
        document.querySelectorAll('.cos-stakeholder-tag').forEach(tag => {
            const text = tag.textContent.trim();
            if (text && text !== 'Assign') uniqueStakeholders.add(text);
        });
        
        if (uniqueStakeholders.size === 0) {
            existingContainer.innerHTML = `<span class="text-muted small font-body fst-italic">No stakeholders assigned yet.</span>`;
        } else {
            uniqueStakeholders.forEach(name => {
                const pill = document.createElement('button');
                pill.className = 'btn btn-sm btn-outline-secondary rounded-pill font-data small mb-1';
                pill.innerHTML = `<i class="fas fa-user-circle me-1"></i>${name}`;
                pill.onclick = () => selectWorkshopAccountable(name);
                existingContainer.appendChild(pill);
            });
        }
    }
    
    // Attach listener to Advocate button (re-create to avoid duplicates)
    const btnAsk = document.getElementById('btn-ask-advocate-accountable');
    if (btnAsk) {
        const newBtn = btnAsk.cloneNode(true);
        btnAsk.parentNode.replaceChild(newBtn, btnAsk);
        newBtn.addEventListener('click', runWorkshopAdvocate);
    }

    const modalEl = document.getElementById('accountableWorkshopModal');
    if (modalEl) {
        const modal = new bootstrap.Modal(modalEl);
        modal.show();
    }
}

function runWorkshopAdvocate() {
    if (!currentWorkshopCosId) return;
    
    const aiContainer = document.getElementById('advocate-suggestions-container');
    const btnAsk = document.getElementById('btn-ask-advocate-accountable');
    
    btnAsk.innerHTML = '<i class="fas fa-circle-notch fa-spin me-1"></i>ANALYZING...';
    btnAsk.disabled = true;
    aiContainer.innerHTML = `<div class="spinner-border spinner-border-sm text-info" role="status"></div><span class="ms-2 small text-muted">Advocate is analyzing condition...</span>`;
    
    fetch(`/api/cos/${currentWorkshopCosId}/workshop_accountable`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
        aiContainer.innerHTML = '';
        if (data.success && data.suggestions && data.suggestions.length > 0) {
            data.suggestions.forEach(role => {
                const pill = document.createElement('button');
                pill.className = 'btn btn-sm rounded-pill font-data small fw-bold mb-1';
                pill.style.background = 'rgba(0,188,212,0.1)';
                pill.style.color = 'var(--deep-space-blue)';
                pill.style.border = '1px solid rgba(0,188,212,0.3)';
                pill.innerHTML = `<i class="fas fa-plus me-1" style="color: var(--aviation-teal);"></i>${role}`;
                pill.onclick = () => selectWorkshopAccountable(role);
                aiContainer.appendChild(pill);
            });
        } else {
            aiContainer.innerHTML = `<span class="text-danger small">No suggestions found.</span>`;
        }
    })
    .catch(err => {
        console.error(err);
        aiContainer.innerHTML = `<span class="text-danger small">Error contacting Advocate.</span>`;
    })
    .finally(() => {
        btnAsk.innerHTML = '<i class="fas fa-sparkles me-1" style="color: var(--aviation-teal);"></i>ASK ADVOCATE';
        btnAsk.disabled = false;
    });
}

function selectWorkshopAccountable(name) {
    if (currentWorkshopInput) {
        let currentVal = currentWorkshopInput.value.trim();
        // Prevent exact duplicates
        if (currentVal.split(',').map(s => s.trim()).includes(name)) {
            // Already there
        } else {
            if (currentVal) {
                currentWorkshopInput.value = currentVal + ", " + name;
            } else {
                currentWorkshopInput.value = name;
            }
        }
    }
    
    const modalEl = document.getElementById('accountableWorkshopModal');
    if (modalEl) {
        const modal = bootstrap.Modal.getInstance(modalEl);
        if (modal) modal.hide();
    }
}

// --- ALIGNMENT QUEUE LOGIC ---
let alignmentQueue = [];
let alignmentIndex = 0;

window.openAlignmentQueue = function() {
    // Find all holographic cards on the page
    const cards = Array.from(document.querySelectorAll('.cos-card[data-holographic="true"]'));
    if (cards.length === 0) return;
    
    alignmentQueue = cards.map(c => {
        return {
            id: c.dataset.cosId,
            contentHtml: c.querySelector('.cos-content-display').innerHTML,
            accountable: c.querySelector('.cos-accountable-party-edit')?.value || 'Unassigned',
            element: c
        };
    });
    
    alignmentIndex = 0;
    renderAlignmentItem();
    
    const modal = new bootstrap.Modal(document.getElementById('alignmentModal'));
    modal.show();
}

function renderAlignmentItem() {
    if (alignmentIndex >= alignmentQueue.length) {
        // Done with queue
        const modalEl = document.getElementById('alignmentModal');
        bootstrap.Modal.getInstance(modalEl).hide();
        window.location.reload(); // Refresh to clear telemetry
        return;
    }
    
    const item = alignmentQueue[alignmentIndex];
    document.getElementById('alignmentQueueCounter').innerText = `${alignmentIndex + 1} of ${alignmentQueue.length}`;
    document.getElementById('alignmentCosText').innerHTML = item.contentHtml;
    document.getElementById('alignmentAccountable').innerText = item.accountable;
    
    // Wire up EDIT button to open the actual Manage modal for this item and close alignment
    document.getElementById('alignmentRejectBtn').onclick = () => {
        // We let the data-bs-dismiss="modal" handle closing the alignment modal.
        // Wait a tiny bit for the modal to close before opening the Manage modal.
        setTimeout(() => {
            item.element.querySelector('.govern-phase-button').click();
        }, 400);
    };
}

document.addEventListener('DOMContentLoaded', () => {
    const approveBtn = document.getElementById('alignmentApproveBtn');
    if (approveBtn) {
        approveBtn.addEventListener('click', async () => {
            if (alignmentIndex >= alignmentQueue.length) return;
            const item = alignmentQueue[alignmentIndex];
            
            approveBtn.disabled = true;
            approveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            
            try {
                const response = await fetch(`/api/cos/${item.id}/solidify`, { method: 'PUT' });
                const data = await handleApiResponse(response);
                if (data.success) {
                    item.element.dataset.holographic = 'false';
                    alignmentIndex++;
                    renderAlignmentItem();
                }
            } catch (e) {
                console.error("Solidify Error:", e);
                alert("Failed to confirm item.");
            } finally {
                approveBtn.disabled = false;
                approveBtn.innerHTML = '<i class="fas fa-check me-1"></i>SOLIDIFY & CONTINUE';
            }
        });
    }
});
