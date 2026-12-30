from flask import g, session
from tennis.extensions import db
from tennis.models import Division, Participation, Player

ADMIN_DIVISION_NAME = "Admin"


def ensure_default_division():
    division = Division.query.order_by(Division.id).first()
    if not division:
        division = Division(name="Offen")
        db.session.add(division)
        db.session.commit()
    return division


def get_active_division():
    if hasattr(g, "active_division"):
        return g.active_division
    default_division = ensure_default_division()
    division_id = session.get("division_id")
    division = Division.query.get(division_id) if division_id else None
    if not division:
        division = default_division
        session["division_id"] = division.id
    g.active_division = division
    return division


def get_active_division_id():
    return get_active_division().id


def get_division_players(division_id):
    """Alle Spieler einer Division – über `Participation` und das Altfeld.

    `Player.division_id` stammt aus der Zeit vor der Mehrfach-Teilnahme und
    wird von den Teilnahme-Routen nicht mehr gepflegt. Wer nur eine dieser
    beiden Quellen abfragt, übersieht Spieler: eine über die Oberfläche
    verschobene Teilnahme ändert das Altfeld nicht, und historische
    Datensätze haben umgekehrt gar keine Participation.
    """
    ueber_teilnahme = (
        Player.query
        .join(Participation, (Participation.player_id == Player.id)
              & (Participation.division_id == division_id))
        .filter(Participation.status == "active")
        .all()
    )
    bekannt = {p.id for p in ueber_teilnahme}
    ueber_altfeld = Player.query.filter(Player.division_id == division_id).all()
    return ueber_teilnahme + [p for p in ueber_altfeld if p.id not in bekannt]


def get_divisions(include_admin=False):
    query = Division.query
    if not include_admin:
        query = query.filter(Division.name != ADMIN_DIVISION_NAME)
    return query.order_by(Division.name).all()
