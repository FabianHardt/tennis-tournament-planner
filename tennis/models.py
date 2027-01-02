import hmac
import re

from flask import current_app, g, has_app_context
from flask_login import UserMixin
from sqlalchemy import event
from werkzeug.security import generate_password_hash, check_password_hash
from tennis.extensions import db
from datetime import date, datetime, time, timedelta

#: So lange zählt eine Prüfung bei nuLiga, ein halbes Jahr.
LK_PRUEFUNG_GILT = timedelta(days=183)


def geschlecht_aus(form, feld="gender"):
    wert = form.get(feld, "").strip()
    return wert if wert in ("Mann", "Frau") else None


def geburtsjahr_aus(form, feld="birth_year"):
    """Geburtsjahr oder None ohne Angabe; ValueError, wenn es kein mögliches Jahr ist."""
    wert = form.get(feld, "").strip()
    if not wert:
        return None
    if not (wert.isascii() and wert.isdigit() and 1900 <= int(wert[:5]) <= datetime.now().year):
        raise ValueError(f"kein Geburtsjahr: {wert[:20]}")
    return int(wert)


def lk_aus(form, feld="lk"):
    """Leistungsklasse oder None ohne Angabe; ValueError, wenn sie nicht zwischen 1,0 und 25,0 liegt."""
    wert = form.get(feld, "").strip().replace(",", ".")
    if not wert:
        return None
    if not re.fullmatch(r"[0-9]{1,2}(\.[0-9])?", wert) or not 1 <= float(wert) <= 25:
        raise ValueError(f"keine LK: {wert[:20]}")
    return float(wert)


class Turnier(db.Model):
    """Klammer um Kategorien, Einstellungen und alles, was daran hängt.

    Genau eines ist nicht archiviert, das aktuelle. `turniere.py` begrenzt alle Abfragen darauf.
    """
    __tablename__ = "turniere"
    id = db.Column(db.Integer, primary_key=True)
    erstellt_am = db.Column(db.DateTime, default=datetime.now, nullable=False)
    archiviert_am = db.Column(db.DateTime, nullable=True)
    geoeffnet_am = db.Column(db.DateTime, nullable=True)  # Archiv, das gerade korrigiert werden darf


@event.listens_for(Turnier.__table__, "after_create")
def _erstes_turnier(tabelle, verbindung, **_):
    verbindung.execute(tabelle.insert().values(erstellt_am=datetime.now()))


#: Nummer des aktuellen Turniers als Unterabfrage.
AKTUELLES_TURNIER = (db.select(db.func.max(Turnier.__table__.c.id))
                     .where(Turnier.__table__.c.archiviert_am.is_(None)).scalar_subquery())


def angesehenes_archiv():
    """Das Archiv, das der Admin in dieser Anfrage ansieht, sonst None (aktuelles Turnier)."""
    return g.get("archiv") if has_app_context() else None


def _turnier_neuer_zeilen(kontext):
    archiv = angesehenes_archiv()
    return archiv.id if archiv else kontext.connection.scalar(db.select(AKTUELLES_TURNIER))


def turnier_spalte(**kwargs):
    return db.Column(db.Integer, db.ForeignKey("turniere.id"), default=_turnier_neuer_zeilen,
                     nullable=False, **kwargs)


