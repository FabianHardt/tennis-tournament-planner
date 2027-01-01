"""LK, nuLiga-ID und Prüfdatum am Spieler

Revision ID: f4b71d9a2c63
Revises: e2c40b8f1a95
Create Date: 2027-01-01 22:30:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f4b71d9a2c63'
down_revision = 'e2c40b8f1a95'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lk', sa.Numeric(precision=3, scale=1, asdecimal=False), nullable=True))
        batch_op.add_column(sa.Column('nuliga_id', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('lk_geprueft_am', sa.Date(), nullable=True))


def downgrade():
    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.drop_column('lk_geprueft_am')
        batch_op.drop_column('nuliga_id')
        batch_op.drop_column('lk')
