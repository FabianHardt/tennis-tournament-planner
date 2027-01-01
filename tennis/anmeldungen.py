"""Anmeldungen zum Turnier: aufnehmen, ändern, abmelden und mit den Teams abgleichen."""
from collections import namedtuple
from datetime import datetime

from sqlalchemy import or_, select

from tennis.anzeige.texte import auto_team_name, is_singles_division
from tennis.division_utils import get_divisions
from tennis.einstellungen import einstellung_zahl, meldefrist_abgelaufen, modus_aktiv, turnierjahr, turniertage
from tennis.extensions import db
from tennis.models import (Anmeldung, Division, Participation, Player, PlayerAvailability, Setting, Team, Turnier,
                           geburtsjahr_aus, geschlecht_aus)
from tennis.utils import GESCHLECHT_JE_DISZIPLIN

SCHRITT_KONKURRENZ, SCHRITT_SPIELER, SCHRITT_PARTNER, SCHRITT_TAGE, SCHRITT_FERTIG = range(1, 6)

LAENGEN = {"vorname": 120, "nachname": 120, "verein": 200, "handy": 50}
FELDER = ("id", "vorname", "nachname", "geburtsjahr", "verein", "handy", "geschlecht", "loeschen", "wahl")

#: Ein Hinweis zu einem Schritt; `frage` ist die Nummer der Person, `antworten` die Knöpfe dazu.
Fehler = namedtuple("Fehler", "schritt text frage antworten", defaults=(None, ()))


# --- Abgleich mit den Teams ---

def verknuepfe(team, gesehen=True):
    """Anmeldung zum Team suchen oder anlegen; Partnersuchen seiner Spieler gehen darin auf."""
    spieler = [p for p in (db.session.get(Player, i) for i in
                           (team.player1_id, team.player2_id, team.player3_id) if i) if p]
    offene = [a for a in _offene_ohne_team(team.division_id) if set(a.spieler) & set(spieler)]
    anmeldung = team.anmeldung or (offene.pop(0) if offene else None)
    if anmeldung is None:
        anmeldung = Anmeldung(player1=spieler[0], geprueft_am=datetime.now() if gesehen else None)
        db.session.add(anmeldung)
    anmeldung.division_id = team.division_id
    anmeldung.setze_spieler(spieler)
    team.anmeldung = anmeldung
    for andere in offene:
        _ohne(andere, spieler, notiz_an=anmeldung)
    db.session.flush()


def verknuepfe_alle(division_id):
    """Nach dem Losen: jedes Team der Kategorie bekommt wieder seine Anmeldung."""
    db.session.flush()
    db.session.expire_all()
    for team in Team.query.filter_by(division_id=division_id).order_by(Team.id):
        verknuepfe(team)


def _offene_ohne_team(division_id):
    offene = Anmeldung.query.filter(Anmeldung.division_id == division_id,
                                    Anmeldung.abgemeldet_am.is_(None)).order_by(Anmeldung.id)
    return [a for a in offene if a.team is None]


def _ohne(anmeldung, spieler, notiz_an=None):
    """`spieler` aus der Anmeldung nehmen; ohne verbleibende Spieler entfällt sie."""
    rest = [p for p in (anmeldung.player1, anmeldung.player2, anmeldung.player3)
            if p and p not in spieler]
    if rest:
        anmeldung.setze_spieler(rest)
        return
    if notiz_an is not None and anmeldung.bemerkung and anmeldung.bemerkung != notiz_an.bemerkung:
        notiz_an.bemerkung = "\n".join(filter(None, (notiz_an.bemerkung, anmeldung.bemerkung)))
    db.session.delete(anmeldung)


def entferne_spieler(player):
    """Vor dem Löschen eines Spielers."""
    for a in Anmeldung.query.filter(or_(Anmeldung.player1_id == player.id,
                                        Anmeldung.player2_id == player.id,
                                        Anmeldung.player3_id == player.id)):
        _ohne(a, [player])
    db.session.flush()


