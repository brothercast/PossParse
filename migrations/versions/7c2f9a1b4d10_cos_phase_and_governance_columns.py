"""COS phase/position, and the governance columns that were added by hand

Adds cos.phase, cos.position and cos.evidence, and brings cos.is_holographic,
cos.diagnostics and cos.governance_log under migration control. Those three
were previously added with one-off scripts, so each column is only created if
it is not already there.

Revision ID: 7c2f9a1b4d10
Revises: 4948e08e3637
Create Date: 2026-12-28

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '7c2f9a1b4d10'
down_revision = '4948e08e3637'
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def _existing_columns(table):
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade():
    existing = _existing_columns('cos')
    new_columns = [
        sa.Column('phase', sa.String(length=50), nullable=True),
        sa.Column('position', sa.Integer(), nullable=True),
        sa.Column('is_holographic', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('diagnostics', JSON_TYPE, nullable=True),
        sa.Column('governance_log', JSON_TYPE, nullable=True),
        sa.Column('evidence', JSON_TYPE, nullable=True),
    ]
    with op.batch_alter_table('cos', schema=None) as batch_op:
        for column in new_columns:
            if column.name not in existing:
                batch_op.add_column(column)

    if 'system_data' not in _existing_columns('ssol'):
        with op.batch_alter_table('ssol', schema=None) as batch_op:
            batch_op.add_column(sa.Column('system_data', JSON_TYPE, nullable=True))


def downgrade():
    # Only the columns this revision introduced. The governance columns held
    # data before it, so they are left in place.
    with op.batch_alter_table('cos', schema=None) as batch_op:
        batch_op.drop_column('evidence')
        batch_op.drop_column('position')
        batch_op.drop_column('phase')
