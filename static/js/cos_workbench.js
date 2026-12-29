// cos_workbench.js — the Condition workbench
// One Condition of Satisfaction: what it depends on, the evidence that it is
// true, the decisions made about it, and the Advocate to work it through with.
//
// Everything that comes from the server is placed with textContent, except the
// condition text itself, which the server has already reduced to safe markup.

import { enter, setBusy, bindArrowKeys, buildMiniMap, pulseCard } from './workspace_nav.js';

export const STATUS_META = {
    Proposed:  { label: 'DRAFT',      icon: '',                color: '#0ea5e9' },
    Active:    { label: 'VERIFIED',   icon: 'fa-check-circle', color: 'var(--warning)' },
    Completed: { label: 'SOLIDIFIED', icon: 'fa-lock',         color: 'var(--success)' },
    Rejected:  { label: 'REJECTED',   icon: 'fa-ban',          color: 'var(--danger)' },
};
export const statusMeta = status => STATUS_META[status] || STATUS_META.Proposed;

const AXES = [
    { key: 'relatedness', label: 'RELATEDNESS', icon: 'fa-users',            desc: 'The people who must act are named and aligned' },
    { key: 'possibility', label: 'POSSIBILITY', icon: 'fa-eye',              desc: 'There is a shared picture of the outcome' },
    { key: 'opportunity', label: 'OPPORTUNITY', icon: 'fa-map',              desc: 'Concrete paths are available' },
    { key: 'action',      label: 'ACTION',      icon: 'fa-person-running',   desc: 'Work is under way' },
    { key: 'completion',  label: 'COMPLETION',  icon: 'fa-flag-checkered',   desc: 'There is a way to verify and close' },
];
const AXIS_COLOR = { Clear: '#10b981', Warning: '#f59e0b', Blocked: '#ef4444' };

const COLLECTION_NAMES = {
    prerequisites: ['prerequisite', 'prerequisites'], stakeholders: ['stakeholder', 'stakeholders'],
    assumptions: ['assumption', 'assumptions'], resources: ['resource', 'resources'],
    criteria: ['criterion', 'criteria'], connections: ['connection', 'connections'],
};

const state = {
    cos: null, card: null, modal: null, history: [], busy: false,
    leaving: false,          // true while handing over to an element's workspace
    cache: new Map(),        // condition id -> { promise, at }: neighbours are fetched ahead
    hooks: { onOpenElement: null, onCosChanged: null },
};
const $ = id => document.getElementById(id);

/** Small DOM builder: el('div', {class: 'x', text: 'y'}, [children]) */
function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === 'text') node.textContent = value;
        else if (key === 'class') node.className = value;
        else if (key === 'style') node.style.cssText = value;
        else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
        else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of [].concat(children)) {
        if (child) node.append(child);
    }
    return node;
}
const icon = cls => el('i', { class: `fas ${cls}`, 'aria-hidden': 'true' });

async function api(url, options = {}) {
    let response;
    try {
        response = await fetch(url, options);
    } catch (e) {
        throw new Error("Couldn't reach the server. Check your connection and try again.");
    }
    let data = null;
    try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
    if (!response.ok || !data || data.success === false) {
        if (response.status === 413) throw new Error('That upload is larger than 25 MB.');
        throw new Error((data && data.error) || `The server returned an error (${response.status}).`);
    }
    return data;
}

function formatWhen(iso) {
    const date = new Date(iso);
    if (!iso || isNaN(date)) return '';
    return date.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}
