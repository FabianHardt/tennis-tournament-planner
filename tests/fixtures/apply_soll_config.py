"""SOLL-Turnierkonfiguration auf die Divisionen anwenden (idempotent).

Setzt das Spielformat und die KO-Feldbreite so, wie im Testszenario gewünscht:

  * Gruppenphase:  langer Satz bis 9   (scoring_format   = long_to_9)
  * KO-Phase:      zwei Sätze normal   (ko_scoring_format = best_of_3)
  * KO-Feldbreite (ko_per_group):
      - 8er-Division (2 Gruppen à 4):  alle 8 ins KO   -> ko_per_group = 4
      - sonst (12er/4 Gruppen, 7er):   je 2 pro Gruppe -> ko_per_group = 2

Die 8er-Regel ("alle rücken vor") ist die Sonderregel aus dem SOLL; sie wird
strukturell erkannt (genau 2 Gruppen, jede mit >= 4 Teams), nicht am Namen.

Aufruf (lokal, gegen die Docker-DB):
    DATABASE_URL=postgresql+psycopg://tennis:tennis@127.0.0.1:5432/tennis \
        ./venv/bin/python tests/fixtures/apply_soll_config.py
"""
import os
import sys

# Repo-Root in den Importpfad, egal von wo das Skript aufgerufen wird.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app import app
from tennis.extensions import db
from tennis.models import Division, Group, Team


GROUP_SCORING = "long_to_9"
KO_SCORING = "best_of_3"


def apply_soll_config():
    changed = []
    for div in Division.query.order_by(Division.id).all():
        groups = Group.query.filter_by(division_id=div.id).all()
        n_groups = len(groups)
        n_teams = Team.query.filter_by(division_id=div.id).count()

        # 8er-Sonderfall: genau 2 Gruppen, jede >= 4 Teams -> alle 8 ins KO.
        group_sizes = [
            Team.query.filter_by(division_id=div.id, group_id=g.id).count()
            for g in groups
        ]
        all_advance = n_groups == 2 and all(s >= 4 for s in group_sizes) and group_sizes
        target_kpg = 4 if all_advance else 2

        before = (div.scoring_format, div.ko_scoring_format, div.ko_per_group)
        div.scoring_format = GROUP_SCORING
        div.ko_scoring_format = KO_SCORING
        div.ko_per_group = target_kpg
        after = (div.scoring_format, div.ko_scoring_format, div.ko_per_group)

        flag = "" if before == after else "  <-- geändert"
        changed.append(before != after)
        print(f"  {div.name:<14} teams={n_teams:<2} groups={n_groups} "
              f"-> scoring={div.scoring_format}, ko={div.ko_scoring_format}, "
              f"ko_per_group={div.ko_per_group}{flag}")

    db.session.commit()
    return any(changed)


if __name__ == "__main__":
    with app.app_context():
        print("SOLL-Konfiguration anwenden:")
        apply_soll_config()
    print("✓ Fertig.")
    sys.exit(0)
