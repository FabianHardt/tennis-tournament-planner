"""Freilose der Endrunde bei drei Gruppen

Revision ID: a7d20c4e91f6
Revises: c3f9a17e5b28
Create Date: 2026-12-31 13:30:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a7d20c4e91f6'
down_revision = 'c3f9a17e5b28'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('divisions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ko_freilose', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('divisions', schema=None) as batch_op:
        batch_op.drop_column('ko_freilose')