function formatSize(bytes) {
    if (!bytes && bytes !== 0) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function showError(node, message) {
    node.textContent = message || '';
    node.classList.toggle('d-none', !message);
}

// ============================================================================
// Open / load
// ============================================================================

export function initCosWorkbench(hooks = {}) {
    Object.assign(state.hooks, hooks);
    const modalEl = $('cosWorkbenchModal');
    if (!modalEl) return;
    state.modal = new bootstrap.Modal(modalEl);

    modalEl.querySelectorAll('.cwb-tab').forEach(tab => {
        tab.addEventListener('click', () => showTab(tab.dataset.cwbTab));
        tab.addEventListener('keydown', onTabKeydown);
    });
    $('cwbConfirmBtn').addEventListener('click', confirmCondition);
    $('cwbPrev').addEventListener('click', () => stepCondition(-1));
    $('cwbNext').addEventListener('click', () => stepCondition(1));
    $('cwbRunDiagnostics').addEventListener('click', runDiagnostics);
    $('cwbDecisionForm').addEventListener('submit', recordDecision);
    $('cwbChatForm').addEventListener('submit', e => { e.preventDefault(); sendToAdvocate($('cwbChatInput').value); });
    $('cwbLinkForm').addEventListener('submit', addLink);
    $('cwbConditionText').addEventListener('click', e => {
        const pill = e.target.closest('[data-ce-id]');
        if (pill) openElement(pill.dataset.ceId, pill);
    });
    bindArrowKeys(modalEl, { prev: () => stepCondition(-1), next: () => stepCondition(1) });
    // Back on the roadmap: show where you were
    modalEl.addEventListener('hidden.bs.modal', () => { if (!state.leaving) pulseCard(state.card); });

    const dropzone = $('cwbDropzone');
    const fileInput = $('cwbFileInput');
    dropzone.addEventListener('click', () => fileInput.click());
    dropzone.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); } });
    ['dragenter', 'dragover'].forEach(type => dropzone.addEventListener(type, e => { e.preventDefault(); dropzone.classList.add('is-over'); }));
    ['dragleave', 'drop'].forEach(type => dropzone.addEventListener(type, e => { e.preventDefault(); dropzone.classList.remove('is-over'); }));
    dropzone.addEventListener('drop', e => { if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files); });
    fileInput.addEventListener('change', () => { if (fileInput.files.length) uploadFiles(fileInput.files); fileInput.value = ''; });
}

/** The conditions on the roadmap, in the order they are shown. */
function allConditionCards() {
    return [...document.querySelectorAll('.cos-card[data-cos-id]')];
}
const phaseColorOf = card => getComputedStyle(card).getPropertyValue('--row-phase-color').trim() || 'var(--aviation-teal)';
const cardText = card => (card.querySelector('.cos-content-display')?.textContent || '').replace(/\s+/g, ' ').trim();
const clip = (text, n = 90) => (text.length > n ? text.slice(0, n) + '…' : text);

/** Fetches a condition's record, reusing a recent request for the same one. */
function loadCondition(cosId) {
    const hit = state.cache.get(cosId);
    if (hit && Date.now() - hit.at < 20000) return hit.promise;
    const promise = api(`/api/cos/${cosId}`).then(data => data.cos);
    promise.catch(() => state.cache.delete(cosId));
    state.cache.set(cosId, { promise, at: Date.now() });
    return promise;
}
function prefetchNeighbours() {
    const cards = allConditionCards();
    const index = cards.indexOf(state.card);
    if (index === -1 || cards.length < 2) return;
    for (const delta of [-1, 1]) {
        loadCondition(cards[(index + delta + cards.length) % cards.length].dataset.cosId).catch(() => {});
    }
}

/** Header chevrons, the position count and the mini-map of the whole roadmap. */
function renderConditionNav() {
    const cards = allConditionCards();
    const index = cards.indexOf(state.card);
    const single = cards.length < 2 || index === -1;
    $('cwbPosition').textContent = single ? '' : `${index + 1} OF ${cards.length}`;
    for (const [id, delta, word, key] of [['cwbPrev', -1, 'Previous', '←'], ['cwbNext', 1, 'Next', '→']]) {
        const button = $(id);
        button.classList.toggle('d-none', single);
        if (single) continue;
        const target = cards[(index + delta + cards.length) % cards.length];
        button.title = `${word} condition: ${clip(cardText(target))} (${key})`;
        button.setAttribute('aria-label', button.title);
    }

    const map = $('cwbMap');
    map.classList.toggle('d-none', single);
    if (single) return;
    let lastPhaseItem = null;
    buildMiniMap(map, cards.map((card, i) => {
        const phaseItem = card.closest('.accordion-item');
        const gapBefore = lastPhaseItem !== null && phaseItem !== lastPhaseItem;
        lastPhaseItem = phaseItem;
        const status = card.dataset.status || 'Proposed';
        const phase = phaseItem?.querySelector('.phase-title-text')?.textContent.trim() || '';
        return {
            label: `${phase ? phase + ': ' : ''}${clip(cardText(card), 70)} (${statusMeta(status).label.toLowerCase()})`,
            color: phaseColorOf(card),
            filled: status === 'Completed' || status === 'Active',
            rejected: status === 'Rejected',
            current: i === index,
            gapBefore,
            onSelect: () => openCosWorkbench(card),
        };
    }), 'All conditions, by phase');
}

