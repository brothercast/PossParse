# speculate.py
import re
import os
import html
import json
import uuid
from uuid import UUID
import logging
from bs4 import BeautifulSoup
from flask import current_app
from difflib import get_close_matches  # <--- CRITICAL IMPORT ADDED HERE

# Local Imports
from ce_nodes import NODES, get_valid_node_types
from ai_service import generate_chat_response_with_node_types, generate_json, parse_json_response
from models import db, SSOL, COS, CE, PHASES
from sanitize import sanitize_html, html_to_text
from datetime import date, datetime, timedelta, timezone

# --- Helper function to render a CE pill ---

# Comprehensive alias table: maps common AI hallucinations to correct CE types
CE_TYPE_ALIASES = {
    # Research aliases
    'research': 'Research', 'study': 'Research', 'analysis': 'Research',
    'feasibility': 'Research', 'feasibility study': 'Research',
    'market analysis': 'Research', 'data analysis': 'Research',
    'survey': 'Research', 'literature review': 'Research',
    'site analysis': 'Research', 'assessment': 'Research',
    'investigation': 'Research', 'evaluation': 'Research',
    # Risk aliases
    'risk': 'Risk', 'risk analysis': 'Risk', 'risk assessment': 'Risk',
    'threat': 'Risk', 'vulnerability': 'Risk', 'hazard': 'Risk',
    'contingency': 'Risk', 'mitigation': 'Risk',
    # Stakeholder aliases
    'stakeholder': 'Stakeholder', 'community': 'Stakeholder',
    'audience': 'Stakeholder', 'beneficiary': 'Stakeholder',
    'user': 'Stakeholder', 'customer': 'Stakeholder',
    'champion': 'Stakeholder', 'resident': 'Stakeholder',
    # Praxis aliases
    'praxis': 'Praxis', 'task': 'Praxis', 'operation': 'Praxis',
    'execution': 'Praxis', 'deployment': 'Praxis',
    'implementation': 'Praxis', 'pilot': 'Praxis',
    'prototype': 'Praxis', 'construction': 'Praxis',
    'installation': 'Praxis', 'launch': 'Praxis',
    # Environment aliases
    'environment': 'Environment', 'ecosystem': 'Environment',
    'habitat': 'Environment', 'climate': 'Environment',
    'sustainability': 'Environment', 'impact': 'Environment',
    'environmental': 'Environment',
    # Timeline aliases
    'timeline': 'Timeline', 'milestone': 'Timeline',
    'deadline': 'Timeline', 'schedule': 'Timeline',
    'roadmap': 'Timeline', 'phase': 'Timeline',
    # Advocacy aliases
    'advocacy': 'Advocacy', 'campaign': 'Advocacy',
    'marketing': 'Advocacy', 'outreach': 'Advocacy',
    'narrative': 'Advocacy', 'communication': 'Advocacy',
    'education': 'Advocacy', 'awareness': 'Advocacy',
    # Collaboration aliases
    'collaboration': 'Collaboration', 'partnership': 'Collaboration',
    'alliance': 'Collaboration', 'joint venture': 'Collaboration',
    'cooperation': 'Collaboration', 'network': 'Collaboration',
    'governance': 'Collaboration',
    # Legal aliases
    'legal': 'Legal', 'compliance': 'Legal', 'regulatory': 'Legal',
    'contract': 'Legal', 'permit': 'Legal', 'license': 'Legal',
    'zoning': 'Legal', 'regulation': 'Legal', 'policy': 'Legal',
    'intellectual property': 'Legal', 'ip': 'Legal',
    # Financial aliases
    'financial': 'Financial', 'finance': 'Financial',
    'budget': 'Financial', 'funding': 'Financial',
    'seed funding': 'Financial', 'investment': 'Financial',
    'revenue': 'Financial', 'cost': 'Financial',
    'grant': 'Financial', 'fundraising': 'Financial',
    'economic': 'Financial', 'pricing': 'Financial',
    # Technology aliases
    'technology': 'Technology', 'tech': 'Technology',
    'software': 'Technology', 'hardware': 'Technology',
    'platform': 'Technology', 'infrastructure': 'Technology',
    'api': 'Technology', 'app': 'Technology',
    'iot': 'Technology', 'automation': 'Technology',
    'digital': 'Technology', 'system': 'Technology',
    'iot monitoring': 'Technology', 'monitoring system': 'Technology',
    'crop health tracking': 'Technology', 'irrigation management': 'Technology',
    # Measurement aliases
    'measurement': 'Measurement', 'metric': 'Measurement',
    'kpi': 'Measurement', 'indicator': 'Measurement',
    'benchmark': 'Measurement',
    'reporting': 'Measurement', 'analytics': 'Measurement',
    'impact assessment': 'Measurement', 'impact measurement': 'Measurement',
    'baseline metric': 'Measurement', 'success metric': 'Measurement',
    'nutritional outcome': 'Measurement', 'outcome measurement': 'Measurement',
    # Common AI hallucinations (types the LLM invents despite instructions)
    'partnership': 'Collaboration', 'design': 'Praxis', 'planning': 'Praxis',
    'training': 'Advocacy', 'community engagement': 'Stakeholder',
    'data': 'Research', 'security': 'Risk', 'strategy': 'Praxis',
    'workforce': 'Stakeholder', 'talent': 'Stakeholder',
    'supply chain': 'Praxis', 'logistics': 'Praxis',
    'testing': 'Measurement', 'quality': 'Measurement',
    'branding': 'Advocacy', 'pr': 'Advocacy', 'public relations': 'Advocacy',
    'procurement': 'Financial', 'acquisition': 'Financial',
    'monitoring': 'Measurement', 'evaluation': 'Research',
    # System Physics keys that leak through as CE types (from baseline COS creation)
    'operator': 'Praxis', 'horizon': 'Timeline', 'budget': 'Financial',
    'directive': 'Legal', 'avoidance': 'Risk', 'scale': 'Praxis',
    'modality': 'Praxis', 'goal': 'Praxis',
}

