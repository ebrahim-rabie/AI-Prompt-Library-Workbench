"""add workbench_presets table (Bonus FR-22)

Revision ID: c9e2a4b7d103
Revises: af53516f3258
Create Date: 2026-12-17 20:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c9e2a4b7d103'
down_revision = 'af53516f3258'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'workbench_presets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('prompt_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('values_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['prompt_id'], ['prompts.id'], name=op.f('fk_workbench_presets_prompt_id_prompts')),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_workbench_presets_user_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workbench_presets')),
        sa.UniqueConstraint('user_id', 'prompt_id', 'name', name='uq_workbench_presets_user_prompt_name'),
    )
    with op.batch_alter_table('workbench_presets', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_workbench_presets_prompt_id'), ['prompt_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_workbench_presets_user_id'), ['user_id'], unique=False)


def downgrade():
    with op.batch_alter_table('workbench_presets', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_workbench_presets_user_id'))
        batch_op.drop_index(batch_op.f('ix_workbench_presets_prompt_id'))
    op.drop_table('workbench_presets')