function stepCondition(delta) {
    const cards = allConditionCards();
    const index = cards.indexOf(state.card);
    if (index === -1 || cards.length < 2) return;
    openCosWorkbench(cards[(index + delta + cards.length) % cards.length]);
}

/**
 * Opens the workbench on a condition.
 * If it is already open on another condition this is a sideways step: the
 * header keeps its place while its colour moves to the new phase, and the
 * body slides in from the side it came from.
 * opts.instant shows it without Bootstrap's fade (used when arriving from an
 * element's workspace, where workspace_nav plays the motion instead).
 */
export async function openCosWorkbench(cosCard, opts = {}) {
    const modalEl = $('cosWorkbenchModal');
    if (!state.modal || !cosCard) return modalEl;
    const stepping = modalEl.classList.contains('show') && state.card && state.card !== cosCard;
    const cards = allConditionCards();
    const direction = stepping && cards.indexOf(cosCard) < cards.indexOf(state.card) ? 'back' : 'forward';

    state.card = cosCard;
    state.leaving = false;
    state.history = [];
    const token = (state.token = (state.token || 0) + 1);
    const superseded = () => state.token !== token;

    // The phase colour is resolved to a real colour so it can animate and tint
    const probe = el('span', { style: `color: ${phaseColorOf(cosCard)}; display: none` });
    modalEl.append(probe);
    modalEl.style.setProperty('--cwb-phase', getComputedStyle(probe).color);
    probe.remove();
    renderConditionNav();

    showError($('cwbError'), '');
    showError($('cwbEvidenceError'), '');
    showError($('cwbDecisionError'), '');
    $('cwbDecisionSaved').classList.add('d-none');
    $('cwbNotes').value = '';
    $('cwbChatInput').value = '';

    const request = loadCondition(cosCard.dataset.cosId);

    if (stepping) {
        // Keep the current condition on screen until the next one is ready
        setBusy(modalEl, true);
        $('cwbBody').classList.add('is-leaving');
    } else {
        state.cos = null;
        $('cwbPhaseLabel').textContent = '';
        $('cwbStatusPill').textContent = '';
        $('cwbStages').replaceChildren();
        $('cwbConfirmBtn').classList.add('d-none');
        $('cwbLoading').classList.remove('d-none');
        $('cwbBody').classList.add('d-none');
        $('cwbDecisionForm').classList.add('d-none');
        showTab('fulfillment');
        if (opts.instant) modalEl.classList.remove('fade');
        state.modal.show();
    }

    try {
        const cos = await request;
        if (superseded()) return modalEl;
        state.cache.delete(cos.id);              // what is shown may now change
        state.cos = cos;
        $('cwbLoading').classList.add('d-none');
        $('cwbBody').classList.remove('d-none', 'is-leaving');
        $('cwbDecisionForm').classList.remove('d-none');
        if (stepping) showTab('fulfillment');
        render();
        renderFeed();
        if (stepping) enter($('cwbBody'), direction);
        prefetchNeighbours();
    } catch (e) {
        if (superseded()) return modalEl;
        $('cwbLoading').classList.add('d-none');
        $('cwbBody').classList.add('d-none');
        $('cwbBody').classList.remove('is-leaving');
        $('cwbDecisionForm').classList.add('d-none');
        showError($('cwbError'), `This condition couldn't be loaded. ${e.message}`);
    } finally {
        if (!superseded()) setBusy(modalEl, false);
    }
    return modalEl;
}

/** Takes a fresh COS record from the server and updates the workbench and the card behind it. */
function applyCos(cos) {
    // Server responses that come from other endpoints may not carry element summaries
    state.cos = { ...state.cos, ...cos, elements: cos.elements || state.cos?.elements || [] };
    state.cache.delete(state.cos.id);
    render();
    if (state.hooks.onCosChanged && state.card) state.hooks.onCosChanged(state.card, state.cos);
    renderConditionNav();        // the mini-map shows status too
}

// ============================================================================
// Render
// ============================================================================

