"""Ausgangsstand: alle Tabellen und das erste Turnier

Revision ID: c3f9a17e5b28
Revises:
Create Date: 2026-12-30 00:45:15.454156

"""
from datetime import datetime

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3f9a17e5b28'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    turniere = op.create_table('turniere',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('erstellt_am', sa.DateTime(), nullable=False),
        sa.Column('archiviert_am', sa.DateTime(), nullable=True),
        sa.Column('geoeffnet_am', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.bulk_insert(turniere, [{'erstellt_am': datetime.now()}])
    op.create_table('users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=120), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('rolle', sa.String(length=20), nullable=False),
        sa.Column('gesperrt_am', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username')
    )
    op.create_table('aenderungen',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('am', sa.DateTime(), nullable=False),
        sa.Column('konto_id', sa.Integer(), nullable=True),
        sa.Column('vorgang', sa.String(length=32), nullable=False),
        sa.Column('nimmt_zurueck', sa.String(length=32), nullable=True),
        sa.Column('art', sa.String(length=20), nullable=False),
        sa.Column('objekt_id', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('aktion', sa.String(length=12), nullable=False),
        sa.Column('vorher', sa.JSON(none_as_null=True), nullable=True),
        sa.Column('nachher', sa.JSON(none_as_null=True), nullable=True),
        sa.ForeignKeyConstraint(['konto_id'], ['users.id']),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id']),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('aenderungen', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_aenderungen_turnier_id'), ['turnier_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_aenderungen_vorgang'), ['vorgang'], unique=False)

    op.create_table('divisions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('color', sa.String(length=7), nullable=False),
        sa.Column('minimum_team_age', sa.Integer(), nullable=False),
        sa.Column('scoring_format', sa.String(length=30), nullable=False),
        sa.Column('ko_scoring_format', sa.String(length=30), nullable=True),
        sa.Column('discipline', sa.String(length=50), nullable=True),
        sa.Column('age_class', sa.String(length=30), nullable=True),
        sa.Column('ko_per_group', sa.Integer(), nullable=False),
        sa.Column('finale_start', sa.DateTime(), nullable=True),
        sa.Column('ko_grundlage', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id'], name='fk_divisions_turnier'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('turnier_id', 'name', name='uq_divisions_turnier_name')
    )
    op.create_table('settings',
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=64), nullable=False),
        sa.Column('value', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id']),
        sa.PrimaryKeyConstraint('turnier_id', 'key')
    )
    op.create_table('groups',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('ko_slots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('round_no', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(length=120), nullable=False),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('court', sa.String(length=120), nullable=True),
        sa.Column('team1_hint', sa.String(length=200), nullable=True),
        sa.Column('team2_hint', sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('players',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('first_name', sa.String(length=120), nullable=False),
        sa.Column('last_name', sa.String(length=120), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('birth_year', sa.Integer(), nullable=True),
        sa.Column('club_name', sa.String(length=200), nullable=True),
        sa.Column('mobile_phone', sa.String(length=50), nullable=True),
        sa.Column('discipline', sa.String(length=50), nullable=True),
        sa.Column('gender', sa.String(length=10), nullable=True),
        sa.Column('zuletzt_dabei', sa.Date(), nullable=False),
        sa.Column('loeschwunsch', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('anmeldungen',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('player1_id', sa.Integer(), nullable=False),
        sa.Column('player2_id', sa.Integer(), nullable=True),
        sa.Column('player3_id', sa.Integer(), nullable=True),
        sa.Column('bemerkung', sa.Text(), nullable=True),
        sa.Column('teamname', sa.String(length=200), nullable=True),
        sa.Column('erstellt_am', sa.DateTime(), nullable=False),
        sa.Column('geaendert_am', sa.DateTime(), nullable=True),
        sa.Column('geprueft_am', sa.DateTime(), nullable=True),
        sa.Column('abgemeldet_am', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['player1_id'], ['players.id']),
        sa.ForeignKeyConstraint(['player2_id'], ['players.id']),
        sa.ForeignKeyConstraint(['player3_id'], ['players.id']),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id'], name='fk_anmeldungen_turnier'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('freizeit_matches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('round_no', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('team1_player1_id', sa.Integer(), nullable=False),
        sa.Column('team1_player2_id', sa.Integer(), nullable=True),
        sa.Column('team2_player1_id', sa.Integer(), nullable=False),
        sa.Column('team2_player2_id', sa.Integer(), nullable=True),
        sa.Column('satz1score1', sa.Integer(), nullable=True),
        sa.Column('satz1score2', sa.Integer(), nullable=True),
        sa.Column('satz2score1', sa.Integer(), nullable=True),
        sa.Column('satz2score2', sa.Integer(), nullable=True),
        sa.Column('satz3score1', sa.Integer(), nullable=True),
        sa.Column('satz3score2', sa.Integer(), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('court', sa.String(length=120), nullable=True),
        sa.Column('result_type', sa.String(length=30), nullable=False),
        sa.Column('result_entered_at', sa.DateTime(), nullable=True),
        sa.Column('aufgerufen_am', sa.DateTime(), nullable=True),
        sa.Column('begonnen_am', sa.DateTime(), nullable=True),
        sa.Column('aufruf_platz', sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['team1_player1_id'], ['players.id']),
        sa.ForeignKeyConstraint(['team1_player2_id'], ['players.id']),
        sa.ForeignKeyConstraint(['team2_player1_id'], ['players.id']),
        sa.ForeignKeyConstraint(['team2_player2_id'], ['players.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('participations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('player_id', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=False),
        sa.Column('registered_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['player_id'], ['players.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('player_id', 'division_id', name='unique_participation')
    )
    op.create_table('player_availabilities',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('player_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('available_from', sa.Time(), nullable=True),
        sa.Column('available_until', sa.Time(), nullable=True),
        sa.ForeignKeyConstraint(['player_id'], ['players.id']),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id'], name='fk_player_availabilities_turnier'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('turnierteilnahmen',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('turnier_id', sa.Integer(), nullable=False),
        sa.Column('player_id', sa.Integer(), nullable=False),
        sa.Column('fee', sa.Float(), nullable=False),
        sa.Column('games_played', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['player_id'], ['players.id']),
        sa.ForeignKeyConstraint(['turnier_id'], ['turniere.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('turnier_id', 'player_id', name='uq_turnierteilnahme')
    )
    op.create_table('teams',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('player1_id', sa.Integer(), nullable=False),
        sa.Column('player2_id', sa.Integer(), nullable=False),
        sa.Column('player3_id', sa.Integer(), nullable=True),
        sa.Column('group_id', sa.Integer(), nullable=True),
        sa.Column('anmeldung_id', sa.Integer(), nullable=True),
        sa.Column('games_played', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['anmeldung_id'], ['anmeldungen.id'], name='fk_teams_anmeldung'),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['group_id'], ['groups.id']),
        sa.ForeignKeyConstraint(['player1_id'], ['players.id']),
        sa.ForeignKeyConstraint(['player2_id'], ['players.id']),
        sa.ForeignKeyConstraint(['player3_id'], ['players.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('matches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('round_no', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('team1_id', sa.Integer(), nullable=False),
        sa.Column('team2_id', sa.Integer(), nullable=False),
        sa.Column('satz1score1', sa.Integer(), nullable=True),
        sa.Column('satz1score2', sa.Integer(), nullable=True),
        sa.Column('satz2score1', sa.Integer(), nullable=True),
        sa.Column('satz2score2', sa.Integer(), nullable=True),
        sa.Column('satz3score1', sa.Integer(), nullable=True),
        sa.Column('satz3score2', sa.Integer(), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('court', sa.String(length=120), nullable=True),
        sa.Column('round_label', sa.String(length=120), nullable=True),
        sa.Column('is_ko', sa.Boolean(), nullable=False),
        sa.Column('result_type', sa.String(length=30), nullable=False),
        sa.Column('result_entered_at', sa.DateTime(), nullable=True),
        sa.Column('aufgerufen_am', sa.DateTime(), nullable=True),
        sa.Column('begonnen_am', sa.DateTime(), nullable=True),
        sa.Column('aufruf_platz', sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['team1_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['team2_id'], ['teams.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('swiss_matches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('round_no', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('team1_id', sa.Integer(), nullable=False),
        sa.Column('team2_id', sa.Integer(), nullable=True),
        sa.Column('satz1score1', sa.Integer(), nullable=True),
        sa.Column('satz1score2', sa.Integer(), nullable=True),
        sa.Column('satz2score1', sa.Integer(), nullable=True),
        sa.Column('satz2score2', sa.Integer(), nullable=True),
        sa.Column('satz3score1', sa.Integer(), nullable=True),
        sa.Column('satz3score2', sa.Integer(), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('court', sa.String(length=120), nullable=True),
        sa.Column('result_type', sa.String(length=30), nullable=False),
        sa.Column('result_entered_at', sa.DateTime(), nullable=True),
        sa.Column('aufgerufen_am', sa.DateTime(), nullable=True),
        sa.Column('begonnen_am', sa.DateTime(), nullable=True),
        sa.Column('aufruf_platz', sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id']),
        sa.ForeignKeyConstraint(['team1_id'], ['teams.id']),
        sa.ForeignKeyConstraint(['team2_id'], ['teams.id']),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('swiss_matches')
    op.drop_table('matches')
    op.drop_table('teams')
    op.drop_table('turnierteilnahmen')
    op.drop_table('player_availabilities')
    op.drop_table('participations')
    op.drop_table('freizeit_matches')
    op.drop_table('anmeldungen')
    op.drop_table('players')
    op.drop_table('ko_slots')
    op.drop_table('groups')
    op.drop_table('settings')
    op.drop_table('divisions')
    with op.batch_alter_table('aenderungen', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_aenderungen_vorgang'))
        batch_op.drop_index(batch_op.f('ix_aenderungen_turnier_id'))

    op.drop_table('aenderungen')
    op.drop_table('users')
    op.drop_table('turniere')
