"""Rückzug am Team

Revision ID: e2c40b8f1a95
Revises: d1a6c94b7e20
Create Date: 2027-01-01 21:00:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e2c40b8f1a95'
down_revision = 'd1a6c94b7e20'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('teams', schema=None) as batch_op:
        batch_op.add_column(sa.Column('zurueckgezogen_am', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('ohne_endrunde', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    with op.batch_alter_table('teams', schema=None) as batch_op:
        batch_op.drop_column('ohne_endrunde')
        batch_op.drop_column('zurueckgezogen_am')
