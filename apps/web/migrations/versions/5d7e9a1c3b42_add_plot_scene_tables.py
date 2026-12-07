"""add plot scene tables

Revision ID: 5d7e9a1c3b42
Revises: 2b3c4d5e6f7a
Create Date: 2026-10-11

Written by hand: db.create_all() runs before Alembic on every boot, so on a
database that has already booted the new models these tables exist and
autogenerate proposes nothing. Each table is created only when absent.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '5d7e9a1c3b42'
down_revision = '2b3c4d5e6f7a'
branch_labels = None
depends_on = None


def _table_exists(name):
    conn = op.get_bind()
    return conn.execute(
        sa.text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
        {'t': name},
    ).fetchone() is not None


def upgrade():
    if not _table_exists('plots'):
        op.create_table(
            'plots',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('role_id', sa.String(32), nullable=False),
            sa.Column('name', sa.String(200), nullable=False, server_default=''),
            sa.Column('wiki_slug', sa.String(200), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_plots_role_id', 'plots', ['role_id'], unique=True)

    if not _table_exists('plot_scenes'):
        op.create_table(
            'plot_scenes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('guild_id', sa.String(32), nullable=False, server_default=''),
            sa.Column('channel_id', sa.String(32), nullable=False),
            sa.Column('start_message_id', sa.String(32), nullable=False, server_default=''),
            sa.Column('end_message_id', sa.String(32), nullable=True),
            sa.Column('status', sa.String(20), nullable=False, server_default='open'),
            sa.Column('opened_by_discord_id', sa.String(30), nullable=True, server_default=''),
            sa.Column('opened_at', sa.DateTime(), nullable=False),
            sa.Column('closed_by_discord_id', sa.String(30), nullable=True, server_default=''),
            sa.Column('closed_at', sa.DateTime(), nullable=True),
            sa.Column('participants_truncated', sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index('ix_plot_scenes_channel_id', 'plot_scenes', ['channel_id'])
        op.create_index('ix_plot_scenes_status', 'plot_scenes', ['status'])
        op.create_index('ix_plot_scenes_opened_at', 'plot_scenes', ['opened_at'])
        op.create_index(
            'uq_plot_scenes_open_channel',
            'plot_scenes',
            ['channel_id'],
            unique=True,
            sqlite_where=sa.text("status = 'open'"),
        )

    if not _table_exists('plot_scene_plots'):
        op.create_table(
            'plot_scene_plots',
            sa.Column('scene_id', sa.Integer(), sa.ForeignKey('plot_scenes.id'), primary_key=True),
            sa.Column('plot_id', sa.Integer(), sa.ForeignKey('plots.id'), primary_key=True),
        )
        op.create_index('ix_plot_scene_plots_plot_id', 'plot_scene_plots', ['plot_id'])

    if not _table_exists('plot_scene_participants'):
        op.create_table(
            'plot_scene_participants',
            sa.Column('scene_id', sa.Integer(), sa.ForeignKey('plot_scenes.id'), primary_key=True),
            sa.Column('discord_id', sa.String(30), primary_key=True),
            sa.Column('display_name', sa.String(100), nullable=False, server_default=''),
            sa.Column('message_count', sa.Integer(), nullable=False, server_default='0'),
        )


def downgrade():
    op.drop_table('plot_scene_participants')
    op.drop_table('plot_scene_plots')
    op.drop_table('plot_scenes')
    op.drop_table('plots')
