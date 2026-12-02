"""report scope and template library

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02 13:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('reports') as batch:
        batch.add_column(sa.Column('scope', sa.String(length=16), nullable=False, server_default='portfolio'))
        batch.add_column(sa.Column('use_case_id', sa.String(length=36), nullable=True))
        batch.create_foreign_key('fk_reports_use_case_id', 'use_cases', ['use_case_id'], ['id'], ondelete='SET NULL')
    op.create_table('report_templates',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('description', sa.String(length=400), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('filename', sa.String(length=256), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('slot_count', sa.Integer(), nullable=False),
    sa.Column('uploaded_by', sa.String(length=256), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )


def downgrade() -> None:
    op.drop_table('report_templates')
    with op.batch_alter_table('reports') as batch:
        batch.drop_constraint('fk_reports_use_case_id', type_='foreignkey')
        batch.drop_column('use_case_id')
        batch.drop_column('scope')