def automatisch_benannte_teams(spieler_ids):
    """Teams dieser Spieler, deren Name bei einer Namensänderung mitziehen soll."""
    teams = Team.query.filter(or_(Team.player1_id.in_(spieler_ids), Team.player2_id.in_(spieler_ids),
                                  Team.player3_id.in_(spieler_ids)))
    return [t for t in teams if t.name == auto_team_name([t.player1, t.player2, t.player3])]


# --- Höchstens eine Kategorie je Person, wenn die Konfiguration das verlangt ---

def kategorien_je_spieler():
    """{Spieler-ID: Kategorien im Turnier}, aus Teilnahmen und Teams.

    Anmeldungen zählen nicht: Sie bleiben stehen, wenn jemand unter „Spieler“ herausgenommen wird.
    """
    kategorien = {d.id: d for d in get_divisions()}
    je_spieler = {}
    paare = [(t.player_id, t.division_id) for t in Participation.query.filter_by(status="active")]
    paare += [(pid, t.division_id) for t in Team.query for pid in (t.player1_id, t.player2_id, t.player3_id)]
    for pid, division_id in paare:
        if pid and division_id in kategorien:
            je_spieler.setdefault(pid, set()).add(kategorien[division_id])
    return je_spieler


def schon_woanders(spieler, division, verlaesst=None):
    """{Spieler: Meldung} für alle, die wegen einer anderen Kategorie nicht dazukommen dürfen.

    `verlaesst` ist die Kategorie, aus der sie dabei herausgenommen werden.
    """
    if modus_aktiv("multiple_categories_allowed"):
        return {}
    je_spieler = kategorien_je_spieler()
    meldungen = {}
    for player in spieler:
        andere = sorted(d.name for d in je_spieler.get(player.id, set()) - {division, verlaesst})
        if andere:
            meldungen[player] = (f"{player.name} ist schon in {' und '.join(andere)} gemeldet. "
                                 "In diesem Turnier ist nur eine Kategorie je Person erlaubt.")
    return meldungen


def mehrfach_gemeldet():
    """(Spieler, Namen der Kategorien) für alle in mehr als einer Kategorie, nach Namen."""
    doppelt = {pid: sorted(d.name for d in divs) for pid, divs in kategorien_je_spieler().items() if len(divs) > 1}
    spieler = Player.query.filter(Player.id.in_(doppelt)).order_by(Player.last_name, Player.first_name)
    return [(p, doppelt[p.id]) for p in spieler]


# --- Anzeige ---

def noch_zu_klaeren(anmeldung):
    """Was bei einer Anmeldung noch fehlt, als ganze Angaben für die Liste."""
    spieler, division = anmeldung.spieler, anmeldung.division
    punkte = []

    def fehlt(was, wer):
        if wer:
            punkte.append(f"{was} fehlt noch: {', '.join(p.name for p in wer)}")

    if division is None:
        punkte.append("Konkurrenz fehlt noch")
    if not is_singles_division(division):
        if len(spieler) < 2:
            punkte.append("Sucht noch einen Partner")
        elif anmeldung.team is None:
            punkte.append("Das Team wurde aufgelöst")
    if not any(p.mobile_phone for p in spieler):
        punkte.append("Handynummer fehlt noch")
    fehlt("Geburtsjahr", [p for p in spieler if not p.birth_year])
    fehlt("Verein", [p for p in spieler if not p.club_name])
    if division and division.discipline == "Mixed":
        fehlt("Mann oder Frau", [p for p in spieler if not p.gender])
    return punkte


def suche_spieler(text, hoechstens=5):
    """Gespeicherte Spieler, bei denen jedes Wort der Eingabe einen Namensteil beginnt."""
    worte = text.casefold().split()
    if not worte or len("".join(worte)) < 2:
        return []
    treffer = [p for p in Player.query.filter(Player.first_name != "").order_by(Player.last_name, Player.first_name)
               if all(any(teil.startswith(w) for teil in p.name.casefold().split()) for w in worte)]
    return treffer[:hoechstens]