function render() {
    const cos = state.cos;
    if (!cos) return;
    const meta = statusMeta(cos.status);

    $('cwbConditionText').innerHTML = cos.content;       // sanitized server-side
    // Same header line as the element workspace: // PHASE | ID
    $('cwbPhaseLabel').replaceChildren(
        `// ${cos.phase ? cos.phase.toUpperCase() + ' PHASE' : 'NO PHASE'}`,
        el('span', { class: 'mx-2', text: '|' }),
        `ID: ${String(cos.id).split('-')[0].toUpperCase()}`,
    );
    renderStages(cos.status);

    const parties = (cos.accountable_party || '').split(',').map(p => p.trim()).filter(Boolean);
    $('cwbConditionMeta').replaceChildren(...[
        ...(parties.length
            ? parties.map(p => el('span', { class: 'cwb-meta-pill is-set' }, [icon('fa-user-circle'), p]))
            : [el('span', { class: 'cwb-meta-pill' }, [icon('fa-user-plus'), 'Nobody accountable yet'])]),
        el('span', { class: `cwb-meta-pill${cos.completion_date ? ' is-set' : ''}` },
            [icon('fa-calendar'), cos.completion_date ? `Target ${cos.completion_date}` : 'No target date']),
        cos.is_holographic ? el('span', { class: 'cwb-meta-pill' }, [icon('fa-wand-magic-sparkles'), 'AI suggestion, not yet confirmed']) : null,
    ].filter(Boolean));
    $('cwbConfirmBtn').classList.toggle('d-none', !cos.is_holographic);

    $('cwbStatus').value = STATUS_META[cos.status] ? cos.status : 'Proposed';
    $('cwbAccountable').value = cos.accountable_party || '';
    $('cwbDate').value = cos.completion_date || '';

    renderReadiness();
    renderElements();
    renderDiagnostics();
    renderEvidence();
    renderLedger();
    renderPrompts();
}

/** The lifecycle rail under the header: Draft, Verified, Solidified (or Rejected). */
function renderStages(status) {
    const stages = ['Proposed', 'Active', 'Completed'];
    const rejected = status === 'Rejected';
    const current = stages.indexOf(status);
    const nodes = [];
    stages.forEach((stage, i) => {
        if (i) nodes.push(el('div', { class: `ce-progress-connector${!rejected && i <= current ? ' is-done' : ''}` }));
        const cls = rejected ? '' : (i < current ? ' complete' : i === current ? ' active' : '');
        const label = statusMeta(stage).label;
        nodes.push(el('div', { class: `ce-progress-dot${cls}` }, el('span', { text: label.charAt(0) + label.slice(1).toLowerCase() })));
    });
    if (rejected) {
        nodes.push(el('div', { class: 'ce-progress-connector' }),
            el('div', { class: 'ce-progress-dot active is-rejected' }, el('span', { text: 'Rejected' })));
    }
    const rail = $('cwbStages');
    rail.replaceChildren(...nodes);
    rail.setAttribute('aria-label', `Status: ${statusMeta(status).label.toLowerCase()}`);
}

/** The checks a person would want answered before recording the condition as true. */
function readinessChecks(cos) {
    const elements = cos.elements || [];
    const mapped = elements.filter(e => e.mapped).length;
    const failing = elements.reduce((n, e) => n + e.criteria_failing, 0);
    const criteriaTotal = elements.reduce((n, e) => n + e.criteria_total, 0);
    const diag = cos.diagnostics || {};
    const ranDiagnostics = AXES.some(a => diag[a.key]);
    const blocked = AXES.filter(a => diag[a.key] === 'Blocked').map(a => a.label.toLowerCase());
    const evidence = cos.evidence || [];

    return [
        {
            state: cos.is_holographic ? 'open' : 'done',
            text: 'A person has confirmed the wording',
            hint: cos.is_holographic ? 'Still an unreviewed AI suggestion' : null,
        },
        {
            state: cos.accountable_party ? 'done' : 'open',
            text: 'Someone is accountable',
            hint: cos.accountable_party || 'Name a person or role below',
        },
        {
            state: elements.length === 0 ? 'unknown' : (mapped === elements.length ? 'done' : 'open'),
            text: 'Everything it depends on is mapped',
            hint: elements.length === 0 ? 'No elements are identified in this condition' : `${mapped} of ${elements.length} elements have something recorded`,
        },
        {
            // With no criteria defined there is nothing to pass, which is not the same as passing
            state: failing ? 'bad' : (criteriaTotal ? 'done' : 'unknown'),
            text: 'No criteria are failing',
            hint: failing ? `${failing} failing or blocked` : (criteriaTotal ? `${criteriaTotal} defined` : 'No criteria are defined in its elements'),
        },
        {
            state: evidence.length ? 'done' : 'open',
            text: 'Evidence is on file',
            hint: evidence.length ? `${evidence.length} item${evidence.length === 1 ? '' : 's'}` : 'Nothing attached yet',
            tab: 'evidence',
        },
        {
            state: !ranDiagnostics ? 'unknown' : (blocked.length ? 'bad' : 'done'),
            text: 'Nothing is blocked',
            hint: !ranDiagnostics ? 'Diagnostics have not been run' : (blocked.length ? `Blocked on ${blocked.join(', ')}` : null),
        },
    ];
}

