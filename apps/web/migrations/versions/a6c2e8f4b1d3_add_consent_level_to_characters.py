"""add consent_level to characters

Revision ID: a6c2e8f4b1d3
Revises: 5d7e9a1c3b42
Create Date: 2026-12-14

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a6c2e8f4b1d3'
down_revision = '5d7e9a1c3b42'
branch_labels = None
depends_on = None


def _column_exists(table_name: str, column_name: str) -> bool:
    conn = op.get_bind()
    rows = conn.execute(sa.text(f'PRAGMA table_info("{table_name}")')).fetchall()
    return any(row[1] == column_name for row in rows)


def upgrade():
    # db.create_all() runs before migrations on boot, so a fresh database
    # already has the column; only add it to existing ones.
    if not _column_exists('characters', 'consent_level'):
        op.add_column(
            'characters',
            sa.Column('consent_level', sa.String(length=40), nullable=True, server_default=''),
        )


def downgrade():
    if _column_exists('characters', 'consent_level'):
        with op.batch_alter_table('characters') as batch_op:
            batch_op.drop_column('consent_level')
