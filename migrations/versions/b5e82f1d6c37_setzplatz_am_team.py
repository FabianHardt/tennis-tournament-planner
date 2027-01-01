"""Setzplatz am Team

Revision ID: b5e82f1d6c37
Revises: a7d20c4e91f6
Create Date: 2027-01-01 16:30:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b5e82f1d6c37'
down_revision = 'a7d20c4e91f6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('teams', schema=None) as batch_op:
        batch_op.add_column(sa.Column('setzplatz', sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table('teams', schema=None) as batch_op:
        batch_op.drop_column('setzplatz')
