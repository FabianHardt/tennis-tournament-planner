"""Vergleicht zwei Coverage-Berichte (JSON) und endet mit 1, wenn die Abdeckung sinkt."""
import json
import os
import sys

# Einzelne Zweige hängen von der Uhrzeit des Laufs ab.
TOLERANZ = 0.05


def prozent(wert):
    return f"{wert:.2f}".replace(".", ",") + " %"


def vergleiche(basis, neu):
    """Gibt (bestanden, Bericht als Markdown) zurück."""
    alt_gesamt = basis["totals"]["percent_covered"]
    neu_gesamt = neu["totals"]["percent_covered"]
    differenz = neu_gesamt - alt_gesamt
    bestanden = differenz >= -TOLERANZ

    abstand = f"{differenz:+.2f}".replace(".", ",")
    zeilen = [
        "## Testabdeckung",
        "",
        f"{'✅' if bestanden else '❌'} **{prozent(neu_gesamt)}**, "
        f"`main`: {prozent(alt_gesamt)} ({abstand} Punkte)",
    ]
    schlechter = []
    for datei, werte in neu["files"].items():
        nachher = werte["summary"]["percent_covered"]
        vorher = basis["files"].get(datei, {}).get("summary", {}).get("percent_covered")
        if nachher < (neu_gesamt if vorher is None else vorher):
            schlechter.append((datei, vorher, nachher))
    if schlechter:
        zeilen += ["", "| Schlechter abgedeckt | `main` | jetzt |", "|---|---|---|"]
        zeilen += [
            f"| `{datei}` | {'neu' if vorher is None else prozent(vorher)} | {prozent(nachher)} |"
            for datei, vorher, nachher in schlechter
        ]
    return bestanden, "\n".join(zeilen) + "\n"


def main(argumente):
    berichte = []
    for pfad in argumente:
        with open(pfad, encoding="utf-8") as datei:
            berichte.append(json.load(datei))
    bestanden, bericht = vergleiche(*berichte)
    print(bericht)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as datei:
            datei.write(bericht)
    if not bestanden:
        print("::error::Die Testabdeckung ist schlechter als auf main.", file=sys.stderr)
    return 0 if bestanden else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:3]))