def letztes_mal(player):
    """Jahr und Partner im letzten archivierten Turnier, für „Wieder mit … ?“."""
    # Über die Tabellen, weil die Session nur das aktuelle Turnier zeigt.
    t, d, a, w = Team.__table__, Division.__table__, Participation.__table__, Turnier.__table__
    im_team = or_(t.c.player1_id == player.id, t.c.player2_id == player.id, t.c.player3_id == player.id)
    kategorien = select(t.c.division_id).where(im_team).union(
        select(a.c.division_id).where(a.c.player_id == player.id))
    letztes = db.session.execute(
        select(w.c.id, w.c.archiviert_am).join(d, d.c.turnier_id == w.c.id)
        .where(w.c.archiviert_am.isnot(None), d.c.id.in_(kategorien)).order_by(w.c.id.desc())).first()
    if letztes is None:
        return {"zuletzt": None, "partner": []}

    s = Setting.__table__
    ende = db.session.scalar(select(s.c.value).where(s.c.turnier_id == letztes.id, s.c.key == "tournament_end_date"))
    try:
        jahr = datetime.strptime(ende or "", "%Y-%m-%d").year
    except ValueError:
        jahr = letztes.archiviert_am.year
    partner = {}
    for zeile in db.session.execute(select(t, d.c.name.label("kategorie")).join(d, d.c.id == t.c.division_id)
                                    .where(im_team, d.c.turnier_id == letztes.id).order_by(t.c.id)):
        for pid in (zeile.player1_id, zeile.player2_id, zeile.player3_id):
            person = db.session.get(Player, pid) if pid and pid != player.id else None
            if person and not person.nur_nachname:
                partner.setdefault(pid, {**person_aus(person), "kategorie": zeile.kategorie})
    return {"zuletzt": jahr, "partner": list(partner.values())}


def nicht_verfuegbar(player):
    """Die Tage, an denen jemand gar nicht spielen kann, als ISO-Texte."""
    if player.id is None:
        return []
    return [v.date.isoformat() for v in PlayerAvailability.query.filter_by(player_id=player.id)
            if v.ganztags]


# --- Formular ---

def leere_person():
    return {**dict.fromkeys(FELDER, ""), "tage": []}


def person_aus(player):
    return {"id": str(player.id), "vorname": player.first_name, "nachname": player.last_name,
            "geburtsjahr": str(player.birth_year or ""), "verein": player.club_name or "",
            "handy": player.mobile_phone or "", "geschlecht": player.gender or "",
            "loeschen": "1" if player.loeschwunsch else "", "wahl": "",
            "tage": nicht_verfuegbar(player)}


def daten_aus_anmeldung(anmeldung):
    personen = [person_aus(p) for p in anmeldung.spieler]
    division = anmeldung.division
    return {"konkurrenz": str(division.id) if division else "",
            "personen": personen + [leere_person()] * (3 - len(personen)),
            "bemerkung": anmeldung.bemerkung or ""}


def daten_aus_formular(form):
    personen = []
    for nr in (1, 2, 3):
        person = {f: form.get(f"p{nr}_{f}", "").strip() for f in FELDER}
        personen.append({**person, "tage": form.getlist(f"p{nr}_tage")})
    return {"konkurrenz": form.get("konkurrenz", ""), "personen": personen,
            "bemerkung": form.get("bemerkung", "").strip()}


def leere_daten():
    return {"konkurrenz": "", "personen": [leere_person() for _ in range(3)], "bemerkung": ""}


def _name(person):
    return f"{person['vorname']} {person['nachname']}".strip()


def _gleich(a, b):
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def _spieler(nummer):
    return db.session.get(Player, int(nummer)) if nummer.isdecimal() and len(nummer) < 10 else None


def _wer(player):
    return f"{player.name} aus {player.club_name}" if player.club_name else player.name


