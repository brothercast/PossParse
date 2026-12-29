# models.py
import uuid

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import (Column, String, ForeignKey, Text, Date, Integer,
                        Boolean, JSON, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

db = SQLAlchemy()

# Portable column types: native UUID/JSONB on PostgreSQL, CHAR(32)/JSON text on SQLite.
UuidType = Uuid(as_uuid=True)
JsonType = JSON().with_variant(JSONB(), 'postgresql')

PHASES = ['Discovery', 'Engagement', 'Action', 'Completion', 'Legacy']


def _empty_ce_data():
    return {
        "details_data": {},
        "prerequisites": [],
        "stakeholders": [],
        "assumptions": [],
        "resources": [],
        "connections": []
    }


class SSOL(db.Model):
    __tablename__ = 'ssol'
    id = Column(UuidType, primary_key=True, default=uuid.uuid4)

    # --- CORE IDENTITY ---
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # --- SCOPE & CONSTRAINTS (The MVP Project Container) ---
    domain = Column(String(100), nullable=True)     # Context for AI (e.g. "Bio-Tech")
    status = Column(String(50), default='Draft')    # Lifecycle (Draft, Active, Paused, Complete)
    owner = Column(String(255), nullable=True)      # The human champion
    target_date = Column(Date, nullable=True)       # The horizon/deadline
    system_data = Column(JsonType, nullable=True, default=dict)

    # --- METRICS ---
    integrity_score = Column(Integer, default=100)      # 0-100 Health Metric
    completion_percentage = Column(Integer, default=0)  # Derived from COS completion

    # --- RELATIONSHIPS ---
    cos = relationship('COS', back_populates='ssol', cascade="all, delete-orphan",
                       order_by='COS.position')

    def to_dict(self, include_cos=True):
        data = {
            'id': str(self.id),
            'title': self.title,
            'description': self.description,
            'domain': self.domain,
            'status': self.status,
            'owner': self.owner,
            'target_date': self.target_date.isoformat() if self.target_date else None,
            'integrity_score': self.integrity_score,
            'completion_percentage': self.completion_percentage,
            'system_data': dict(self.system_data or {}),
        }
        if include_cos:
            data['cos'] = [c.to_dict() for c in self.cos]
        return data


class COS(db.Model):
    __tablename__ = 'cos'
    id = Column(UuidType, primary_key=True, default=uuid.uuid4)
    content = Column(Text, nullable=False)

    # --- PLACEMENT ---
    # The roadmap phase this condition belongs to (one of PHASES) and its order
    # within the SSOL. Rows created before these columns existed have NULLs.
    phase = Column(String(50), nullable=True)
    position = Column(Integer, nullable=True)

    # --- STATUS TRACKING ---
    status = Column(String(50), nullable=False, default='Proposed')  # Proposed, Active, Complete, Verified
    is_holographic = Column(Boolean, nullable=False, default=True)   # AI suggestion awaiting human verification

    accountable_party = Column(String(255), nullable=True)
    completion_date = Column(Date, nullable=True)

    # --- PHASE DIAGNOSTICS ---
    # The Advocate's assessment of why action is blocked
    # (Relatedness, Possibility, Opportunity, Action, Completion)
    diagnostics = Column(JsonType, nullable=True, default=dict)

    # --- GOVERNANCE LOG ---
    # Ledger of status changes, artifacts/shoebox data, and accountable sign-offs
    governance_log = Column(JsonType, nullable=True, default=list)

    # --- EVIDENCE (the "Shoebox") ---
    # Files and links offered as proof that this condition is true:
    # [{id, kind: 'file'|'link', name, url?, stored_name?, size?, added_at}]
    evidence = Column(JsonType, nullable=True, default=list)

    ssol_id = Column(UuidType, ForeignKey('ssol.id'), nullable=False)
    ssol = relationship('SSOL', back_populates='cos')
    conditional_elements = relationship('CE', back_populates='cos', cascade="all, delete-orphan")

    def to_dict(self):
        return {
            'id': str(self.id),
            'content': self.content,
            'phase': self.phase,
            'position': self.position,
            'status': self.status,
            'is_holographic': self.is_holographic,
            'accountable_party': self.accountable_party,
            'completion_date': self.completion_date.isoformat() if self.completion_date else None,
            'diagnostics': self.diagnostics or {},
            'governance_log': self.governance_log or [],
            'evidence': [
                # stored_name is a server-side detail; the client downloads by id
                {k: v for k, v in item.items() if k != 'stored_name'}
                for item in (self.evidence or [])
            ],
            'ssol_id': str(self.ssol_id),
            'conditional_elements': [ce.to_dict() for ce in self.conditional_elements]
        }


class CE(db.Model):
    __tablename__ = 'ce'
    id = Column(UuidType, primary_key=True, default=uuid.uuid4)
    node_type = Column(String(50), nullable=False, default='Default')

    cos_id = Column(UuidType, ForeignKey('cos.id'), nullable=False)
    cos = relationship('COS', back_populates='conditional_elements')

    # --- THE STRATEGIC PAYLOAD ---
    # Stores the complete state of the Speculation Environment.
    # Initializing with all keys ensures the "Fresh Node" check in JS works reliably.
    data = Column(JsonType, nullable=False, default=_empty_ce_data)

    def to_dict(self):
        return {
            'id': str(self.id),
            'node_type': self.node_type,
            'cos_id': str(self.cos_id),
            'data': self.data
        }
