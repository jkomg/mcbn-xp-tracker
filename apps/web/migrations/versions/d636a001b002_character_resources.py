"""Add current resources and durable operation receipts.

Revision ID: d636a001b002
Revises: b7d3f9a2c5e1
"""
from alembic import op
import sqlalchemy as sa

revision = 'd636a001b002'
down_revision = 'b7d3f9a2c5e1'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    if not sa.inspect(conn).has_table('character_resources'):
        op.create_table('character_resources',
            sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), primary_key=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            *[sa.Column(name, sa.Integer(), nullable=False)
              for name in ('hunger', 'superficial', 'aggravated', 'stains', 'revision')])
    if not sa.inspect(conn).has_table('character_resource_operations'):
        op.create_table('character_resource_operations',
            sa.Column('operation_id', sa.String(100), primary_key=True),
            sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), nullable=False),
            sa.Column('actor', sa.String(100), nullable=False),
            sa.Column('fingerprint', sa.Text(), nullable=False),
            sa.Column('result', sa.Text(), nullable=False))


def downgrade():
    op.drop_table('character_resource_operations')
    op.drop_table('character_resources')
