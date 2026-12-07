"""add project task categories

Revision ID: c8f1d2e3a4b5
Revises: b7e4a1c2d3f4
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = 'c8f1d2e3a4b5'
down_revision = 'b7e4a1c2d3f4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'projects',
        sa.Column(
            'categories_json', sa.Text(), server_default='[]',
            nullable=False))


def downgrade() -> None:
    op.drop_column('projects', 'categories_json')
