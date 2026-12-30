import os

from flask import Blueprint, abort, redirect, send_from_directory, url_for
from werkzeug.utils import safe_join
from tennis.zugriff import braucht, darf, oeffentlich

handbuch_bp = Blueprint("handbuch", __name__)

# Gebaut mit `make docs`, siehe site_dir in mkdocs.yml und mkdocs-spieler.yml.
_BUILD_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "handbuch_build"
)


def _datei(handbuch, subpath):
    """Pfad der Datei innerhalb des Handbuchs, für Verzeichnisse deren index.html; sonst None."""
    wurzel = os.path.join(_BUILD_DIR, handbuch)
    voll = safe_join(wurzel, subpath)
    if voll and os.path.isdir(voll):
        voll = os.path.join(voll, "index.html")
    return os.path.relpath(voll, wurzel) if voll and os.path.isfile(voll) else None


def _liefere(handbuch, endpunkt, subpath):
    datei = _datei(handbuch, subpath)
    if datei is None:
        abort(404)
    # Ohne Schrägstrich am Ende zeigen die relativen Links der Seite ins Leere.
    if subpath and not subpath.endswith("/") and os.path.basename(datei) != os.path.basename(subpath):
        return redirect(url_for(endpunkt, subpath=subpath + "/"))
    return send_from_directory(os.path.join(_BUILD_DIR, handbuch), datei)


@handbuch_bp.route("/handbuch")
@oeffentlich
def handbuch_root():
    return redirect(url_for("handbuch.spieler", subpath=""))


@handbuch_bp.route("/handbuch/", defaults={"subpath": ""})
@handbuch_bp.route("/handbuch/<path:subpath>")
@oeffentlich
def spieler(subpath):
    if _datei("spieler", subpath) is None:
        # Adressen aus der Zeit, als es nur ein Handbuch gab.
        if subpath.strip("/") == "anzeige" and not darf("handbuch"):
            return redirect(url_for("handbuch.spieler", subpath="mein-spielplan/"))
        if _datei("turnierleitung", subpath):
            return redirect(url_for("handbuch.turnierleitung", subpath=subpath))
    return _liefere("spieler", "handbuch.spieler", subpath)


@handbuch_bp.route("/handbuch/turnierleitung/", defaults={"subpath": ""})
@handbuch_bp.route("/handbuch/turnierleitung/<path:subpath>")
@braucht("handbuch")
def turnierleitung(subpath):
    return _liefere("turnierleitung", "handbuch.turnierleitung", subpath)