class Division(db.Model):
    __tablename__ = "divisions"
    __table_args__ = (db.UniqueConstraint("turnier_id", "name", name="uq_divisions_turnier_name"),)
    id = db.Column(db.Integer, primary_key=True)
    turnier_id = turnier_spalte()
    name = db.Column(db.String(120), nullable=False)
    color = db.Column(db.String(7), default="#26c6da", nullable=False)  # Hex color code
    minimum_team_age = db.Column(db.Integer, default=0, nullable=False)  # Mindestalter für Teams (Summe der 2 jüngsten)
    # Spielformat der Gruppenphase (und der Platzierungs-Round-Robins):
    # best_of_3 | one_set | match_tiebreak | short_sets_4 | long_to_9
    scoring_format = db.Column(db.String(30), default="best_of_3", nullable=False)
    # Optionales, abweichendes Spielformat NUR für die KO-Bracket-Spiele
    # (is_ko=True). NULL bedeutet: dasselbe Format wie die Gruppenphase.
    # Erlaubt z.B. Gruppenphase "langer Satz bis 9" und KO "zwei Sätze".
    ko_scoring_format = db.Column(db.String(30), nullable=True)
    # Mixed: Teams müssen aus je 1 Mann + 1 Frau bestehen
    discipline = db.Column(db.String(50), nullable=True)   # z.B. "Herren Einzel", "Herren Doppel", "Damen Einzel", "Damen Doppel", "Mixed"
    age_class  = db.Column(db.String(30), nullable=True)   # z.B. "Open", "Ü35", "Ü50", "U18"
    ko_per_group = db.Column(db.Integer, default=2, nullable=False)  # Anzahl Teams pro Gruppe, die ins KO kommen
    # Fester Termin des Finales dieser Kategorie – die Uhrzeit, die man ankündigen kann.
    # Die Halbfinals werden so spät wie möglich davor gelegt, alle übrigen KO-Spiele
    # davor abgeschlossen. NULL = kein fester Termin, die KO-Phase läuft durch wie bisher.
    finale_start = db.Column(db.DateTime, nullable=True)
    # Paarungen, die sich beim Auslosen der Endrunde aus der Tabelle ergaben (JSON). Weicht
    # die Tabelle später davon ab, warnt die App (`ko.tabellenabweichung`).
    ko_grundlage = db.Column(db.Text, nullable=True)
    # Bei drei Gruppen: Teams mit Freilos im Viertelfinale (JSON, erstes im Halbfinale 1). Bis
    # dahin stehen sie in keinem Spiel. Lesen über `phasen.freilose()`.
    ko_freilose = db.Column(db.Text, nullable=True)

    @property
    def effective_ko_scoring_format(self):
        """Spielformat für die KO-Bracket-Spiele: eigenes KO-Format, sonst das
        der Gruppenphase als Fallback."""
        return self.ko_scoring_format or self.scoring_format or "best_of_3"


class MitErgebnis:
    """Gemeinsame Fragen an ein Spiel, egal aus welchem Modus."""
    # Am Turniertag vergeben (`planung/platzvergabe.py`); start_time und court bleiben die Planung.
    aufgerufen_am = db.Column(db.DateTime, nullable=True)
    begonnen_am = db.Column(db.DateTime, nullable=True)
    aufruf_platz = db.Column(db.String(120), nullable=True)

    def auf_platz(self, jetzt=None) -> bool:
        """Aufgerufen und noch ohne Ergebnis. Ein Aufruf gilt nur am selben Tag."""
        return bool(self.aufgerufen_am and not self.is_completed
                    and self.aufgerufen_am.date() == (jetzt or datetime.now()).date())

    @property
    def aufgerufener_platz(self):
        """Wo wirklich gespielt wird oder wurde, None ohne gültigen Aufruf."""
        return self.aufruf_platz if self.is_completed or self.auf_platz() else None

    @property
    def platz(self):
        """Wo wirklich gespielt wird oder wurde, sonst der geplante Platz."""
        return self.aufgerufener_platz or self.court

    def nimm_aufruf_zurueck(self):
        self.aufgerufen_am = self.begonnen_am = self.aufruf_platz = None

    @property
    def is_completed(self) -> bool:
        """Ergebnis eingetragen – auch kampflos, Aufgabe und Freilos."""
        return (self.result_type or "normal") != "normal" or self.is_played

    @property
    def is_played(self) -> bool:
        """Wirklich gespielt. Kampflos, Aufgabe und Freilos zählen nicht."""
        return ((self.result_type or "normal") == "normal"
                and self.satz1score1 is not None and self.satz1score2 is not None)