def _klaere_person(nr, person, schritt):
    """Bekannte Person zuordnen. Bei gleichem oder geändertem Namen entscheidet der Mensch."""
    bekannt = _spieler(person["id"])
    if bekannt and not _gleich(_name(person), bekannt.name):
        if person["wahl"] == "andere":
            person["id"], bekannt = "", None
            person["wahl"] = ""
        elif person["wahl"] != "berichtigt":
            return None, Fehler(
                schritt, f"Bisher stand hier {_wer(bekannt)}. Ist {_name(person)} dieselbe Person?",
                nr, (("berichtigt", "Ja, nur der Name ist berichtigt"),
                         ("andere", "Nein, das ist jemand anderes")))
    if bekannt or person["wahl"] == "neu":
        return bekannt, None

    gleiche = [p for p in Player.query.order_by(Player.id) if _gleich(p.name, _name(person))]
    gewaehlt = next((p for p in gleiche if str(p.id) == person["wahl"]), None)
    if gewaehlt:
        for feld, wert in person_aus(gewaehlt).items():
            if feld == "tage":
                person["tage"] = sorted({*person["tage"], *wert})
            elif not person[feld] or feld in ("id", "wahl"):
                person[feld] = wert
        return gewaehlt, None
    if gleiche:
        ja = "Ja, dieselbe Person" if len(gleiche) == 1 else "Ja, {}"
        return None, Fehler(
            schritt, f"Es gibt schon {' und '.join(_wer(p) for p in gleiche)}. Ist das dieselbe Person?",
            nr, (*((str(p.id), ja.format(_wer(p) + (f", Jahrgang {p.birth_year}" if p.birth_year else "")))
                       for p in gleiche), ("neu", "Nein, das ist jemand anderes")))
    return None, None


def _pruefe_person(person, schritt, mindestalter, jahr):
    if not (person["vorname"] and person["nachname"]):
        yield Fehler(schritt, "Bitte Vorname und Nachname eintragen.")
        return
    for feld, laenge in LAENGEN.items():
        if len(person[feld]) > laenge:
            yield Fehler(schritt, f"Eine Angabe bei {_name(person)[:60]} ist zu lang. Bitte kürzen.")
    try:
        geboren = geburtsjahr_aus(person, "geburtsjahr")
    except ValueError:
        yield Fehler(schritt, f"Das Geburtsjahr von {_name(person)[:60]} stimmt nicht. "
                              "Bitte vierstellig eintragen, zum Beispiel 1965.")
        return
    if geboren and jahr - geboren < mindestalter:
        yield Fehler(schritt, f"{_name(person)[:60]} wird im Turnierjahr erst {jahr - geboren}. "
                              f"Das Mindestalter ist {mindestalter} Jahre.")


def _schon_angemeldet(player, division, anmeldung, allein):
    """Womit jemand in der Konkurrenz schon vergeben ist, sonst None.

    Eine Partnersuche steht einem Paar nicht im Weg, sie geht darin auf.
    """
    for a in Anmeldung.query.filter_by(abgemeldet_am=None):
        if a is anmeldung or a.division is not division or player not in a.spieler:
            continue
        if allein or len(a.spieler) > 1:
            return a.spieler
    for team in Team.query.filter_by(division_id=division.id):
        mitglieder = [p for p in (team.player1, team.player2, team.player3) if p]
        if player in mitglieder and (anmeldung is None or team is not anmeldung.team):
            return mitglieder
    return None


def _gesperrt(division):
    from tennis.planung.spieltermine import has_any_matches
    return division is not None and has_any_matches(division.id)


def _spielplan_steht(division, admin):
    was_tun = ("Bitte die Aufstellung auf der Seite Teams ändern oder zuerst den Spielplan zurücksetzen."
               if admin else "Bitte wenden Sie sich an die Turnierleitung.")
    return f"Der Spielplan für {division.name} steht schon, deshalb geht das nicht mehr. {was_tun}"


