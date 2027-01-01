"""Vereine als Vorschläge beim Eintippen. Zugeordnet wird über `player.club_name`."""
from tennis.models import Verein


def vorschlaege(auch_ungeprueft=False):
    """[{name, ort}] nach Namen. Ungeprüfte hat vielleicht gerade jemand frei eingetippt,
    deshalb gehören sie nicht auf öffentliche Seiten."""
    abfrage = Verein.query if auch_ungeprueft else Verein.query.filter(Verein.geprueft)
    return [{"name": v.name, "ort": v.ort or ""} for v in sorted(abfrage, key=lambda v: v.schluessel)]