function renderReadiness() {
    const checks = readinessChecks(state.cos);
    const done = checks.filter(c => c.state === 'done').length;
    const iconFor = { done: 'fa-circle-check', open: 'fa-circle', bad: 'fa-circle-xmark', unknown: 'fa-circle-question' };

    $('cwbReadinessScore').textContent = `${done} OF ${checks.length}`;
    const badge = $('cwbStatusPill');
    const rejected = state.cos.status === 'Rejected';
    badge.classList.toggle('is-rejected', rejected);
    badge.textContent = rejected ? 'Rejected' : (done === checks.length ? 'Ready to solidify' : `Readiness ${done} of ${checks.length}`);
    // The meter fills from the left: what is done, then what is wrong, then what is open
    const order = { done: 0, bad: 1 };
    const segments = [...checks].sort((a, b) => (order[a.state] ?? 2) - (order[b.state] ?? 2));
    $('cwbReadinessMeter').replaceChildren(...segments.map(c =>
        el('span', { class: c.state === 'done' ? 'is-done' : c.state === 'bad' ? 'is-bad' : '' })));
    $('cwbChecklist').replaceChildren(...checks.map(c => {
        const label = c.tab
            ? el('button', { type: 'button', text: c.text, onclick: () => showTab(c.tab) })
            : el('span', { text: c.text });
        const body = el('div', {}, [label, c.hint ? el('small', { text: c.hint }) : null]);
        const stateWord = { done: 'Done', open: 'Not yet', bad: 'Problem', unknown: 'Unknown' }[c.state];
        return el('li', { class: `is-${c.state}` }, [
            el('i', { class: `fas ${iconFor[c.state]}`, role: 'img', 'aria-label': stateWord }), body]);
    }));
}

function describeElement(element) {
    const parts = [];
    for (const [key, count] of Object.entries(element.counts || {})) {
        if (!count) continue;
        const [one, many] = COLLECTION_NAMES[key] || [key, key];
        parts.push(`${count} ${count === 1 ? one : many}`);
    }
    if (!parts.length) return element.has_details ? 'Summary written, nothing else recorded' : 'Nothing recorded yet';
    return parts.join(', ');
}

function renderElements() {
    const elements = state.cos.elements || [];
    const container = $('cwbElements');
    if (!elements.length) {
        $('cwbElementsSummary').textContent = '';
        container.replaceChildren(el('div', { class: 'cwb-empty', text:
            'This condition names no elements yet. Edit its wording to mention the people, resources or work it relies on, and they will appear here.' }));
        return;
    }
    $('cwbElementsSummary').textContent = `${elements.filter(e => e.mapped).length} OF ${elements.length} MAPPED`;
    container.replaceChildren(...elements.map(element => {
        const node = (window.NODES && window.NODES[element.node_type]) || {};
        let chip;
        if (element.criteria_failing) chip = el('span', { class: 'cwb-chip is-bad', text: `${element.criteria_failing} failing` });
        else if (element.mapped) chip = el('span', { class: 'cwb-chip is-mapped', text: 'Mapped' });
        else chip = el('span', { class: 'cwb-chip is-empty', text: 'Not started' });

        return el('button', {
            type: 'button', class: 'cwb-element', style: `--el-color: ${node.color || '#94a3b8'}`,
            onclick: event => openElement(element.id, event.currentTarget),
        }, [
            el('span', { class: 'cwb-element-icon' }, el('i', { class: node.icon || 'fa-solid fa-cube', 'aria-hidden': 'true' })),
            el('span', { style: 'min-width:0' }, [
                el('div', { class: 'cwb-element-name', text: element.label }),
                el('div', { class: 'cwb-element-detail', text: `${element.node_type} · ${describeElement(element)}` }),
            ]),
            chip,
            icon('fa-chevron-right'),
        ]);
    }));
}

