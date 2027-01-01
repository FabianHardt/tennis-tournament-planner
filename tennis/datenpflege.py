"""Persönliche Daten löschen: nach Ablauf der Frist mit Bestätigung, auf Wunsch sofort.

Die Datenschutzerklärung sagt die Löschung zwei Jahre nach der letzten Teilnahme zu. Die App
erinnert Admins daran und löscht erst, wenn sie bestätigen. In den Ergebnissen bleibt danach
nur der Nachname. Gearbeitet wird direkt auf den Tabellen, weil
alle Turniere betroffen sind, auch schreibgeschützte.
"""
from datetime import date, timedelta

from sqlalchemy import or_, select

from tennis import turniere
from tennis.anzeige.texte import auto_team_name
from tennis.einstellungen import einstellung_datum
from tennis.extensions import db
from tennis.models import Anmeldung, Player, PlayerAvailability, Team, Turnierteilnahme, Verein

AUFBEWAHREN_JAHRE = 2
NACH_DEM_TURNIER = timedelta(weeks=2)
ENTFERNT = "Spieler entfernt"


def _stichtag(heute):
    try:
        return heute.replace(year=heute.year - AUFBEWAHREN_JAHRE)
    except ValueError:  # 29. Februar
        return heute.replace(year=heute.year - AUFBEWAHREN_JAHRE, day=28)


def abgelaufene(heute=None):
    """Wessen letzte Teilnahme länger als die Frist her ist, auf Wunsch schon nach dem Turnier."""
    heute = heute or date.today()
    stichtag = _stichtag(heute)
    spieler = (Player.query.filter(or_(Player.zuletzt_dabei < stichtag, Player.loeschwunsch), Player.first_name != "")
               .order_by(Player.last_name, Player.first_name).all())
    if not spieler:
        return []
    ende, dabei = einstellung_datum("tournament_end_date") or heute, turniere.im_aktuellen_turnier()

    def faellig(p):
        return (p.id not in dabei or (p.zuletzt_dabei < stichtag and ende < stichtag)
                or (p.loeschwunsch and ende + NACH_DEM_TURNIER < heute))
    return [p for p in spieler if faellig(p)]


def loesche_abgelaufene(ids, heute=None):
    """Die bestätigten Spieler bereinigen, soweit ihre Frist wirklich abgelaufen ist."""
    faellig = {p.id for p in abgelaufene(heute)} & set(ids)
    _bereinige(faellig)
    return len(faellig)


def entferne(player):
    """Auf Wunsch der Person: auch der Nachname verschwindet."""
    _bereinige({player.id}, nachname=ENTFERNT)


def _bereinige(ids, nachname=None):
    if not ids:
        return
    p, t, a = Player.__table__, Team.__table__, Anmeldung.__table__
    for tabelle in (Turnierteilnahme.__table__, PlayerAvailability.__table__):
        db.session.execute(tabelle.delete().where(tabelle.c.player_id.in_(ids)))

    gebraucht = turniere.in_ergebnissen() & ids
    db.session.execute(p.delete().where(p.c.id.in_(ids - gebraucht)))
    leer = {"first_name": "", "verein_id": None, "mobile_phone": None, "birth_year": None,
            "gender": None, "discipline": None, "loeschwunsch": False, "lk": None, "nuliga_id": None,
            "lk_geprueft_am": None}
    # Wer nur mit einem Namen gespeichert ist, hat ihn im Vornamen stehen.
    db.session.execute(p.update().where(p.c.id.in_(gebraucht), p.c.last_name == "").values(last_name=ENTFERNT))
    db.session.execute(p.update().where(p.c.id.in_(gebraucht))
                       .values(**leer, **({"last_name": nachname} if nachname else {})))

    # Frei eingetippte Vereine, die niemand mehr hat.
    v = Verein.__table__
    db.session.execute(v.delete().where(~v.c.geprueft, v.c.id.notin_(
        select(p.c.verein_id).where(p.c.verein_id.isnot(None)))))

    def beteiligt(tabelle):
        return or_(*(tabelle.c[f"player{n}_id"].in_(ids) for n in (1, 2, 3)))

    db.session.execute(a.update().where(beteiligt(a)).values(bemerkung=None, teamname=None))
    db.session.expire_all()
    # Auch frei gewählte Teamnamen: Sie enthalten oft Vornamen.
    for zeile in db.session.execute(select(t).where(beteiligt(t))).all():
        spieler = [db.session.get(Player, i) for i in (zeile.player1_id, zeile.player2_id, zeile.player3_id) if i]
        db.session.execute(t.update().where(t.c.id == zeile.id).values(name=auto_team_name(spieler)))
    db.session.commit()