def normalize_ce_type(raw_type: str) -> str:
    """
    Multi-tier normalization to prevent Default fallback.
    1. Exact match (case-insensitive)
    2. Alias table (common AI hallucinations)
    3. Keyword substring match (partial aliases)
    4. Fuzzy match (cutoff 0.7 — strict)
    5. Fallback to Default (should be rare)
    """
    if not raw_type: return 'Default'
    
    clean = raw_type.strip()
    
    # 1. Exact Match (Case Insensitive)
    valid_types = list(NODES.keys())
    key_map = {k.lower(): k for k in valid_types}
    if clean.lower() in key_map:
        return key_map[clean.lower()]
    
    # 2. Alias Table (full string, case insensitive)
    if clean.lower() in CE_TYPE_ALIASES:
        return CE_TYPE_ALIASES[clean.lower()]
    
    # 3. Keyword Substring Match (check if any alias keyword appears in the string)
    clean_lower = clean.lower()
    for alias, target in sorted(CE_TYPE_ALIASES.items(), key=lambda x: -len(x[0])):
        if alias in clean_lower:
            return target
    
    # 4. Fuzzy Match (strict cutoff)
    matches = get_close_matches(clean, valid_types, n=1, cutoff=0.7)
    if matches:
        if current_app:
            current_app.logger.info(f"Normalized Node Type (fuzzy): '{raw_type}' -> '{matches[0]}'")
        return matches[0]
        
    # 5. Fallback — log at WARNING so we can plug gaps
    if current_app:
        current_app.logger.warning(f"⚠ UNRESOLVED NODE TYPE '{raw_type}' -> Default. Consider adding an alias.")
    return 'Default'