class SwissMatch(MitErgebnis, db.Model):
    __tablename__ = "swiss_matches"
    id = db.Column(db.Integer, primary_key=True)
    round_no = db.Column(db.Integer, nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    team1_id = db.Column(db.Integer, db.ForeignKey("teams.id"), nullable=False)
    team2_id = db.Column(db.Integer, db.ForeignKey("teams.id"), nullable=True)
    satz1score1 = db.Column(db.Integer, nullable=True)
    satz1score2 = db.Column(db.Integer, nullable=True)
    satz2score1 = db.Column(db.Integer, nullable=True)
    satz2score2 = db.Column(db.Integer, nullable=True)
    satz3score1 = db.Column(db.Integer, nullable=True)
    satz3score2 = db.Column(db.Integer, nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])
    team1 = db.relationship("Team", foreign_keys=[team1_id])
    team2 = db.relationship("Team", foreign_keys=[team2_id])
    # Zeitplanfelder
    start_time = db.Column(db.DateTime, nullable=True)
    court = db.Column(db.String(120), nullable=True)
    # Ergebnistyp: normal | walkover_team1 | walkover_team2 | retirement_team1 | retirement_team2 | bye
    result_type = db.Column(db.String(30), default="normal", nullable=False)
    # Wann das Ergebnis erfasst wurde – Grundlage für "gerade eingetragen" auf der Anzeigetafel.
    result_entered_at = db.Column(db.DateTime, nullable=True)

class Verein(db.Model):
    """Gilt wie die Spieler für alle Turniere."""
    __tablename__ = "vereine"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    # Name ohne Unterschiede bei Groß-/Kleinschreibung und Leerzeichen; lower() der Datenbank kann keine Umlaute.
    schluessel = db.Column(db.String(400), nullable=False, unique=True)
    ort = db.Column(db.String(120), nullable=True)
    verband = db.Column(db.String(20), nullable=True)
    nummer = db.Column(db.String(20), nullable=True)
    herkunft = db.Column(db.String(20), nullable=False, default="Anmeldung")
    geprueft = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    @classmethod
    def mit_namen(cls, name):
        """Der Verein mit diesem Namen, sonst ein neuer, ungeprüfter; None ohne Namen."""
        name = " ".join((name or "").split())
        if not name:
            return None
        schluessel = name.casefold()
        verein = cls.query.filter_by(schluessel=schluessel).first()
        if verein is None:
            verein = cls(name=name, schluessel=schluessel)
            db.session.add(verein)
        return verein


class Player(db.Model):
    __tablename__ = "players"
    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(120), nullable=False)
    last_name = db.Column(db.String(120), nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    birth_year = db.Column(db.Integer, nullable=True)
    verein_id = db.Column(db.Integer, db.ForeignKey("vereine.id", name="fk_players_verein_id"), nullable=True)
    mobile_phone = db.Column(db.String(50), nullable=True)
    discipline = db.Column(db.String(50), nullable=True)  # Altfeld ohne Eingabe, wird nicht ausgewertet; maßgeblich ist gender
    gender = db.Column(db.String(10), nullable=True)  # 'Mann' | 'Frau' | None
    # Ende des letzten archivierten Turniers mit diesem Spieler, sonst Tag der Erfassung.
    zuletzt_dabei = db.Column(db.Date, nullable=False, default=date.today)
    # Möchte nicht zwei Jahre gespeichert bleiben, sondern nach dem Turnier gelöscht werden.
    loeschwunsch = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    lk = db.Column(db.Numeric(3, 1, asdecimal=False), nullable=True)
    nuliga_id = db.Column(db.String(20), nullable=True)
    # Zuletzt bei nuLiga nachgesehen; gilt für LK, ID-Nummer und Verein und erlischt, wenn sich eins davon ändert.
    lk_geprueft_am = db.Column(db.Date, nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])
    verein = db.relationship("Verein")
    turnierteilnahme = db.relationship("Turnierteilnahme", uselist=False, cascade="all")

    @property
    def club_name(self):
        return self.verein.name if self.verein else None

    @club_name.setter
    def club_name(self, name):
        verein = Verein.mit_namen(name)
        if verein is not self.verein:
            self.lk_geprueft_am = None
        self.verein = verein

    @property
    def lk_pruefung_gilt(self):
        return self.lk_geprueft_am is not None and date.today() - self.lk_geprueft_am <= LK_PRUEFUNG_GILT

    @property
    def lk_text(self):
        return "" if self.lk is None else f"{self.lk:.1f}".replace(".", ",")

    @property
    def fee(self):
        """Startgeld im aktuellen Turnier."""
        return (self.turnierteilnahme and self.turnierteilnahme.fee) or 0.0

    @fee.setter
    def fee(self, betrag):
        self._teilnahme().fee = betrag

    @property
    def games_played(self):
        """Gespielte Freizeitspiele im aktuellen Turnier."""
        return (self.turnierteilnahme and self.turnierteilnahme.games_played) or 0

    @games_played.setter
    def games_played(self, anzahl):
        self._teilnahme().games_played = anzahl

    def _teilnahme(self):
        if self.turnierteilnahme is None:
            self.turnierteilnahme = Turnierteilnahme()
        return self.turnierteilnahme

    @property
    def name(self):
        """Rückwärtskompatibilität: Kombiniere Vor- und Nachname"""
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def nur_nachname(self):
        """Persönliche Daten sind nach Ablauf der Frist gelöscht (`datenpflege.py`)."""
        return not self.first_name
    
    def get_age(self, jahr=None):
        """Alter im Turnierjahr: Turnierjahr minus Geburtsjahr, None ohne Geburtsjahr.

        Wer viele Spieler abfragt, gibt `jahr` mit, sonst liest jeder Aufruf die Einstellung.
        """
        if not self.birth_year:
            return None
        from tennis.einstellungen import turnierjahr
        return (jahr or turnierjahr()) - self.birth_year


