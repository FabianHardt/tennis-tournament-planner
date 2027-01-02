import hmac
import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from tennis.extensions import db, login_manager, csrf, migrate, limiter
from sqlalchemy.exc import DataError
from werkzeug.middleware.proxy_fix import ProxyFix

#: Stehen im Repository, damit ließen sich Sitzungen fälschen.
OEFFENTLICHE_SCHLUESSEL = {"change-me-for-production", "dev-secret-change-in-production",
                           "ein-anderes-langes-zufaelliges-passwort"}


def create_app(test_config=None):
    # Use instance_relative_config so we can reliably locate the instance folder
    app = Flask(__name__, instance_relative_config=True)

    # Ensure instance folder exists (prevents sqlite 'unable to open database file')
    try:
        os.makedirs(app.instance_path, exist_ok=True)
    except Exception:
        # ignore permission errors here; they'll surface when SQLAlchemy tries to open the DB
        pass

    # DATABASE_URL ENV support: e.g. mysql+pymysql://user:pw@host:3306/dbname
    database_url = (
        (test_config or {}).get("SQLALCHEMY_DATABASE_URI")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("SQLALCHEMY_DATABASE_URI")
    )

    if not database_url:
        # default to sqlite in instance dir (absolute path)
        database_url = f"sqlite:///{os.path.join(app.instance_path, 'tournament.db')}"
    else:
        # Relative SQLite-Pfade gelten ab dem Projektverzeichnis, nicht ab dem Paket.
        if database_url.startswith("sqlite:///"):
            sqlite_path = database_url.replace("sqlite:///", "", 1)
            if not os.path.isabs(sqlite_path):
                sqlite_path = os.path.join(os.path.dirname(app.root_path), sqlite_path)
                database_url = f"sqlite:///{sqlite_path}"

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or "change-me-for-production"
    app.config["BETREIBER"] = {feld: os.environ.get(f"BETREIBER_{feld.upper()}", "").strip()
                               for feld in ("name", "strasse", "ort", "email", "telefon")}

    # Cookie-Hardening. SESSION_COOKIE_SECURE bleibt im lokalen Dev-Server (FLASK_DEBUG=true,
    # meist http://127.0.0.1) aus, da Browser "Secure"-Cookies über HTTP verwerfen; in Prod
    # (FLASK_DEBUG=false, immer HTTPS/HSTS) ist es an.
    is_debug = os.environ.get("FLASK_DEBUG", "true").lower() in ("1", "true", "yes")
    app.config["SESSION_COOKIE_SECURE"] = not is_debug
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["REMEMBER_COOKIE_SECURE"] = not is_debug
    app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
    app.config["REMEMBER_COOKIE_DURATION"] = timedelta(days=30)

    # Ohne Zeitlimit gilt ein CSRF-Token so lange wie die Sitzung. Die Voreinstellung von
    # einer Stunde lief beim Spielleiter regelmäßig ab, während das Formular offen lag –
    # das Absenden endete dann in "Bad Request: The CSRF token has expired". Der Schutz
    # bleibt: das Token hängt weiterhin an der Sitzung und lässt sich nicht erraten.
    app.config["WTF_CSRF_TIME_LIMIT"] = None

    if test_config:
        app.config.update(test_config)
    if not is_debug and app.config["SECRET_KEY"] in OEFFENTLICHE_SCHLUESSEL:
        raise RuntimeError("SECRET_KEY fehlt oder ist ein Beispielwert aus dem Quelltext. Damit könnte sich jeder "
                           "als Admin ausgeben. Einen eigenen Wert erzeugt: openssl rand -hex 32")

    # Nur hinter einem Proxy setzen: sonst könnte jeder Besucher seine IP selbst angeben.
    proxys = int(os.environ.get("TRUSTED_PROXIES") or 0)
    if proxys:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxys, x_proto=0, x_host=0)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Bitte melde dich an, um diese Seite zu öffnen."
    csrf.init_app(app)
    limiter.init_app(app)

    # Kontextprozessor für ko_enabled nach app-Initialisierung

    from tennis.division_utils import get_active_division, get_divisions
    from tennis.einstellungen import anmeldephase, einstellung, modus_aktiv, registrierung_gesperrt
    from tennis.anzeige import plaetze, texte
    from tennis.planung import vorgaben
    from tennis.wertung import ergebnisse, phasen, ruhmeshalle
    from tennis import datenpflege, duplikate, durchsage, konten, sicherung, turniere, utils, zugriff
    from tennis.models import angesehenes_archiv

    app.jinja_env.globals["darf"] = zugriff.darf
    from tennis import nuliga
    app.jinja_env.globals["ruhmeshalle_an"] = ruhmeshalle.eingeschaltet
    app.jinja_env.globals["nuliga_an"] = nuliga.eingeschaltet
    app.jinja_env.globals["app_version"] = os.environ.get("APP_VERSION", "entwicklung")
    app.jinja_env.globals["durchsage"] = durchsage.aktuelle
    app.jinja_env.filters["wochentag"] = lambda zeitpunkt: texte.WOCHENTAGE[zeitpunkt.weekday()]
    app.jinja_env.filters["tag_label"] = texte.tag_label
    app.jinja_env.globals["ergebnis"] = texte.format_score
    app.jinja_env.globals["wann_und_wo"] = texte.wann_und_wo
    app.jinja_env.globals["kurz_wann_und_wo"] = texte.kurz_wann_und_wo
    app.jinja_env.globals["ungefaehr_wann"] = texte.ungefaehr_wann
    app.jinja_env.globals["ko_anzeige_name"] = phasen.ko_anzeige_name
    app.jinja_env.globals["ergebnis_stand"] = ergebnisse.ergebnis_stand
    app.jinja_env.globals["sieger"] = lambda match: ergebnisse.determine_winner(match)["winner"]

    @app.context_processor
    def inject_archiv():
        return {"archiv": angesehenes_archiv()}

    @app.context_processor
    def inject_loeschfrist():
        """Erinnerung für Admins; gelöscht wird erst, wenn jemand bestätigt."""
        if not zugriff.darf("turniere") or angesehenes_archiv():
            return {"loeschfrist_abgelaufen": 0}
        return {"loeschfrist_abgelaufen": len(datenpflege.abgelaufene())}

    @app.context_processor
    def inject_duplikate():
        if not zugriff.darf("teilnehmer") or angesehenes_archiv():
            return {"doppelte_spieler": 0}
        return {"doppelte_spieler": duplikate.anzahl()}

    @app.context_processor
    def inject_sicherung():
        return {"sicherung_warnung": sicherung.warnung() if zugriff.darf("konfiguration") and not angesehenes_archiv() else None}

    @app.context_processor
    def inject_tabellenabweichung():
        """Kategorien, deren Auslosung nach einem späten Gruppenergebnis nicht mehr stimmt."""
        if not zugriff.darf("spielplan") or angesehenes_archiv():
            return {"abweichende_kategorien": []}
        return {"abweichende_kategorien": ko.abweichende_kategorien()}

    @app.context_processor
    def inject_flags():
        try:
            active_div = get_active_division()
            platzsicht = plaetze.fuer_angemeldete()

            def tname(team):
                return texte.team_display_name(team, active_div)

            return {
                "ko_enabled": modus_aktiv("ko_enabled"),
                "roundrobin_enabled": modus_aktiv("roundrobin_enabled"),
                "swiss_enabled": modus_aktiv("swiss_enabled"),
                "freizeit_enabled": modus_aktiv("freizeit_enabled"),
                "self_registration_enabled": registrierung_gesperrt() is None,
                "anmeldephase": anmeldephase(),
                "draws_allowed": modus_aktiv("draws_allowed"),
                "platzsicht": platzsicht,
                "ca": platzsicht.ca,
                "active_division": active_div,
                "divisions": get_divisions(include_admin=zugriff.darf("kategorien")),
                "tournament_name": einstellung("tournament_name", "Tennis Turnier"),
                "welcome_text": einstellung("welcome_text"),
                "is_singles": texte.is_singles_division(active_div),
                "nur_vorab": not zugriff.darf("namen_immer") and zugriff.namen_verborgen(),
                "tname": tname,
                **vorgaben.get_planungs_defaults(),
                "turnier_plaetze": vorgaben.turnier_plaetze(),
            }
        except Exception:
            return {
                "draws_allowed": True,
                "ko_enabled": True,
                "roundrobin_enabled": True,
                "swiss_enabled": True,
                "freizeit_enabled": False,
                "self_registration_enabled": False,
                "anmeldephase": True,
                "platzsicht": None,
                "ca": "",
                "active_division": None,
                "divisions": [],
                "tournament_name": "Tennis Turnier",
                "welcome_text": "",
                "is_singles": False,
                "nur_vorab": False,
                "tname": lambda t: (t.name if t else "–"),
                **vorgaben.PLANUNG_DEFAULTS,
            }

    # Importiere und registriere Blueprints nach Initialisierung
    from tennis.models import User
    from tennis.routes.anmeldungen import anmeldungen_bp
    from tennis.routes.players import players_bp
    from tennis.routes.teams import teams_bp
    from tennis.routes.groups import groups_bp
    from tennis.routes.schedule import schedule_bp
    from tennis.routes import ko
    from tennis.routes.ko import ko_bp
    from tennis.routes.auth import auth_bp
    from tennis.routes.main import main_bp, vorab_seite
    from tennis.routes.config import config_bp
    from tennis.routes.swiss import swiss_bp
    from tennis.routes.freizeit import freizeit_bp
    from tennis.routes.divisions import divisions_bp
    from tennis.routes.handbuch import handbuch_bp
    from tennis.routes.export_images import export_bp
    from tennis.routes.konten import konten_bp
    from tennis.routes.durchsage import durchsage_bp
    from tennis.routes.turniere import turniere_bp
    from tennis.routes.ruhmeshalle import ruhmeshalle_bp
    from tennis.routes.termine import termine_bp
    from tennis.routes.platzvergabe import platzvergabe_bp
    from tennis.routes.verschieben import verschieben_bp
    from tennis.routes.aenderungen import aenderungen_bp
    from tennis.routes.nuliga import nuliga_bp
    from tennis.routes.vereine import vereine_bp

    app.register_blueprint(anmeldungen_bp)
    app.register_blueprint(players_bp)
    app.register_blueprint(teams_bp)
    app.register_blueprint(groups_bp)
    app.register_blueprint(schedule_bp)
    app.register_blueprint(ko_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(config_bp)
    app.register_blueprint(swiss_bp)
    app.register_blueprint(freizeit_bp)
    app.register_blueprint(divisions_bp)
    app.register_blueprint(handbuch_bp)
    app.register_blueprint(export_bp)
    app.register_blueprint(konten_bp)
    app.register_blueprint(durchsage_bp)
    app.register_blueprint(turniere_bp)
    app.register_blueprint(ruhmeshalle_bp)
    app.register_blueprint(termine_bp)
    app.register_blueprint(platzvergabe_bp)
    app.register_blueprint(verschieben_bp)
    app.register_blueprint(aenderungen_bp)
    app.register_blueprint(vereine_bp)
    app.register_blueprint(nuliga_bp)

    app.before_request(zugriff.sperre_ohne_angabe)
    app.before_request(turniere.waehle_ansicht)

    @app.before_request
    def archiv_nur_ansehen():
        if angesehenes_archiv() is None:
            return None
        if request.endpoint in ("schedule.my_schedule", "schedule.my_schedule_ics"):
            flash("„Mein Spielplan“ gibt es nur für das aktuelle Turnier.", "warning")
            return redirect(url_for("main.index"))
        frei = request.blueprint == "turniere" or request.endpoint in ("auth.logout", "divisions.division_select")
        if turniere.gesperrt() and request.method not in ("GET", "HEAD", "OPTIONS") and not frei:
            raise turniere.Schreibgeschuetzt
        return None

    @app.errorhandler(turniere.Schreibgeschuetzt)
    def archiv_ist_geschuetzt(e):
        db.session.rollback()
        flash("Nichts geändert: Dieses Turnier ist archiviert und schreibgeschützt. Für Korrekturen "
              "lässt es sich hier öffnen.", "warning")
        return redirect(url_for("turniere.liste"))

    @app.before_request
    def namen_nur_zum_turnier():
        if (request.endpoint in zugriff.SEITEN_MIT_NAMEN and not zugriff.darf("namen_immer")
                and zugriff.namen_verborgen()):
            return vorab_seite(), 403

    @login_manager.user_loader
    def load_user(user_id):
        nummer = user_id.partition(":")[0]
        user = db.session.get(User, int(nummer)) if nummer.isdecimal() else None
        gueltig = user and user.is_active and hmac.compare_digest(user.get_id().encode(), user_id.encode())
        return user if gueltig else None

    # --- CLI: create-admin direkt an App ---
    @app.cli.command("create-admin")
    def create_admin():
        """
        Interaktive Admin-Erstellung:
        flask --app app create-admin
        """
        konto_anlegen("Admin", "admin")

    @app.cli.command("create-anmeldezugang")
    def create_anmeldezugang():
        """Zugang anlegen, der nur Anmeldungen aufnehmen und ändern darf."""
        konto_anlegen("Anmeldezugang", "anmeldung")

    def konto_anlegen(art, rolle):
        username = input(f"{art}-Benutzername: ").strip()
        if not username:
            print("Abbruch: kein Benutzername.")
            return
        if konten.name_vergeben(username):
            print("Benutzer existiert bereits.")
            return
        from getpass import getpass
        pw1 = getpass("Passwort: ")
        pw2 = getpass("Passwort wiederholen: ")
        if pw1 != pw2 or not pw1:
            print("Passwörter stimmen nicht überein / leer.")
            return
        u = User(username=username, rolle=rolle)
        u.set_password(pw1)
        db.session.add(u)
        db.session.commit()
        print(f"{art} '{username}' angelegt.")

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("404.html"), 404

    @app.errorhandler(429)
    def zu_viele_anfragen(e):
        return render_template("429.html"), 429

    @app.errorhandler(DataError)
    @app.errorhandler(OverflowError)
    def ungueltige_eingabe(e):
        """Zu lange Texte, zu große Zahlen und Nullzeichen, die erst die Datenbank ablehnt."""
        app.logger.warning("Ungültige Eingabe auf %s %s", request.method, request.path, exc_info=e)
        db.session.rollback()
        if request.method != "POST":
            return render_template("404.html"), 404
        flash("Das konnte nicht gespeichert werden: Eine Angabe ist zu lang, zu groß oder "
              "enthält unzulässige Zeichen.", "error")
        return redirect(utils.eigenes_ziel(request.referrer, url_for("main.index")))

    @app.errorhandler(CSRFError)
    def csrf_abgelaufen(e):
        """Statt einer nackten 400-Seite zurück zum Formular mit einem Hinweis.

        Kann trotz WTF_CSRF_TIME_LIMIT=None noch auftreten, etwa wenn der Server neu
        startet (neuer SECRET_KEY) oder die Sitzung serverseitig weg ist. Ein Nutzer,
        der gerade ein Ergebnis eintippt, soll dann nicht auf einer Fehlerseite landen.
        """
        flash("Die Sitzung war zu lange offen. Bitte die Eingabe erneut absenden.",
              "warning")
        return redirect(utils.eigenes_ziel(request.referrer, url_for("main.index"))), 302

    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        # 'unsafe-inline' ist nötig, solange Templates mit inline style="..."/<script>
        # arbeiten (durchgängig im Codebase der Fall); schränkt aber trotzdem das Laden
        # externer Ressourcen und Exfiltration per <img>/fetch auf fremde Hosts ein.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )
        return response

    return app
