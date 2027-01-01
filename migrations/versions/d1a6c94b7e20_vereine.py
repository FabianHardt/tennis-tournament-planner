"""Vereine als eigene Tabelle, mit Startbestand

Revision ID: d1a6c94b7e20
Revises: b5e82f1d6c37
Create Date: 2027-01-01 18:00:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd1a6c94b7e20'
down_revision = 'b5e82f1d6c37'
branch_labels = None
depends_on = None

# Name, Ort, Verband, Vereinsnummer, weitere Schreibweisen
STARTBESTAND = [
    ('ASG Altenkirchen', 'Altenkirchen', 'TVRP', '10002', ['Ask Altenkirchen']),
    ('BTC Blau-Weiss Kürten', 'Kürten-Forsten', 'TVM', '4128', ['BTC Blau- Weiß Kürten']),
    ('DJK Neumarkt', 'Neumarkt in der Oberpfalz', 'BTV', None, []),
    ('FTC Lichtenberg', 'Morsbach-Lichtenberg', 'TVM', '4414', []),
    ('TC 80 Gummersbach', 'Gummersbach', 'TVM', '4310', []),
    ('TC Blau-Gelb Nümbrecht', 'Nümbrecht', 'TVM', '4147', ['TC BG Nümbrecht']),
    ('TC Blau-Gold Kleineichen', 'Rösrath-Kleineichen', 'TVM', '4088', ['TC Kleineichen']),
    ('TC Drabenderhöhe', 'Wiehl', 'TVM', '4240', ['TC 77 Drabenderhöhe']),
    ('TC GW Freudenberg', 'Freudenberg', 'WTV', '5042179', []),
    ('TC GW Wermelskirchen', 'Wermelskirchen', 'TVM', '4252', []),
    ('TC Lese Grün-Weiss Köln', 'Köln', 'TVM', '2111', ['TC Lese Grün Weiß']),
    ('TC Lindlar', 'Lindlar', 'TVM', '4133', []),
    ('TC Wiehl', 'Wiehl', 'TVM', '4173', []),
    ('TC Wiehltal', 'Reichshof-Brüchermühle', 'TVM', '4152', []),
    ('TFB Bielstein', 'Wiehl', 'TVM', '4203', ['TF Bielstein', 'Tennisfreunde Bielstein']),
    ('TV Rosenthal 1899', 'Olpe', 'WTV', '5045550', ['TV Rosenthal']),
    ('TuS 06 Waldbröl', 'Waldbröl', 'TVM', '4167', []),
    ('VfL Gummersbach', 'Gummersbach', 'TVM', '4063', []),
]


def _schluessel(name):
    return ' '.join(name.casefold().split())


def upgrade():
    vereine = op.create_table('vereine',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('schluessel', sa.String(length=400), nullable=False),
        sa.Column('ort', sa.String(length=120), nullable=True),
        sa.Column('verband', sa.String(length=20), nullable=True),
        sa.Column('nummer', sa.String(length=20), nullable=True),
        sa.Column('herkunft', sa.String(length=20), nullable=False),
        sa.Column('geprueft', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('schluessel')
    )
    op.bulk_insert(vereine, [
        {'name': name, 'schluessel': _schluessel(name), 'ort': ort, 'verband': verband, 'nummer': nummer,
         'herkunft': 'Startbestand', 'geprueft': True}
        for name, ort, verband, nummer, _ in STARTBESTAND])
    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.add_column(sa.Column('verein_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_players_verein_id', 'vereine', ['verein_id'], ['id'])

    verbindung = op.get_bind()
    ids = {s: i for i, s in verbindung.execute(sa.select(vereine.c.id, vereine.c.schluessel))}
    for name, *_, schreibweisen in STARTBESTAND:
        ids.update({_schluessel(s): ids[_schluessel(name)] for s in schreibweisen})

    spieler = sa.table('players', sa.column('club_name', sa.String), sa.column('verein_id', sa.Integer))
    namen = verbindung.execute(sa.select(spieler.c.club_name).where(spieler.c.club_name.isnot(None))
                               .distinct().order_by(spieler.c.club_name)).scalars().all()
    for name in namen:
        schluessel = _schluessel(name)
        if not schluessel:
            continue
        if schluessel not in ids:
            ids[schluessel] = verbindung.execute(vereine.insert().values(
                name=' '.join(name.split()), schluessel=schluessel, herkunft='Übernahme',
                geprueft=False)).inserted_primary_key[0]
        verbindung.execute(spieler.update().where(spieler.c.club_name == name).values(verein_id=ids[schluessel]))

    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.drop_column('club_name')


def downgrade():
    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.add_column(sa.Column('club_name', sa.String(length=200), nullable=True))
    op.execute('UPDATE players SET club_name = (SELECT name FROM vereine WHERE vereine.id = players.verein_id)')
    with op.batch_alter_table('players', schema=None) as batch_op:
        batch_op.drop_constraint('fk_players_verein_id', type_='foreignkey')
        batch_op.drop_column('verein_id')
    op.drop_table('vereine')
