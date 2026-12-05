"""add organization and project memberships

Revision ID: b7e4a1c2d3f4
Revises: 00d210b7f8f7
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = 'b7e4a1c2d3f4'
down_revision = '00d210b7f8f7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'organization_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('org_id', sa.String(), nullable=False),
        sa.Column('user_id', sa.String(), nullable=False),
        sa.Column('role', sa.String(), server_default='member', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.org_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('org_id', 'user_id'),
    )
    op.create_index(op.f('ix_organization_members_org_id'), 'organization_members', ['org_id'], unique=False)
    op.create_index(op.f('ix_organization_members_user_id'), 'organization_members', ['user_id'], unique=False)

    op.create_table(
        'project_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('prid', sa.String(), nullable=False),
        sa.Column('user_id', sa.String(), nullable=False),
        sa.Column('role', sa.String(), server_default='viewer', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['prid'], ['projects.prid'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('prid', 'user_id'),
    )
    op.create_index(op.f('ix_project_members_prid'), 'project_members', ['prid'], unique=False)
    op.create_index(op.f('ix_project_members_user_id'), 'project_members', ['user_id'], unique=False)

    op.add_column('user_sessions', sa.Column('active_org_id', sa.String(), nullable=True))
    op.create_index(op.f('ix_user_sessions_active_org_id'), 'user_sessions', ['active_org_id'], unique=False)
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.create_foreign_key(
            'fk_user_sessions_active_org', 'user_sessions', 'organizations',
            ['active_org_id'], ['org_id'], ondelete='SET NULL')
    op.execute(
        "INSERT INTO organization_members (org_id, user_id, role, created_at) "
        "SELECT org_id, id, 'member', CURRENT_TIMESTAMP FROM users "
        "WHERE org_id IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM organization_members m "
        "WHERE m.org_id = users.org_id AND m.user_id = users.id)")
    op.execute(
        "UPDATE user_sessions SET active_org_id = ("
        "SELECT org_id FROM users WHERE users.id = user_sessions.user_id) "
        "WHERE active_org_id IS NULL")


def downgrade() -> None:
    op.drop_index(op.f('ix_user_sessions_active_org_id'), table_name='user_sessions')
    op.drop_column('user_sessions', 'active_org_id')
    op.drop_index(op.f('ix_project_members_user_id'), table_name='project_members')
    op.drop_index(op.f('ix_project_members_prid'), table_name='project_members')
    op.drop_table('project_members')
    op.drop_index(op.f('ix_organization_members_user_id'), table_name='organization_members')
    op.drop_index(op.f('ix_organization_members_org_id'), table_name='organization_members')
    op.drop_table('organization_members')
