"""add background_stories to characters

Revision ID: b7d3f9a2c5e1
Revises: a6c2e8f4b1d3
Create Date: 2026-12-14

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7d3f9a2c5e1'
down_revision = 'a6c2e8f4b1d3'
branch_labels = None
depends_on = None


def _column_exists(table_name: str, column_name: str) -> bool:
    conn = op.get_bind()
    rows = conn.execute(sa.text(f'PRAGMA table_info("{table_name}")')).fetchall()
    return any(row[1] == column_name for row in rows)


def upgrade():
    # db.create_all() runs before migrations on boot, so a fresh database
    # already has the column; only add it to existing ones.
    if not _column_exists('characters', 'background_stories'):
        op.add_column('characters', sa.Column('background_stories', sa.Text(), nullable=True))


def downgrade():
    if _column_exists('characters', 'background_stories'):
        with op.batch_alter_table('characters') as batch_op:
            batch_op.drop_column('background_stories')