class Turnierteilnahme(db.Model):
    """Was bei einem Spieler nur für ein Turnier gilt, über alle Kategorien hinweg."""
    __tablename__ = "turnierteilnahmen"
    __table_args__ = (db.UniqueConstraint("turnier_id", "player_id", name="uq_turnierteilnahme"),)
    id = db.Column(db.Integer, primary_key=True)
    turnier_id = turnier_spalte()
    player_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    fee = db.Column(db.Float, nullable=False, default=0.0)
    games_played = db.Column(db.Integer, nullable=False, default=0)


class PlayerAvailability(db.Model):
    """Zeitliche Einschränkung eines Spielers an einem bestimmten Turniertag.

    `available_from`/`available_until` sind jeweils optional: None bedeutet
    keine untere/obere Grenze an diesem Tag (z. B. nur `available_from` gesetzt
    heißt "ab dieser Uhrzeit verfügbar, danach den ganzen Tag").
    """
    __tablename__ = "player_availabilities"
    id = db.Column(db.Integer, primary_key=True)
    turnier_id = turnier_spalte()
    player_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    available_from = db.Column(db.Time, nullable=True)
    available_until = db.Column(db.Time, nullable=True)
    player = db.relationship("Player", foreign_keys=[player_id])

    #: „Kann an dem Tag gar nicht“ ist eine Verfügbarkeit bis 0 Uhr.
    GANZTAGS = time(0, 0)

    @property
    def ganztags(self):
        return self.available_until == self.GANZTAGS


class Participation(db.Model):
    """Teilnahme eines Spielers an einer Division/Kategorie."""
    __tablename__ = "participations"
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=False)
    registered_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    status = db.Column(db.String(20), default="active", nullable=False)  # active, withdrawn
    
    # Relationships
    player = db.relationship("Player", backref="participations")
    division = db.relationship("Division", backref="participations")
    
    # Unique constraint: Ein Spieler kann pro Division nur einmal teilnehmen
    __table_args__ = (
        db.UniqueConstraint('player_id', 'division_id', name='unique_participation'),
    )


class Anmeldung(db.Model):
    """Eine Anmeldung zum Turnier, egal ob am Telefon, online oder vom Admin.

    Steht das Team, gilt dessen Aufstellung (`spieler`). Die eigenen Spielerfelder zählen
    ohne Team: bei Partnersuche, im Einzel und nach dem Abmelden.
    """
    __tablename__ = "anmeldungen"
    id = db.Column(db.Integer, primary_key=True)
    turnier_id = turnier_spalte()
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    player1_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    player2_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=True)
    player3_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=True)
    bemerkung = db.Column(db.Text, nullable=True)
    teamname = db.Column(db.String(200), nullable=True)  # nur nach dem Abmelden, fürs Rückgängigmachen
    erstellt_am = db.Column(db.DateTime, default=datetime.now, nullable=False)
    geaendert_am = db.Column(db.DateTime, nullable=True)
    geprueft_am = db.Column(db.DateTime, nullable=True)  # zuletzt von einem Admin gesehen
    abgemeldet_am = db.Column(db.DateTime, nullable=True)
    eigene_division = db.relationship("Division", foreign_keys=[division_id])
    player1 = db.relationship("Player", foreign_keys=[player1_id])
    player2 = db.relationship("Player", foreign_keys=[player2_id])
    player3 = db.relationship("Player", foreign_keys=[player3_id])
    team = db.relationship("Team", back_populates="anmeldung", uselist=False)

    @property
    def division(self):
        return self.team.division if self.team else self.eigene_division

    @property
    def spieler(self):
        quelle = self.team or self
        return [p for p in (quelle.player1, quelle.player2, quelle.player3) if p]

    def setze_spieler(self, spieler):
        self.player1, self.player2, self.player3 = (list(spieler) + [None, None])[:3]

    @property
    def ist_neu(self):
        return self.geprueft_am is None

    @property
    def ist_geaendert(self):
        return bool(self.geprueft_am and self.geaendert_am and self.geaendert_am > self.geprueft_am)