def _render_ce_pill_html(ce_id: str, ce_type: str, ce_text: str) -> str:
    """
    Generates the Horizon-Style CE Capsule HTML.
    Handles case-insensitive lookup and fallbacks via normalization.
    """
    # Normalize the type first
    real_key = normalize_ce_type(ce_type)
    
    node_info = NODES.get(real_key, NODES['Default'])
    node_color = node_info.get('color', '#6c757d')
    node_icon = node_info.get('icon', 'fa-solid fa-cube')
    
    # Fallback Color Generator (for hallucinations that couldn't be normalized but still exist)
    if real_key == 'Default' and ce_type.lower() != 'default':
        hash_val = sum(ord(c) for c in ce_type)
        colors = ['#e91e63', '#9c27b0', '#673ab7', '#3f51b5', '#2196f3', '#009688', '#ff5722']
        node_color = colors[hash_val % len(colors)]
        node_icon = 'fa-solid fa-tag'
    
    return (
        f'<span class="ce-capsule" data-ce-id="{ce_id}" data-ce-type="{real_key}" '
        f'title="{real_key} Node" style="--node-color: {node_color};">'
        f'<i class="{node_icon}"></i>{html.escape(ce_text)}'
        f'</span>'
    )

# --- AI Analysis ---

async def analyze_cos(cos_content: str, cos_id: str = None) -> dict:
    """
    Analyzes COS content to identify CEs. Returns structured JSON for creation/updating.
    """
    node_types_str = ', '.join(get_valid_node_types())
    prompt = (
        f"Analyze the following Condition of Satisfaction (COS) text: '{cos_content}'. "
        "Identify ALL distinct Conditional Elements (CEs) within this text. "
        f"Valid NodeTypes: {node_types_str}. "
        "Return JSON with keys 'analyzed_cos_text' (original text with <ce type='Type'>Title</ce> tags) "
        "and 'identified_ces' (array of {text, type})."
    )
    messages = [{"role": "user", "content": prompt}]
    try:
        response_text = await generate_chat_response_with_node_types(messages, role='COS Analysis', task='Analyze COS')
        response_json = parse_json_response(response_text)
        return {
            'content_with_tags': response_json.get("analyzed_cos_text", cos_content),
            'identified_ces': response_json.get("identified_ces", [])
        }
    except Exception as e:
        current_app.logger.error(f"Error in analyze_cos: {e}", exc_info=True)
        # Fallback: return original text, no CEs detected
        return {'content_with_tags': html.escape(cos_content), 'identified_ces': []}


DIAGNOSTIC_AXES = ['relatedness', 'possibility', 'opportunity', 'action', 'completion']
DIAGNOSTIC_STATES = {'clear': 'Clear', 'warning': 'Warning', 'blocked': 'Blocked'}

