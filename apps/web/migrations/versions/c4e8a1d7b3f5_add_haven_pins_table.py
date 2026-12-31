"""add haven_pins table

Revision ID: c4e8a1d7b3f5
Revises: b7d3f9a2c5e1
Create Date: 2026-12-30

One private haven pin per character on the atlas (#497). Additive only: a new
table, nothing existing is changed, so the previous Cloud Run revision (still
serving while this runs) simply ignores it.

Guarded, because db.create_all() runs before Alembic on every boot: a database
that boots this code already has the table, and then this migration only has to be
recorded. DDL is not transactional on Turso, so a revision can be recorded without
its table (the next boot's create_all builds it) or the table can exist without the
revision (this returns, and Alembic records it).
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4e8a1d7b3f5'
down_revision = 'b7d3f9a2c5e1'
branch_labels = None
depends_on = None


def _table_exists(name):
    conn = op.get_bind()
    return conn.execute(
        sa.text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
        {'t': name},
    ).fetchone() is not None


def upgrade():
    if _table_exists('haven_pins'):
        return
    op.create_table(
        'haven_pins',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('character_id', sa.Integer(), nullable=False),
        sa.Column('lat', sa.Float(), nullable=False),
        sa.Column('lng', sa.Float(), nullable=False),
        sa.Column('label', sa.String(80), nullable=False),
        sa.Column('description', sa.String(300), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id']),
        sa.UniqueConstraint('character_id', name='uq_haven_pins_character_id'),
    )


def downgrade():
    if _table_exists('haven_pins'):
        op.drop_table('haven_pins')