class Group(db.Model):
    __tablename__ = "groups"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])

class Team(db.Model):
    __tablename__ = "teams"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    player1_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    player2_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=False)
    player3_id = db.Column(db.Integer, db.ForeignKey("players.id"), nullable=True)
    group_id = db.Column(db.Integer, db.ForeignKey("groups.id"), nullable=True)
    setzplatz = db.Column(db.Integer, nullable=True)  # Rang in der Setzliste der Kategorie, ab 1
    zurueckgezogen_am = db.Column(db.DateTime, nullable=True)  # siehe `planung/rueckzug.py`
    # Vor dem Auslosen zurückgezogen: in der Gruppentabelle hinten und nicht in der Endrunde. Wer erst
    # danach ausfällt, behält seinen Platz, damit niemand nachrückt.
    ohne_endrunde = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    anmeldung_id = db.Column(db.Integer, db.ForeignKey("anmeldungen.id", name="fk_teams_anmeldung"),
                             nullable=True)
    anmeldung = db.relationship("Anmeldung", back_populates="team")
    division = db.relationship("Division", foreign_keys=[division_id])
    player1 = db.relationship("Player", foreign_keys=[player1_id])
    player2 = db.relationship("Player", foreign_keys=[player2_id])
    player3 = db.relationship("Player", foreign_keys=[player3_id])
    group = db.relationship("Group", foreign_keys=[group_id])
    games_played = db.Column(db.Integer, default=0)
    
    def get_youngest_two_age_sum(self, jahr=None):
        """Berechne die Summe der Alter der beiden jüngsten Spieler."""
        ages = [p.get_age(jahr) for p in (self.player1, self.player2, self.player3)
                if p and p.birth_year]
        if len(ages) < 2:
            return None  # Nicht genügend Alter vorhanden
        
        # Sortiere aufsteigend und nimm die beiden kleinsten
        ages.sort()
        return ages[0] + ages[1]

class Match(MitErgebnis, db.Model):
    __tablename__ = "matches"
    id = db.Column(db.Integer, primary_key=True)
    round_no = db.Column(db.Integer, nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    team1_id = db.Column(db.Integer, db.ForeignKey("teams.id"), nullable=False)
    team2_id = db.Column(db.Integer, db.ForeignKey("teams.id"), nullable=False)
    satz1score1 = db.Column(db.Integer, nullable=True)
    satz1score2 = db.Column(db.Integer, nullable=True)
    satz2score1 = db.Column(db.Integer, nullable=True)
    satz2score2 = db.Column(db.Integer, nullable=True)
    satz3score1 = db.Column(db.Integer, nullable=True)
    satz3score2 = db.Column(db.Integer, nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])
    # Zeitplanfelder
    start_time = db.Column(db.DateTime, nullable=True)
    court = db.Column(db.String(120), nullable=True)
    round_label = db.Column(db.String(120), nullable=True)
    is_ko = db.Column(db.Boolean, default=False, nullable=False)
    result_type = db.Column(db.String(30), default="normal", nullable=False)
    result_entered_at = db.Column(db.DateTime, nullable=True)
    team1 = db.relationship("Team", foreign_keys=[team1_id])
    team2 = db.relationship("Team", foreign_keys=[team2_id])

