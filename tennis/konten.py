"""Konten anlegen, Rolle ändern, Passwort setzen und sperren."""
from datetime import datetime

from sqlalchemy import func

from tennis.extensions import db
from tennis.models import User
from tennis.zugriff import ROLLEN

PASSWORT_MINDESTENS = 8


class Abgelehnt(ValueError):
    """Die Änderung ist nicht erlaubt; der Text ist für die Oberfläche gedacht."""


def alle():
    """Aktive zuerst, darin nach Namen."""
    return User.query.order_by(User.gesperrt_am.isnot(None), func.lower(User.username)).all()


def name_vergeben(name):
    return User.query.filter(func.lower(User.username) == name.lower()).first() is not None


def _pruefe_rolle(rolle):
    if rolle not in ROLLEN:
        raise Abgelehnt("Bitte eine Rolle auswählen.")


def _pruefe_passwort(passwort):
    if len(passwort) < PASSWORT_MINDESTENS:
        raise Abgelehnt(f"Das Passwort braucht mindestens {PASSWORT_MINDESTENS} Zeichen.")


def _pruefe_letzter_admin(konto):
    # Die Sperre auf den Zeilen verhindert, dass sich zwei Admins gleichzeitig gegenseitig entfernen.
    admins = (User.query.filter_by(rolle="admin", gesperrt_am=None).order_by(User.id)
              .populate_existing().with_for_update().all())
    if admins == [konto]:
        raise Abgelehnt(f"„{konto.username}“ ist der letzte aktive Admin. Bitte zuerst ein anderes Konto zum Admin machen.")


def lege_an(name, rolle, passwort):
    name = " ".join(name.split())
    if not name:
        raise Abgelehnt("Bitte einen Benutzernamen eintragen.")
    if name_vergeben(name):
        raise Abgelehnt(f"Den Benutzernamen „{name}“ gibt es schon.")
    _pruefe_rolle(rolle)
    _pruefe_passwort(passwort)
    konto = User(username=name, rolle=rolle)
    konto.set_password(passwort)
    db.session.add(konto)
    db.session.commit()
    return konto


def setze_rolle(konto, rolle):
    _pruefe_rolle(rolle)
    if rolle != "admin":
        _pruefe_letzter_admin(konto)
    konto.rolle = rolle
    db.session.commit()


def setze_passwort(konto, passwort):
    _pruefe_passwort(passwort)
    konto.set_password(passwort)
    db.session.commit()


def sperre(konto):
    _pruefe_letzter_admin(konto)
    konto.gesperrt_am = konto.gesperrt_am or datetime.now()
    db.session.commit()


def entsperre(konto):
    konto.gesperrt_am = None
    db.session.commit()