function renderDiagnostics(errorMessage) {
    const diag = state.cos.diagnostics || {};
    const ran = AXES.some(a => diag[a.key]);
    const container = $('cwbDiagnostics');
    $('cwbRunDiagnostics').querySelector('span').textContent = ran ? 'Run again' : 'Run diagnostics';

    const axes = AXES.map(axis => {
        const value = diag[axis.key];
        return el('div', { class: 'cwb-axis', style: value ? `--axis: ${AXIS_COLOR[value] || '#94a3b8'}` : null }, [
            icon(axis.icon),
            el('div', { class: 'cwb-axis-name', text: axis.label }),
            el('div', { class: 'cwb-axis-state', text: value || 'Not assessed' }),
            el('div', { class: 'cwb-axis-desc', text: axis.desc }),
        ]);
    });
    let note = null;
    if (errorMessage) note = el('div', { class: 'cwb-diagnostics-note cwb-inline-error', role: 'alert', text: errorMessage });
    else if (!ran) note = el('div', { class: 'cwb-diagnostics-note', text: 'The Project Advocate rates five things that stall a condition, from what is recorded here.' });
    container.replaceChildren(...axes, note || '');
}

function renderEvidence() {
    const evidence = state.cos.evidence || [];
    $('cwbEvidenceCount').textContent = evidence.length;
    const list = $('cwbEvidenceList');
    if (!evidence.length) {
        list.replaceChildren(el('div', { class: 'cwb-empty', text:
            'No evidence yet. Add the document, photo, signed form or link that would convince someone else this condition is true.' }));
        return;
    }
    const cosId = state.cos.id;
    list.replaceChildren(...evidence.map(item => {
        const isFile = item.kind === 'file';
        const href = isFile ? `/api/cos/${cosId}/evidence/${encodeURIComponent(item.id)}` : item.url;
        const safeHref = isFile || /^https?:\/\//i.test(href || '') ? href : null;
        const name = safeHref
            ? el('a', { href: safeHref, text: item.name, target: isFile ? null : '_blank', rel: isFile ? null : 'noopener noreferrer' })
            : el('span', { text: item.name });
        const sub = [isFile ? formatSize(item.size) : 'Link', item.added_at ? `added ${formatWhen(item.added_at)}` : ''].filter(Boolean).join(' · ');
        return el('div', { class: 'cwb-evidence-item' }, [
            icon(isFile ? 'fa-file-lines' : 'fa-link'),
            el('div', { style: 'min-width:0' }, [
                el('div', { class: 'cwb-evidence-name' }, name),
                el('div', { class: 'cwb-evidence-sub', text: sub }),
            ]),
            safeHref ? el('a', { class: 'cwb-icon-btn', href: safeHref, target: isFile ? null : '_blank', rel: isFile ? null : 'noopener noreferrer',
                'aria-label': `${isFile ? 'Download' : 'Open'} ${item.name}` }, icon(isFile ? 'fa-download' : 'fa-arrow-up-right-from-square')) : el('span'),
            el('button', { type: 'button', class: 'cwb-icon-btn', 'aria-label': `Remove ${item.name}`, onclick: () => removeEvidence(item) }, icon('fa-trash')),
        ]);
    }));
}

function renderLedger() {
    const log = [...(state.cos.governance_log || [])].reverse();
    $('cwbLedgerCount').textContent = log.length;
    const list = $('cwbLedger');
    if (!log.length) {
        list.replaceChildren(el('li', { style: '--entry: #cbd5e1' }, [
            el('div', { class: 'cwb-ledger-what', text: 'No decisions recorded' }),
            el('div', { class: 'cwb-ledger-meta', text: 'Each decision you record below is kept here with its date, who is accountable, and the evidence on file at the time.' }),
        ]));
        return;
    }
    list.replaceChildren(...log.map(entry => {
        const meta = statusMeta(entry.status);
        const changed = entry.previous_status && entry.previous_status !== entry.status;
        const what = !entry.status ? 'Note added'
            : changed ? `${statusMeta(entry.previous_status).label} to ${meta.label}`
            : `Status kept at ${meta.label}`;
        const details = [];
        if (entry.accountable) details.push(`Accountable: ${entry.accountable}`);
        if (Array.isArray(entry.evidence) && entry.evidence.length) details.push(`Evidence on file: ${entry.evidence.join(', ')}`);
        if (entry.shoebox) details.push(String(entry.shoebox));
        return el('li', { style: `--entry: ${meta.color}` }, [
            el('div', { class: 'cwb-ledger-when', text: formatWhen(entry.timestamp).toUpperCase() }),
            el('div', { class: 'cwb-ledger-what', text: what }),
            entry.notes ? el('div', { class: 'cwb-ledger-note', text: entry.notes }) : null,
            details.length ? el('div', { class: 'cwb-ledger-meta', text: details.join(' · ') }) : null,
        ]);
    }));
}

