// workspace_nav.js — moving between workspaces as one continuous surface
//
// The roadmap, a condition's workbench and an element's workspace are three
// levels of the same thing. This module makes travelling between them feel
// like movement rather than windows closing and opening:
//
//   forward / back   sideways, between siblings (next or previous)
//   deeper           into an element, growing from the thing that was clicked
//   up               back out to the condition
//
// The backdrop never flickers during a hop, the current workspace stays on
// screen until the next one is ready, and everything is instant for people
// who ask for reduced motion.

const OUT_MS = 140;
const IN_MS = 260;

export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

/** A slim progress line along the top of a workspace while the next one loads. */
export function setBusy(modalEl, on) {
    const content = modalEl?.querySelector('.modal-content');
    if (!content) return;
    let bar = content.querySelector(':scope > .ws-busy');
    if (on && !bar) {
        bar = document.createElement('div');
        bar.className = 'ws-busy';
        bar.setAttribute('role', 'progressbar');
        bar.setAttribute('aria-label', 'Loading');
        content.prepend(bar);
    } else if (!on && bar) {
        bar.remove();
    }
}

/** Plays the arrival motion on a workspace (or a part of one). */
export function enter(target, direction, point = null) {
    if (!target || reducedMotion()) return;
    if (point) {
        const rect = target.getBoundingClientRect();
        target.style.transformOrigin = `${point.x - rect.left}px ${point.y - rect.top}px`;
    }
    const cls = `ws-in-${direction}`;
    target.classList.remove(cls);
    void target.offsetWidth;                  // restart the animation if it is already there
    target.classList.add(cls);
    const done = () => { target.classList.remove(cls); target.style.transformOrigin = ''; };
    target.addEventListener('animationend', done, { once: true });
    setTimeout(done, IN_MS + 120);            // in case the animation never runs
}

/**
 * Replaces one open modal with another without the backdrop flickering.
 * `openNext` must show the next modal immediately (no Bootstrap fade) and
 * return its element.
 */
export async function swapModals(fromEl, direction, openNext, point = null) {
    const instance = fromEl && bootstrap.Modal.getInstance(fromEl);
    if (!instance || !fromEl.classList.contains('show')) {
        const nextEl = openNext();
        return nextEl;
    }
    const content = fromEl.querySelector('.modal-content');
    const animate = !reducedMotion();

    if (animate && content) {
        content.classList.add(`ws-out-${direction}`);
        await wait(OUT_MS);
    }

    return new Promise(resolve => {
        // While swapping, the backdrop is pinned so it neither fades nor doubles up
        document.body.classList.add('ws-swapping');
        const hadFade = fromEl.classList.contains('fade');
        fromEl.classList.remove('fade');

        fromEl.addEventListener('hidden.bs.modal', () => {
            content?.classList.remove(`ws-out-${direction}`);
            if (hadFade && fromEl.isConnected) fromEl.classList.add('fade');

            const nextEl = openNext();
            const settle = () => {
                enter(nextEl.querySelector('.modal-content'), direction, point);
                restoreFade(nextEl);
                // Let the pinned backdrop go once the new one is in place
                requestAnimationFrame(() => document.body.classList.remove('ws-swapping'));
                resolve(nextEl);
            };
            if (!nextEl) { document.body.classList.remove('ws-swapping'); return resolve(null); }
            if (nextEl.classList.contains('show')) settle();
            else nextEl.addEventListener('shown.bs.modal', settle, { once: true });
        }, { once: true });

        instance.hide();
    });
}

/**
 * A modal shown instantly was created without Bootstrap's fade. Give it back,
 * so that closing it normally later still fades out gracefully.
 */
function restoreFade(modalEl) {
    modalEl.classList.add('fade');
    try {
        const backdrop = bootstrap.Modal.getInstance(modalEl)?._backdrop;
        if (backdrop && backdrop._config) {
            backdrop._config.isAnimated = true;
            backdrop._getElement().classList.add('fade');
        }
    } catch (e) { /* cosmetic only: the backdrop will simply disappear instead of fading */ }
}

/** Returns modal HTML that Bootstrap will show without its own fade. */
export function withoutFade(modalHtml) {
    return modalHtml.replace(/class="modal fade /, 'class="modal ');
}

/**
 * Left / right arrow keys step between siblings while a workspace is open.
 * They are ignored while typing, and when a modifier key is held.
 */
export function bindArrowKeys(modalEl, { prev, next }) {
    const onKey = event => {
        if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
        const target = event.target;
        if (target.closest('input, textarea, select, [contenteditable="true"], [role="tab"], [role="textbox"]')) return;
        if (!modalEl.classList.contains('show')) return;
        event.preventDefault();
        (event.key === 'ArrowLeft' ? prev : next)();
    };
    modalEl.addEventListener('keydown', onKey);
    return () => modalEl.removeEventListener('keydown', onKey);
}

/** On returning to the roadmap: bring the card into view and mark it for a moment. */
export function pulseCard(card) {
    if (!card || !card.isConnected) return;
    const collapsed = card.closest('.accordion-collapse:not(.show)');
    if (collapsed && window.bootstrap) bootstrap.Collapse.getOrCreateInstance(collapsed, { toggle: false }).show();
    card.scrollIntoView({ block: 'center', behavior: reducedMotion() ? 'auto' : 'smooth' });
    card.classList.remove('ws-here');
    void card.offsetWidth;
    card.classList.add('ws-here');
    setTimeout(() => card.classList.remove('ws-here'), 1600);
}

/**
 * A row of dots, one per sibling, that shows where you are and jumps on click.
 * items: [{ label, color, icon?, filled?, current?, gapBefore?, onSelect }]
 */
export function buildMiniMap(container, items, ariaLabel) {
    container.replaceChildren();
    container.setAttribute('role', 'navigation');
    container.setAttribute('aria-label', ariaLabel);
    let currentNode = null;
    items.forEach(item => {
        const dot = document.createElement('button');
        dot.type = 'button';
        dot.className = 'ws-dot' + (item.current ? ' is-current' : '') + (item.filled ? ' is-filled' : '')
            + (item.icon ? ' has-icon' : '') + (item.gapBefore ? ' gap-before' : '') + (item.rejected ? ' is-rejected' : '');
        dot.style.setProperty('--dot', item.color || '#94a3b8');
        dot.title = item.label;
        dot.setAttribute('aria-label', item.label);
        if (item.current) dot.setAttribute('aria-current', 'true');
        if (item.icon) {
            const glyph = document.createElement('i');
            glyph.className = item.icon;
            glyph.setAttribute('aria-hidden', 'true');
            dot.append(glyph);
        }
        if (!item.current) dot.addEventListener('click', item.onSelect);
        container.append(dot);
        if (item.current) currentNode = dot;
    });
    // Keep the current dot in view when there are many
    if (currentNode && container.scrollWidth > container.clientWidth) {
        container.scrollLeft = currentNode.offsetLeft - container.clientWidth / 2;
    }
}