async def diagnose_cos_breakdowns(cos_content: str, ce_context: list) -> dict:
    """
    The Advocate's read on why a Condition of Satisfaction is not moving.
    Returns one of Clear / Warning / Blocked for each of the five axes shown in
    the Govern panel, plus a short 'advocate_message' (plain text).
    Raises if the model does not answer, so the panel shows a failure instead
    of an invented diagnosis.
    """
    ce_lines = []
    for ce in ce_context or []:
        data = ce.get('data') or {}
        counts = ", ".join(
            f"{name}: {len(data.get(name) or [])}"
            for name in ('prerequisites', 'stakeholders', 'assumptions', 'resources', 'criteria')
        )
        details = data.get('details_data') or {}
        primary = next((str(v) for v in details.values() if v), '')
        ce_lines.append(f"- {ce.get('type')} node ({counts})" + (f" | {primary[:200]}" if primary else ""))
    ce_block = "\n".join(ce_lines) or "- (no elements attached yet)"

    prompt = f"""CONDITION OF SATISFACTION:
"{html_to_text(cos_content)}"

CONDITIONAL ELEMENTS ATTACHED TO IT:
{ce_block}

Assess where this condition is stuck, on five axes:
- relatedness: are the parties who must act identified and aligned?
- possibility: is there a shared, stated vision of the outcome?
- opportunity: are concrete paths and options available?
- action: is execution under way, or blocked?
- completion: is there a clear way to verify and close it?

Rate each axis "Clear", "Warning" or "Blocked". Base the ratings on what is actually recorded above: empty collections mean the work has not been mapped yet, which is a Warning, not a Blocked.

Return JSON: {{"relatedness": "...", "possibility": "...", "opportunity": "...", "action": "...", "completion": "...", "advocate_message": "2-3 plain-text sentences naming the weakest axis and one next step."}}"""

    parsed = await generate_json(
        prompt, "cos_diagnostics", temperature=0.3,
        system_instruction="You are the SSPEC Advocate. Be specific and brief. Plain text only, no HTML or markdown.",
    )
    if not isinstance(parsed, dict):
        raise ValueError("Diagnostics came back in an unexpected shape.")

    result = {axis: DIAGNOSTIC_STATES.get(str(parsed.get(axis, '')).strip().lower(), 'Warning')
              for axis in DIAGNOSTIC_AXES}
    result['advocate_message'] = html.escape(str(parsed.get('advocate_message', '')).strip())
    return result


# --- Shared helpers ---

def _as_uuid(value) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))