// ============================================================================
// Tabs
// ============================================================================

function showTab(name) {
    document.querySelectorAll('#cosWorkbenchModal .cwb-tab').forEach(tab => {
        const active = tab.dataset.cwbTab === name;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
        $(tab.getAttribute('aria-controls')).classList.toggle('d-none', !active);
    });
}
function onTabKeydown(event) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    const tabs = [...document.querySelectorAll('#cosWorkbenchModal .cwb-tab')];
    const next = tabs[(tabs.indexOf(event.currentTarget) + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
    showTab(next.dataset.cwbTab);
    next.focus();
}

// ============================================================================
// Actions
// ============================================================================

function openElement(ceId, sourceEl = null) {
    if (!ceId || !state.card || !state.hooks.onOpenElement || state.leaving) return;
    const pill = [...state.card.querySelectorAll('[data-ce-id]')].find(p => p.dataset.ceId === ceId);
    if (!pill) return;
    // The element's workspace grows out of whatever was clicked
    const source = sourceEl?.getBoundingClientRect?.();
    const point = source ? { x: source.left + source.width / 2, y: source.top + source.height / 2 } : null;
    state.hooks.onOpenElement(pill, {
        fromEl: $('cosWorkbenchModal'), direction: 'deeper', point,
        onLeave: () => { state.leaving = true; },
    });
}

async function confirmCondition() {
    const button = $('cwbConfirmBtn');
    button.disabled = true;
    try {
        const data = await api(`/api/cos/${state.cos.id}/solidify`, { method: 'PUT' });
        applyCos(data.cos);
    } catch (e) {
        showError($('cwbDecisionError'), e.message);
    } finally {
        button.disabled = false;
    }
}

async function runDiagnostics() {
    const button = $('cwbRunDiagnostics');
    const label = button.querySelector('span');
    button.disabled = true;
    label.textContent = 'Assessing…';
    try {
        const data = await api(`/api/cos/${state.cos.id}/diagnose`, { method: 'POST' });
        state.cos.diagnostics = data.diagnostics;
        renderDiagnostics();
        renderReadiness();
        if (data.diagnostics.advocate_message) {
            // The server returns this as escaped text; show it as text
            const text = new DOMParser().parseFromString(data.diagnostics.advocate_message, 'text/html').documentElement.textContent;
            pushMessage('advocate', text);
        }
    } catch (e) {
        renderDiagnostics(`Diagnostics didn't run, so nothing here has changed. ${e.message}`);
    } finally {
        button.disabled = false;
    }
}

async function uploadFiles(fileList) {
    const dropzone = $('cwbDropzone');
    const errorNode = $('cwbEvidenceError');
    showError(errorNode, '');
    const files = [...fileList];
    const tooBig = files.find(f => f.size > 25 * 1024 * 1024);
    if (tooBig) return showError(errorNode, `"${tooBig.name}" is larger than 25 MB.`);

    const form = new FormData();
    files.forEach(file => form.append('files', file));
    dropzone.classList.add('is-busy');
    try {
        const data = await api(`/api/cos/${state.cos.id}/evidence`, { method: 'POST', body: form });
        applyCos(data.cos);
    } catch (e) {
        showError(errorNode, e.message);
    } finally {
        dropzone.classList.remove('is-busy');
    }
}

async function addLink(event) {
    event.preventDefault();
    const errorNode = $('cwbEvidenceError');
    const url = $('cwbLinkUrl').value.trim();
    showError(errorNode, '');
    if (!/^https?:\/\/\S+$/i.test(url)) return showError(errorNode, 'Enter a full link starting with http:// or https://');
    try {
        const data = await api(`/api/cos/${state.cos.id}/evidence`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url, name: $('cwbLinkName').value.trim() }),
        });
        $('cwbLinkUrl').value = '';
        $('cwbLinkName').value = '';
        applyCos(data.cos);
    } catch (e) {
        showError(errorNode, e.message);
    }
}