class KoSlot(db.Model):
    """Reservierter KO-Termin, für den die Paarung noch nicht feststeht.

    Damit ist der Spielleiter-Ablaufplan schon vor der KO-Phase vollständig: der Slot trägt
    Zeit, Platz und die strukturelle Bezeichnung ("1. Gruppe A", "Sieger Viertelfinale 1").
    Sobald das echte Spiel existiert, übernimmt es Zeit und Platz des gleichnamigen Slots
    (utils.adopt_ko_slots) und der Slot wird gelöscht.
    """
    __tablename__ = "ko_slots"
    id = db.Column(db.Integer, primary_key=True)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    round_no = db.Column(db.Integer, nullable=False)
    label = db.Column(db.String(120), nullable=False)
    start_time = db.Column(db.DateTime, nullable=True)
    court = db.Column(db.String(120), nullable=True)
    team1_hint = db.Column(db.String(200), nullable=True)
    team2_hint = db.Column(db.String(200), nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])


class FreizeitMatch(MitErgebnis, db.Model):
    __tablename__ = 'freizeit_matches'
    id = db.Column(db.Integer, primary_key=True)
    round_no = db.Column(db.Integer, nullable=False)
    division_id = db.Column(db.Integer, db.ForeignKey("divisions.id"), nullable=True)
    team1_player1_id = db.Column(db.Integer, db.ForeignKey('players.id'), nullable=False)
    team1_player2_id = db.Column(db.Integer, db.ForeignKey('players.id'), nullable=True)
    team2_player1_id = db.Column(db.Integer, db.ForeignKey('players.id'), nullable=False)
    team2_player2_id = db.Column(db.Integer, db.ForeignKey('players.id'), nullable=True)
    satz1score1 = db.Column(db.Integer, nullable=True)
    satz1score2 = db.Column(db.Integer, nullable=True)
    satz2score1 = db.Column(db.Integer, nullable=True)
    satz2score2 = db.Column(db.Integer, nullable=True)
    satz3score1 = db.Column(db.Integer, nullable=True)
    satz3score2 = db.Column(db.Integer, nullable=True)
    start_time = db.Column(db.DateTime, nullable=True, default=datetime.utcnow)
    court = db.Column(db.String(120), nullable=True)
    result_type = db.Column(db.String(30), default="normal", nullable=False)
    result_entered_at = db.Column(db.DateTime, nullable=True)
    division = db.relationship("Division", foreign_keys=[division_id])
    team1_player1 = db.relationship('Player', foreign_keys=[team1_player1_id])
    team1_player2 = db.relationship('Player', foreign_keys=[team1_player2_id])
    team2_player1 = db.relationship('Player', foreign_keys=[team2_player1_id])
    team2_player2 = db.relationship('Player', foreign_keys=[team2_player2_id])

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    #: Schlüssel aus `zugriff.ROLLEN`.
    rolle = db.Column(db.String(20), default="anmeldung", nullable=False)
    gesperrt_am = db.Column(db.DateTime)

    @property
    def is_active(self):
        return self.gesperrt_am is None

    def get_id(self):
        """Kennung für Sitzung und Merker-Cookie; ein neues Passwort macht beide ungültig."""
        merkmal = hmac.new(str(current_app.secret_key).encode(), self.password_hash.encode(), "sha256")
        return f"{self.id}:{merkmal.hexdigest()[:32]}"

    def set_password(self, pw: str):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw: str):
        return check_password_hash(self.password_hash, pw)

class Setting(db.Model):
    __tablename__ = "settings"
    turnier_id = turnier_spalte(primary_key=True)
    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text, nullable=False)


class Aenderung(db.Model):
    """Eine Zeile im Änderungsprotokoll, geschrieben von `protokoll.py`.

    Verweise stehen ohne Fremdschlüssel, damit sie das Löschen überstehen. Namen gehören nie hierher.
    """
    __tablename__ = "aenderungen"
    id = db.Column(db.Integer, primary_key=True)
    turnier_id = turnier_spalte(index=True)
    am = db.Column(db.DateTime, nullable=False)
    konto_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    vorgang = db.Column(db.String(32), nullable=False, index=True)
    nimmt_zurueck = db.Column(db.String(32), nullable=True)
    art = db.Column(db.String(20), nullable=False)
    objekt_id = db.Column(db.Integer, nullable=False)
    division_id = db.Column(db.Integer, nullable=True)
    aktion = db.Column(db.String(12), nullable=False)  # angelegt | geaendert | geloescht
    vorher = db.Column(db.JSON(none_as_null=True), nullable=True)
    nachher = db.Column(db.JSON(none_as_null=True), nullable=True)