def speichere(daten, anmeldung=None, admin=False, trotzdem=False, ersetzte_bleiben=False):
    """Anmeldung prüfen und speichern. Gibt (anmeldung, fehler) zurück; den Commit macht der Aufrufer.

    `daten` wird dabei ergänzt, etwa um die Angaben einer wiedererkannten Person. Mit `ersetzte_bleiben`
    gehören Spieler, die das Team verlassen, weiter zur Kategorie.
    """
    fehler = []
    frist = meldefrist_abgelaufen()
    if frist and not admin:
        return anmeldung, [Fehler(SCHRITT_FERTIG, frist_text(frist))]
    if frist and anmeldung is None and not trotzdem:
        fehler.append(Fehler(SCHRITT_FERTIG, f"Die Meldefrist ist am {frist:%d.%m.%Y um %H:%M} Uhr "
                                             "abgelaufen. Zum Speichern bitte „Trotzdem anmelden“ ankreuzen."))

    nummer = daten["konkurrenz"]
    division = db.session.get(Division, int(nummer)) if nummer.isdecimal() and len(nummer) < 10 else None
    if division is None:
        return anmeldung, [Fehler(SCHRITT_KONKURRENZ, "Bitte eine Konkurrenz auswählen."), *fehler]
    einzel = is_singles_division(division)

    ausgefuellt = [(nr, p) for nr, p in enumerate(daten["personen"], 1)
                   if nr == 1 or (not einzel and (p["vorname"] or p["nachname"]))]
    jahr, mindestalter = turnierjahr(), einstellung_zahl("minimum_age")
    bekannte = []
    for nr, person in ausgefuellt:
        schritt = SCHRITT_SPIELER if nr == 1 else SCHRITT_PARTNER
        falsch = list(_pruefe_person(person, schritt, mindestalter, jahr))
        player = None
        if not falsch:
            player, frage = _klaere_person(nr, person, schritt)
            falsch = [frage] if frage else list(_pruefe_person(person, schritt, mindestalter, jahr))
        fehler += falsch
        bekannte.append(player)

    personen = [p for _nr, p in ausgefuellt]
    if any(_gleich(_name(a), _name(b)) for i, a in enumerate(personen) for b in personen[:i] if _name(a)):
        fehler.append(Fehler(SCHRITT_PARTNER, "Derselbe Name steht zweimal in der Anmeldung."))

    fehler += _pruefe_geschlecht(division, personen, bekannte)
    fehler += _pruefe_alterssumme(division, personen, jahr)
    for player in filter(None, bekannte):
        mit = _schon_angemeldet(player, division, anmeldung, allein=len(personen) == 1)
        if mit:
            andere = " und ".join(p.name for p in mit if p is not player)
            fehler.append(Fehler(
                SCHRITT_SPIELER if player is bekannte[0] else SCHRITT_PARTNER,
                f"{player.name} ist in {division.name} schon angemeldet"
                + (f", zusammen mit {andere}." if andere else ". Bitte die vorhandene Anmeldung ändern.")))

    alt_division = anmeldung.division if anmeldung else None
    alt_spieler = anmeldung.spieler if anmeldung else []
    andere_konkurrenz = division is not alt_division
    for verlaesst, gruppe in ((alt_division, [p for p in bekannte if p in alt_spieler and andere_konkurrenz]),
                              (None, [p for p in bekannte if p and p not in alt_spieler])):
        for player, meldung in schon_woanders(gruppe, division, verlaesst).items():
            fehler.append(Fehler(SCHRITT_SPIELER if player is bekannte[0] else SCHRITT_PARTNER, meldung))
    if len(daten["bemerkung"]) > 1000:
        fehler.append(Fehler(SCHRITT_TAGE, "Die Bemerkung ist zu lang. Bitte kürzen."))

    andere_spieler = None in bekannte or set(bekannte) != set(alt_spieler)
    if _gesperrt(alt_division) and andere_konkurrenz:
        fehler.append(Fehler(SCHRITT_KONKURRENZ, _spielplan_steht(alt_division, admin)))
    elif _gesperrt(division) and (andere_konkurrenz or (
            andere_spieler and not (admin and anmeldung.team and len(personen) > 1))):
        fehler.append(Fehler(SCHRITT_KONKURRENZ if andere_konkurrenz else SCHRITT_PARTNER,
                             _spielplan_steht(division, admin)))
    if fehler:
        return anmeldung, sorted(fehler, key=lambda f: f.schritt)

    vorher = daten_aus_anmeldung(anmeldung) if anmeldung else None
    mitziehen = automatisch_benannte_teams([p.id for p in bekannte if p])
    spieler = [_uebernimm(person, player) for person, player in zip(personen, bekannte)]
    db.session.flush()
    for team in mitziehen:
        team.name = auto_team_name([team.player1, team.player2, team.player3])

    if anmeldung is None:
        anmeldung = Anmeldung(player1=spieler[0])
        db.session.add(anmeldung)
    for player in alt_spieler:
        if alt_division and (andere_konkurrenz or (player not in spieler and not ersetzte_bleiben)):
            _nimm_aus_konkurrenz(player, alt_division)
    anmeldung.bemerkung = daten["bemerkung"] or None
    _stelle_auf(anmeldung, spieler, division)

    if vorher is not None and vorher != daten_aus_anmeldung(anmeldung):
        anmeldung.geaendert_am = datetime.now()
    if admin:
        anmeldung.geprueft_am = datetime.now()
    return anmeldung, []