async function removeEvidence(item) {
    const errorNode = $('cwbEvidenceError');
    showError(errorNode, '');
    try {
        const data = await api(`/api/cos/${state.cos.id}/evidence/${encodeURIComponent(item.id)}`, { method: 'DELETE' });
        applyCos(data.cos);
    } catch (e) {
        showError(errorNode, e.message);
    }
}

async function recordDecision(event) {
    event.preventDefault();
    if (state.busy || !state.cos) return;
    const button = $('cwbDecisionBtn');
    const errorNode = $('cwbDecisionError');
    const saved = $('cwbDecisionSaved');
    showError(errorNode, '');
    saved.classList.add('d-none');

    const status = $('cwbStatus').value;
    const accountable = $('cwbAccountable').value.trim();
    const date = $('cwbDate').value;
    const notes = $('cwbNotes').value.trim();
    const cos = state.cos;
    const nothingChanged = status === cos.status && accountable === (cos.accountable_party || '')
        && date === (cos.completion_date || '') && !notes;
    if (nothingChanged) return showError(errorNode, 'Change something or add a note first.');

    state.busy = true;
    const buttonLabel = button.querySelector('span');
    button.disabled = true;
    buttonLabel.textContent = 'RECORDING…';
    try {
        // The accountable party and date are plain fields; the status change and note go on the ledger.
        if (accountable !== (cos.accountable_party || '') || date !== (cos.completion_date || '')) {
            await api(`/update_cos/${cos.id}`, {
                method: 'PUT', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ accountable_party: accountable, completion_date: date }),
            });
        }
        const data = await api(`/api/cos/${cos.id}/govern`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status, accountable, notes }),
        });
        $('cwbNotes').value = '';
        applyCos(data.cos);
        saved.classList.remove('d-none');
    } catch (e) {
        showError(errorNode, `The decision wasn't recorded. ${e.message}`);
    } finally {
        state.busy = false;
        button.disabled = false;
        buttonLabel.textContent = 'RECORD DECISION';
    }
}

// ============================================================================
// Advocate
// ============================================================================

function renderPrompts() {
    const cos = state.cos;
    const prompts = [];
    if (!cos.accountable_party) prompts.push('Who should be accountable for this?');
    if (!(cos.evidence || []).length) prompts.push('What evidence would prove this is true?');
    if ((cos.elements || []).some(e => !e.mapped)) prompts.push('Which element should I work on first?');
    prompts.push('What is the next step?');
    $('cwbPrompts').replaceChildren(...prompts.slice(0, 3).map(text =>
        el('button', { type: 'button', class: 'cwb-prompt', text, onclick: () => sendToAdvocate(text) })));
}

function renderFeed() {
    const feed = $('cwbFeed');
    const intro = el('div', { class: 'cwb-msg from-advocate', text:
        'As Project Advocate, my job is to get this condition fulfilled. I can help you work out who should own it, what would count as proof, and what to do next.' });
    feed.replaceChildren(intro, ...state.history.map(messageNode));
    feed.scrollTop = feed.scrollHeight;
}
function messageNode(message) {
    const cls = message.role === 'user' ? 'from-user' : `from-advocate${message.error ? ' is-error' : ''}`;
    return el('div', { class: `cwb-msg ${cls}`, text: message.content });
}
function pushMessage(role, content, extra = {}) {
    state.history.push({ role, content, ...extra });
    renderFeed();
}

async function sendToAdvocate(text) {
    const message = (text || '').trim();
    if (!message || !state.cos || state.chatting) return;
    const input = $('cwbChatInput');
    const send = $('cwbChatSend');
    const priorTurns = state.history.filter(m => !m.error).map(m => ({ role: m.role, content: m.content }));
    input.value = '';
    pushMessage('user', message);

    const typing = el('div', { class: 'cwb-msg from-advocate is-typing', text: 'Thinking…' });
    $('cwbFeed').append(typing);
    $('cwbFeed').scrollTop = $('cwbFeed').scrollHeight;
    state.chatting = true;
    send.disabled = true;
    const cosId = state.cos.id;
    try {
        const data = await api(`/api/cos/${cosId}/advocate`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, history: priorTurns }),
        });
        if (state.cos && state.cos.id === cosId) pushMessage('advocate', data.message);
    } catch (e) {
        if (state.cos && state.cos.id === cosId) pushMessage('advocate', `No answer came back. ${e.message}`, { error: true });
    } finally {
        state.chatting = false;
        send.disabled = false;
        typing.remove();
        input.focus();
    }
}
