from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user
from tennis import anmeldungen, vereine
from tennis.extensions import db, limiter
from tennis.models import Player, Team, User, geburtsjahr_aus, geschlecht_aus
from tennis.einstellungen import einstellung_zahl, registrierung_gesperrt, turnierjahr
from tennis.zugriff import ROLLEN, oeffentlich

auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/login", methods=["GET", "POST"])
@oeffentlich
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password", "")
        remember = True if request.form.get("remember") else False

        user = User.query.filter_by(username=username).first()

        if not user or not user.check_password(password):
            flash("Bitte überprüfen Sie Ihre Anmeldedaten und versuchen Sie es erneut.")
            return redirect(url_for("auth.login"))

        if not user.is_active:
            flash("Dieses Konto ist gesperrt. Bitte wende dich an einen Admin.", "error")
            return redirect(url_for("auth.login"))

        rolle = ROLLEN.get(user.rolle, ROLLEN["anmeldung"])
        dauer = rolle.angemeldet_bleiben
        login_user(user, remember=remember or dauer is not None, duration=dauer)
        return redirect(url_for(rolle.startseite))

    return render_template("login.html")

@auth_bp.route("/logout", methods=["POST"])
@oeffentlich
def logout():
    logout_user()
    return redirect(url_for("main.index"))

@auth_bp.route("/register", methods=["GET", "POST"])
@oeffentlich
@limiter.limit("20 per hour", methods=["POST"])
def register():
    grund = registrierung_gesperrt()
    if grund:
        flash(grund, "warning")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        # Formular-Daten holen
        team_name = request.form.get("team_name", "").strip()
        privacy_accepted = request.form.get("privacy_accepted")

        p1_first = request.form.get("player1_first_name", "").strip()
        p1_last = request.form.get("player1_last_name", "").strip()
        p1_club = request.form.get("player1_club", "").strip()
        p1_mobile = request.form.get("player1_mobile", "").strip()
        p1_jahr_str = request.form.get("player1_birth_year", "").strip()
        p1_gender = geschlecht_aus(request.form, "player1_gender")

        p2_first = request.form.get("player2_first_name", "").strip()
        p2_last = request.form.get("player2_last_name", "").strip()
        p2_club = request.form.get("player2_club", "").strip()
        p2_mobile = request.form.get("player2_mobile", "").strip()
        p2_jahr_str = request.form.get("player2_birth_year", "").strip()
        p2_gender = geschlecht_aus(request.form, "player2_gender")

        p3_first = request.form.get("player3_first_name", "").strip()
        p3_last = request.form.get("player3_last_name", "").strip()
        p3_club = request.form.get("player3_club", "").strip()
        p3_mobile = request.form.get("player3_mobile", "").strip()
        p3_jahr_str = request.form.get("player3_birth_year", "").strip()
        p3_gender = geschlecht_aus(request.form, "player3_gender")

        # Validierung
        if not all([p1_first, p1_last, p2_first, p2_last, p1_club, p2_club, p1_jahr_str, p2_jahr_str]):
            flash("Bitte füllen Sie alle Pflichtfelder aus.", "error")
            return redirect(url_for("auth.register"))

        if not (p1_mobile or p2_mobile or p3_mobile):
            flash("Bitte geben Sie mindestens eine Handynummer pro Team an.", "error")
            return redirect(url_for("auth.register"))

        if (p3_first or p3_last) and not p3_jahr_str:
            flash("Bitte geben Sie das Geburtsjahr von Spieler 3 an.", "error")
            return redirect(url_for("auth.register"))

        if not privacy_accepted:
            flash("Bitte akzeptieren Sie die Datenschutzerklärung.", "error")
            return redirect(url_for("auth.register"))

        try:
            p1_jahr = geburtsjahr_aus(request.form, "player1_birth_year")
            p2_jahr = geburtsjahr_aus(request.form, "player2_birth_year")
            p3_jahr = geburtsjahr_aus(request.form, "player3_birth_year") if (p3_first or p3_last) else None
        except ValueError:
            flash("Ungültiges Geburtsjahr. Bitte vierstellig angeben, zum Beispiel 1965.", "error")
            return redirect(url_for("auth.register"))

        # Mindestalter prüfen
        minimum_age = einstellung_zahl("minimum_age")

        if minimum_age > 0:
            jahr = turnierjahr()
            if any(j and jahr - j < minimum_age for j in (p1_jahr, p2_jahr, p3_jahr)):
                flash(f"Sie müssen im Turnierjahr mindestens {minimum_age} Jahre alt sein, um sich zu registrieren.", "error")
                return redirect(url_for("auth.register"))

        # Automatischer Teamname
        if not team_name:
            team_name = f"{p1_first} {p1_last} & {p2_first} {p2_last}"
            if p3_first or p3_last:
                team_name += f" & {p3_first} {p3_last}"

        # Spieler und Team erstellen
        try:
            player1 = Player(
                first_name=p1_first,
                last_name=p1_last,
                club_name=p1_club,
                mobile_phone=p1_mobile or None,
                birth_year=p1_jahr,
                gender=p1_gender,
                division_id=None,
            )
            player2 = Player(
                first_name=p2_first,
                last_name=p2_last,
                club_name=p2_club,
                mobile_phone=p2_mobile or None,
                birth_year=p2_jahr,
                gender=p2_gender,
                division_id=None,
            )
            db.session.add(player1)
            db.session.add(player2)

            player3 = None
            if p3_first or p3_last:
                player3 = Player(
                    first_name=p3_first,
                    last_name=p3_last,
                    club_name=p3_club if p3_club else None,
                    mobile_phone=p3_mobile or None,
                    birth_year=p3_jahr,
                    gender=p3_gender,
                    division_id=None,
                )
                db.session.add(player3)

            db.session.flush()

            new_team = Team(
                name=team_name,
                division_id=None,
                player1_id=player1.id,
                player2_id=player2.id,
                player3_id=player3.id if player3 else None,
            )
            db.session.add(new_team)
            db.session.flush()
            anmeldungen.verknuepfe(new_team, gesehen=False)
            db.session.commit()
            flash("Registrierung erfolgreich! Ihr Team wurde angelegt.", "success")
            return redirect(url_for("main.index"))
        except Exception:
            db.session.rollback()
            flash("Ein Fehler ist aufgetreten. Bitte versuchen Sie es später erneut.", "error")
            return redirect(url_for("auth.register"))
    
    # GET-Request: Formular anzeigen
    return render_template("register.html", vereine=vereine.vorschlaege())