def ersetze(team, personen):
    """Die Aufstellung von `team` durch `personen` ersetzen, auch wenn der Spielplan schon steht.

    Das Team bleibt dasselbe, damit auch seine Ergebnisse und Termine. Gibt die Fehler zurück wie `speichere()`.
    """
    if team.anmeldung is None:
        verknuepfe(team)
    bisher = [team.player1, team.player2, team.player3]
    daten = {"konkurrenz": str(team.division_id), "bemerkung": team.anmeldung.bemerkung or "",
             "personen": personen + [leere_person()] * (3 - len(personen))}
    fehler = speichere(daten, team.anmeldung, admin=True, ersetzte_bleiben=True)[1]
    if not fehler and team.division.discipline == "Mixed":
        for alt, neu in zip(bisher, (team.player1, team.player2, team.player3)):
            if alt and neu and not neu.gender:
                neu.gender = alt.gender
    return fehler


def _pruefe_geschlecht(division, personen, bekannte):
    """Bei Herren und Damen steht es fest, bei Mixed folgt es aus dem Partner."""
    soll = GESCHLECHT_JE_DISZIPLIN.get(division.discipline)
    if soll:
        for p, player in zip(personen, bekannte):
            p["geschlecht"] = (player.gender if player else None) or soll
            if p["geschlecht"] != soll:
                yield Fehler(SCHRITT_SPIELER if p is personen[0] else SCHRITT_PARTNER,
                             f"{_name(p)} ist als {p['geschlecht']} gespeichert und passt nicht zu {division.name}.")
    elif division.discipline == "Mixed" and len(personen) > 1:
        eins, zwei = personen[:2]
        for a, b in ((eins, zwei), (zwei, eins)):
            if a["geschlecht"] and not b["geschlecht"]:
                b["geschlecht"] = "Frau" if a["geschlecht"] == "Mann" else "Mann"
        if eins["geschlecht"] and eins["geschlecht"] == zwei["geschlecht"]:
            yield Fehler(SCHRITT_PARTNER, "Im Mixed spielen ein Mann und eine Frau zusammen.")


def _pruefe_alterssumme(division, personen, jahr):
    alter = sorted(jahr - int(p["geburtsjahr"]) for p in personen if p["geburtsjahr"].isdecimal())
    if len(alter) == len(personen) > 1 and sum(alter[:2]) < (division.minimum_team_age or 0):
        yield Fehler(SCHRITT_PARTNER, f"Zusammen sind die beiden {sum(alter[:2])} Jahre alt. "
                                      f"Für {division.name} müssen es mindestens {division.minimum_team_age} sein.")


def _uebernimm(person, player):
    if player is None:
        player = Player()
        db.session.add(player)
    player.first_name, player.last_name = person["vorname"], person["nachname"]
    player.birth_year = geburtsjahr_aus(person, "geburtsjahr")
    player.club_name = person["verein"] or None
    player.mobile_phone = person["handy"] or None
    player.gender = geschlecht_aus(person, "geschlecht") or player.gender
    player.loeschwunsch = person["loeschen"] == "1"
    db.session.flush()

    gewaehlt = set(person["tage"])
    vorhanden = {v.date: v for v in PlayerAvailability.query.filter_by(player_id=player.id) if v.ganztags}
    for tag in turniertage():
        if tag.isoformat() in gewaehlt and tag not in vorhanden:
            db.session.add(PlayerAvailability(player_id=player.id, date=tag,
                                              available_until=PlayerAvailability.GANZTAGS))
        elif tag.isoformat() not in gewaehlt and tag in vorhanden:
            db.session.delete(vorhanden[tag])
    return player


