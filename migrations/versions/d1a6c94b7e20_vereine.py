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
    ('ASC Loope', 'Engelskirchen-Loope', 'TVM', '4247', []),
    ('ASG Altenkirchen', 'Altenkirchen', 'TVRP', '10002', ['Ask Altenkirchen']),
    ('BTC Blau-Weiss Kürten', 'Kürten-Forsten', 'TVM', '4128', ['BTC Blau- Weiß Kürten']),
    ('Dabringhauser Turnverein 1878', 'Wermelskirchen', 'TVM', '4393', []),
    ('DJK Neumarkt', 'Neumarkt in der Oberpfalz', 'BTV', None, []),
    ('FTC Lichtenberg', 'Morsbach-Lichtenberg', 'TVM', '4414', []),
    ('SSV Dhünn', 'Wermelskirchen', 'TVM', '4434', []),
    ('SV 02/29 Morsbach', 'Morsbach', 'TVM', '4140', []),
    ('SV Bechen', 'Kürten-Bechen', 'TVM', '4016', []),
    ('SV Blau-Weiss Hand', 'Bergisch Gladbach', 'TVM', '4232', []),
    ('SV Eintracht Hohkeppel', 'Lindlar', 'TVM', '4220', []),
    ('SV Frielingsdorf', 'Lindlar', 'TVM', '4273', []),
    ('SV Refrath/Frankenforst', 'Bergisch Gladbach', 'TVM', '4018', []),
    ('TC 80 Gummersbach', 'Gummersbach', 'TVM', '4310', []),
    ('TC Berg.-Land Dürscheid', 'Kürten-Dürscheid', 'TVM', '4278', []),
    ('TC Blau-Gelb Nümbrecht', 'Nümbrecht', 'TVM', '4147', ['TC BG Nümbrecht']),
    ('TC Blau-Gold Kleineichen', 'Rösrath-Kleineichen', 'TVM', '4088', ['TC Kleineichen']),
    ('TC Blau-Weiss Bergneustadt', 'Bergneustadt', 'TVM', '4027', []),
    ('TC Drabenderhöhe', 'Wiehl', 'TVM', '4240', ['TC 77 Drabenderhöhe']),
    ('TC Freizeit 2000', 'Gummersbach', 'TVM', '4439', []),
    ('TC Glöbusch', 'Odenthal-Glöbusch', 'TVM', '4148', []),
    ('TC Grün-Gold Bensberg', 'Bergisch Gladbach', 'TVM', '4019', []),
    ('TC Grün-Weiss Dieringhausen', 'Gummersbach', 'TVM', '4062', []),
    ('TC GW Freudenberg', 'Freudenberg', 'WTV', '5042179', []),
    ('TC GW Wermelskirchen', 'Wermelskirchen', 'TVM', '4252', []),
    ('TC Hoffnungsthal', 'Rösrath', 'TVM', '4191', []),
    ('TC Lese Grün-Weiss Köln', 'Köln', 'TVM', '2111', ['TC Lese Grün Weiß']),
    ('TC Lindlar', 'Lindlar', 'TVM', '4133', []),
    ('TC Ohl', 'Wipperfürth-Ohl', 'TVM', '4254', []),
    ('TC Overath-Heiligenhaus', 'Overath', 'TVM', '4194', []),
    ('TC Reichshof-Hunsheim', 'Reichshof', 'TVM', '4153', []),
    ('TC Rot-Weiss Marienheide', 'Marienheide', 'TVM', '4136', []),
    ('TC Rot-Weiss Overath', 'Overath', 'TVM', '4149', []),
    ('TC Rösrath', 'Rösrath', 'TVM', '4253', []),
    ('TC Wiehl', 'Wiehl', 'TVM', '4173', []),
    ('TC Wiehltal', 'Reichshof-Brüchermühle', 'TVM', '4152', []),
    ('Tennisclub Hückeswagen', 'Hückeswagen', 'TVM', '4460', []),
    ('Tennisfreunde am Schornstein Waldbröl', 'Waldbröl', 'TVM', '4455', []),
    ('Tennishalle Moitzfeld', 'Bergisch Gladbach', 'TVM', '4456', []),
    ('TF Grün-Weiß Bergisch Gladbach 75', 'Bergisch Gladbach', 'TVM', '4189', []),
    ('TFB Bielstein', 'Wiehl', 'TVM', '4203', ['TF Bielstein', 'Tennisfreunde Bielstein']),
    ('TG Grün-Weiß Voiswinkel', 'Odenthal-Voiswinkel', 'TVM', '4350', []),
    ('THC Rot-Weiss Bergisch Gladbach', 'Bergisch Gladbach', 'TVM', '4026', []),
    ('TSC Overath', 'Overath', 'TVM', '4457', []),
    ('TSV 1858 Ründeroth', 'Engelskirchen-Ründeroth', 'TVM', '4157', []),
    ('TURA Pohlhausen', 'Wermelskirchen', 'TVM', '4306', []),
    ('TuS 06 Waldbröl', 'Waldbröl', 'TVM', '4167', []),
    ('TuS Elsenroth', 'Nümbrecht', 'TVM', '4426', []),
    ('TuS Immekeppel', 'Overath', 'TVM', '4187', []),
    ('TuS Moitzfeld', 'Bergisch Gladbach', 'TVM', '4020', []),
    ('TuS Untereschbach', 'Overath', 'TVM', '4186', []),
    ('TV Forsbach', 'Rösrath-Forsbach', 'TVM', '4155', []),
    ('TV Gelpetal 1931', 'Gummersbach', 'TVM', '4423', []),
    ('TV Herkenrath', 'Bergisch Gladbach', 'TVM', '4199', []),
    ('TV Niedersessmar', 'Gummersbach-Niedersessmar', 'TVM', '4383', []),
    ('TV Refrath', 'Bergisch Gladbach', 'TVM', '4021', []),
    ('TV Rosenthal 1899', 'Olpe', 'WTV', '5045550', ['TV Rosenthal']),
    ('VfB Kreuzberg', 'Wipperfürth', 'TVM', '4435', []),
    ('VfL Engelskirchen', 'Engelskirchen', 'TVM', '4051', []),
    ('VfL Gummersbach', 'Gummersbach', 'TVM', '4063', []),
    ('Wipperfürther TC RW', 'Wipperfürth', 'TVM', '4176', []),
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