def _parse_date(value):
    """Accepts a date, an ISO 'YYYY-MM-DD' string, or empty. Returns a date or None."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None

def _empty_ce_data() -> dict:
    return {"details_data": {}, "prerequisites": [], "stakeholders": [], "assumptions": [], "resources": [], "connections": []}

def normalize_phase(phase):
    """Maps free text to one of PHASES (case-insensitive), or None."""
    if not phase:
        return None
    lookup = {p.lower(): p for p in PHASES}
    return lookup.get(str(phase).strip().lower())

def _coerce_content(content) -> str:
    if isinstance(content, dict):
        return content.get('text') or content.get('content') or json.dumps(content)
    return content if isinstance(content, str) else str(content)

def _pills_from_content(content: str, existing_by_text: dict = None):
    """
    Turns <ce type="...">text</ce> tags into rendered pills.
    Returns (html, new_ce_records, kept_ce_ids). When `existing_by_text` maps
    pill text -> existing CE id, a tag with the same text keeps that element
    (and all the data in it) instead of getting a new one.
    """
    soup = BeautifulSoup(sanitize_html(content), 'html.parser')
    new_records, kept_ids = [], set()
    remaining = {k: list(v) for k, v in (existing_by_text or {}).items()}

    for tag in soup.find_all('ce'):
        ce_text = tag.get_text().strip()
        if not ce_text:
            tag.unwrap()
            continue
        real_type = normalize_ce_type(tag.get('type', 'Default'))

        reusable = remaining.get(ce_text.lower())
        if reusable:
            ce_id = reusable.pop(0)
            kept_ids.add(ce_id)
        else:
            ce_id = uuid.uuid4()
            new_records.append({'id': ce_id, 'node_type': real_type, 'data': _empty_ce_data()})

        pill_html = _render_ce_pill_html(str(ce_id), real_type, ce_text)
        tag.replace_with(BeautifulSoup(pill_html, 'html.parser'))

    return str(soup), new_records, kept_ids


# --- SSOL Operations ---

def create_ssol(title: str, description: str, domain: str = None, system_data: dict = None) -> str:
    """Creates the SSOL container, with its System Physics saved at creation."""
    system_data = dict(system_data or {})

    # MVP Rule: default Horizon of 1 year from creation unless a real date was given
    target_date = _parse_date(system_data.get('HORIZON')) or (date.today() + timedelta(days=365))

    ssol = SSOL(
        id=uuid.uuid4(),
        title=title or 'Untitled',
        description=description,
        domain=domain,
        status='Active',
        target_date=target_date,
        owner=system_data.get('OPERATOR') or None,
        integrity_score=100,
        completion_percentage=0,
        system_data=system_data,
    )
    db.session.add(ssol)
    db.session.commit()
    return str(ssol.id)

def get_ssol_by_id(ssol_id, include_cos=False):
    """Returns the SSOL as a dict (with 'system_data'), or None."""
    try:
        ssol = db.session.get(SSOL, _as_uuid(ssol_id))
    except (ValueError, AttributeError, TypeError):
        return None
    return ssol.to_dict(include_cos=include_cos) if ssol else None

def update_ssol(ssol_id, system_updates: dict = None, **columns) -> bool:
    """
    Merges `system_updates` into system_data and sets any of the plain columns
    (title, description, owner, target_date, status). Returns False if not found.
    """
    ssol = db.session.get(SSOL, _as_uuid(ssol_id))
    if not ssol:
        return False
    if system_updates:
        # JSON columns only register a change when reassigned
        merged = dict(ssol.system_data or {})
        merged.update(system_updates)
        ssol.system_data = merged
    for key, value in columns.items():
        if key not in ('title', 'description', 'owner', 'target_date', 'status', 'domain'):
            raise ValueError(f"Cannot update SSOL field '{key}'")
        if key == 'target_date':
            value = _parse_date(value)
            if value is None:
                continue
        setattr(ssol, key, value)
    db.session.commit()
    return True

# --- COS Operations ---

def create_cos(ssol_id, content, status: str = 'Proposed', accountable_party: str = None,
               completion_date=None, phase: str = None, commit: bool = True) -> dict:
    """
    Creates a Condition of Satisfaction and one CE per <ce> tag in its content.
    Pass commit=False when creating many in a row, then commit once.
    """
    ssol_uuid = _as_uuid(ssol_id)
    content_with_pills, ce_records, _ = _pills_from_content(_coerce_content(content))

    last_position = db.session.query(db.func.max(COS.position)).filter(COS.ssol_id == ssol_uuid).scalar()
    cos = COS(
        id=uuid.uuid4(),
        content=content_with_pills,
        status=status or 'Proposed',
        ssol_id=ssol_uuid,
        phase=normalize_phase(phase),
        position=(last_position if last_position is not None else -1) + 1,
        accountable_party=accountable_party or None,
        completion_date=_parse_date(completion_date),
    )
    db.session.add(cos)
    for rec in ce_records:
        db.session.add(CE(id=rec['id'], node_type=rec['node_type'], cos_id=cos.id, data=rec['data']))

    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return cos.to_dict()

COS_EDITABLE_FIELDS = {'status', 'accountable_party', 'completion_date', 'diagnostics', 'phase'}

async def update_cos_by_id(cos_id, updated_data: dict) -> dict:
    """
    Updates a COS. When 'content' changes it is re-analyzed for CEs; elements
    whose pill text is still present keep their id and data, the rest are
    removed and new ones are created.
    """
    try:
        cos_uuid = _as_uuid(cos_id)
        cos = db.session.get(COS, cos_uuid)
        if not cos:
            return {'success': False, 'message': 'COS not found', 'status_code': 404}

        new_content = updated_data.get('content')
        if new_content is not None:
            new_content = _coerce_content(new_content)
            # Don't hold a transaction open across the model call
            old_content = cos.content
            db.session.rollback()
            analysis = await analyze_cos(html_to_text(new_content), str(cos_uuid))
            cos = db.session.get(COS, cos_uuid)
            if not cos:
                return {'success': False, 'message': 'COS not found', 'status_code': 404}

            existing_ids = {str(ce.id): ce.id for ce in cos.conditional_elements}
            existing_by_text = {}
            for pill in BeautifulSoup(old_content or '', 'html.parser').select('[data-ce-id]'):
                ce_id = existing_ids.get(pill.get('data-ce-id'))
                if ce_id:
                    existing_by_text.setdefault(pill.get_text().strip().lower(), []).append(ce_id)

            content_with_pills, ce_records, kept_ids = _pills_from_content(analysis['content_with_tags'], existing_by_text)
            cos.content = content_with_pills
            for ce in list(cos.conditional_elements):
                if ce.id not in kept_ids:
                    db.session.delete(ce)
            for rec in ce_records:
                db.session.add(CE(id=rec['id'], node_type=rec['node_type'], cos_id=cos_uuid, data=rec['data']))

        previous_status = cos.status
        for key in COS_EDITABLE_FIELDS & set(updated_data):
            value = updated_data[key]
            if key == 'completion_date':
                value = _parse_date(value)
            elif key == 'phase':
                value = normalize_phase(value)
                if value is None:
                    continue
            elif key == 'accountable_party':
                value = (value or '').strip() or None
            elif key == 'status' and not value:
                continue
            setattr(cos, key, value)

        if cos.status != previous_status and cos.status in ('Active', 'Completed'):
            cos.is_holographic = False   # a person moving it forward has reviewed it
        if cos.status != previous_status:
            # Status changed outside the workbench (the card's status block or
            # edit panel). It still belongs on the ledger.
            cos.governance_log = list(cos.governance_log or []) + [{
                'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
                'status': cos.status,
                'previous_status': previous_status,
                'accountable': cos.accountable_party,
                'notes': None,
                'evidence': [item.get('name') for item in (cos.evidence or []) if item.get('name')],
            }]

        db.session.commit()
        return {'success': True, 'cos': cos.to_dict(), 'status_code': 200}

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating COS {cos_id}: {e}", exc_info=True)
        return {'success': False, 'message': str(e), 'status_code': 500}


def get_cos_by_id(cos_id):
    cos = db.session.get(COS, _as_uuid(cos_id))
    return cos.to_dict() if cos else None

def list_cos_for_ssol(ssol_id) -> list:
    rows = (db.session.query(COS)
            .filter(COS.ssol_id == _as_uuid(ssol_id))
            .order_by(COS.position.is_(None), COS.position)
            .all())
    return [c.to_dict() for c in rows]

def delete_cos_by_id(cos_id) -> bool:
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return False
    db.session.delete(cos)  # cascades to its CEs
    db.session.commit()
    return True

def record_governance_decision(cos_id, entry: dict, status: str = None, accountable: str = None):
    """Appends an entry to the COS governance log. Returns the COS dict, or None if not found."""
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None
    entry = dict(entry)
    entry['previous_status'] = cos.status
    # What was on file when the decision was made, so the ledger stays true
    # even if evidence is added or removed afterwards.
    entry['evidence'] = [item.get('name') for item in (cos.evidence or []) if item.get('name')]
    cos.governance_log = list(cos.governance_log or []) + [entry]
    if status:
        if status != cos.status and status in ('Active', 'Completed'):
            cos.is_holographic = False   # a person moving it forward has reviewed it
        cos.status = status
    if accountable:
        cos.accountable_party = accountable
    db.session.commit()
    return cos.to_dict()

def solidify_cos(cos_id):
    """Marks a holographic (AI-suggested) condition as human-verified. Returns the COS dict or None."""
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None
    was_unreviewed, previous_status = cos.is_holographic, cos.status
    cos.is_holographic = False
    if cos.status == 'Proposed':
        cos.status = 'Active'
    if was_unreviewed or cos.status != previous_status:
        cos.governance_log = list(cos.governance_log or []) + [{
            'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
            'status': cos.status,
            'previous_status': previous_status,
            'accountable': cos.accountable_party,
            'notes': 'Wording confirmed by a person.',
            'evidence': [item.get('name') for item in (cos.evidence or []) if item.get('name')],
        }]
    db.session.commit()
    return cos.to_dict()

# --- COS Workbench ---

FAILING_CRITERIA = ('Fail', 'Blocked', 'Violated')
CE_COLLECTIONS = ('prerequisites', 'stakeholders', 'assumptions', 'resources', 'criteria', 'connections')

def _element_summary(ce: CE, label: str) -> dict:
    data = ce.data or {}
    counts = {name: len(data.get(name) or []) for name in CE_COLLECTIONS}
    criteria = [c for c in (data.get('criteria') or []) if isinstance(c, dict)]
    has_details = any(str(v).strip() for v in (data.get('details_data') or {}).values() if v is not None)
    return {
        'id': str(ce.id),
        'node_type': ce.node_type,
        'label': label,
        'counts': counts,
        'has_details': has_details,
        # "Mapped" means someone (or the engine) has put something in the element's workspace
        'mapped': has_details or any(counts.values()),
        'criteria_total': len(criteria),
        'criteria_failing': sum(1 for c in criteria if c.get('status') in FAILING_CRITERIA),
    }

def get_cos_workbench(cos_id):
    """
    Everything the Condition workbench shows for one COS: the condition itself,
    its ledger, evidence and diagnostics, and a summary of each element under it.
    Returns None if the COS does not exist.
    """
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None
    labels = {}
    for pill in BeautifulSoup(cos.content or '', 'html.parser').select('[data-ce-id]'):
        labels[pill.get('data-ce-id')] = pill.get_text().strip()

    payload = cos.to_dict()
    payload.pop('conditional_elements', None)
    payload['content'] = sanitize_html(cos.content)
    payload['text'] = html_to_text(cos.content)
    payload['elements'] = [
        _element_summary(ce, labels.get(str(ce.id)) or ce.node_type)
        for ce in sorted(cos.conditional_elements, key=lambda c: list(labels).index(str(c.id)) if str(c.id) in labels else len(labels))
    ]
    return payload

def add_evidence(cos_id, items: list):
    """Appends evidence records to a COS. Returns the COS dict, or None if not found."""
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None
    stamped = []
    for item in items:
        record = dict(item)
        record['id'] = uuid.uuid4().hex[:12]
        record['added_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
        stamped.append(record)
    cos.evidence = list(cos.evidence or []) + stamped
    db.session.commit()
    return cos.to_dict()

def get_evidence_record(cos_id, evidence_id: str):
    """The full stored record (including stored_name) for one piece of evidence, or None."""
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None
    return next((dict(item) for item in (cos.evidence or []) if item.get('id') == evidence_id), None)

def remove_evidence(cos_id, evidence_id: str):
    """Removes one evidence record. Returns (cos_dict, removed_record); both None if not found."""
    cos = db.session.get(COS, _as_uuid(cos_id))
    if not cos:
        return None, None
    removed = next((item for item in (cos.evidence or []) if item.get('id') == evidence_id), None)
    if removed is None:
        return None, None
    cos.evidence = [item for item in cos.evidence if item.get('id') != evidence_id]
    db.session.commit()
    return cos.to_dict(), dict(removed)

# --- CE Operations ---

def get_ce_by_id(ce_id):
    ce = db.session.get(CE, _as_uuid(ce_id))
    return ce.to_dict() if ce else None

def update_ce_by_id(ce_id, ce_data: dict) -> bool:
    ce = db.session.get(CE, _as_uuid(ce_id))
    if not ce:
        return False
    ce.data = ce_data
    db.session.commit()
    return True

def create_ce(node_type: str, cos_id, data: dict = None) -> str:
    ce = CE(id=uuid.uuid4(), node_type=normalize_ce_type(node_type), cos_id=_as_uuid(cos_id),
            data=data if data is not None else _empty_ce_data())
    db.session.add(ce)
    db.session.commit()
    return str(ce.id)

def delete_ce_by_id(ce_id) -> bool:
    ce = db.session.get(CE, _as_uuid(ce_id))
    if not ce:
        return False
    db.session.delete(ce)
    db.session.commit()
    return True