def _stelle_auf(anmeldung, spieler, division):
    """Teilnahmen und Team auf den Stand der Anmeldung bringen."""
    for player in spieler:
        if division is None:
            break
        teilnahme = Participation.query.filter_by(player_id=player.id, division_id=division.id).first()
        if teilnahme is None:
            db.session.add(Participation(player_id=player.id, division_id=division.id, status="active"))
        else:
            teilnahme.status = "active"
        if player.division_id is None:
            player.division_id = division.id

    division_id = division.id if division else None
    team = anmeldung.team
    if len(spieler) < 2 or is_singles_division(division):
        if team:
            db.session.delete(team)
            anmeldung.team = None
        anmeldung.division_id = division_id
        anmeldung.setze_spieler(spieler)
        db.session.flush()
        return
    if team is None:
        team = Team(name=anmeldung.teamname or auto_team_name(spieler), anmeldung=anmeldung,
                    player1=spieler[0], player2=spieler[1])
        db.session.add(team)
        anmeldung.setze_spieler(spieler)
    automatisch = team.name == auto_team_name([team.player1, team.player2, team.player3])
    if team.division_id != division_id:
        team.group_id = team.setzplatz = None
    team.division = division
    team.player1, team.player2, team.player3 = (spieler + [None])[:3]
    if automatisch:
        team.name = auto_team_name(spieler)
    db.session.flush()
    verknuepfe(team)


def _nimm_aus_konkurrenz(player, division):
    Participation.query.filter_by(player_id=player.id, division_id=division.id).delete()
    if player.division_id == division.id:
        player.division_id = None


def melde_ab(anmeldung, admin=False):
    """Gibt eine Meldung zurück, wenn es nicht geht."""
    spieler, division = anmeldung.spieler, anmeldung.division
    if anmeldung.team and _gesperrt(division):
        return _spielplan_steht(division, admin)
    if anmeldung.team:
        automatisch = anmeldung.team.name == auto_team_name(spieler)
        anmeldung.teamname = None if automatisch else anmeldung.team.name
        db.session.delete(anmeldung.team)
        anmeldung.team = None
    anmeldung.division_id = division.id if division else None
    anmeldung.setze_spieler(spieler)
    for player in spieler if division else ():
        _nimm_aus_konkurrenz(player, division)
    anmeldung.abgemeldet_am = anmeldung.geaendert_am = datetime.now()
    if admin:
        anmeldung.geprueft_am = datetime.now()
    db.session.flush()
    return None


def melde_wieder_an(anmeldung, admin=False):
    """Macht das Abmelden rückgängig. Gibt eine Meldung zurück, wenn es nicht geht."""
    spieler, division = anmeldung.spieler, anmeldung.eigene_division
    if _gesperrt(division):
        return _spielplan_steht(division, admin)
    for player in spieler if division else ():
        if _schon_angemeldet(player, division, anmeldung, allein=len(spieler) == 1):
            return f"{player.name} ist in {division.name} inzwischen anders angemeldet."
    if division and (woanders := schon_woanders(spieler, division)):
        return " ".join(woanders.values())
    anmeldung.abgemeldet_am = None
    _stelle_auf(anmeldung, spieler, division)
    anmeldung.teamname = None
    anmeldung.geaendert_am = datetime.now()
    if admin:
        anmeldung.geprueft_am = datetime.now()
    return None


def frist_text(frist):
    return (f"Die Meldefrist ist am {frist:%d.%m.%Y um %H:%M} Uhr abgelaufen. "
            "Nachzügler wenden sich bitte an die Turnierleitung.")
