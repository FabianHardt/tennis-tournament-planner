"""Warten und Aufräumen beim Deploy (scripts/portainer.sh), mit einem nachgestellten Portainer."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

WURZEL = Path(__file__).parent.parent
pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("jq")), reason="braucht bash und jq")

# Antwortet je Adresse der Reihe nach mit den vorbereiteten Zeilen, die letzte bleibt stehen.
CURL = r"""#!/usr/bin/env bash
methode=GET
for a in "$@"; do
  [ "$vor" = -X ] && methode="$a"
  vor="$a"
  case "$a" in http://*) url="$a" ;; esac
done
echo "$methode $url" >> "$ABLAGE/aufrufe"
case "$url" in
  */images/json) datei=images ;;
  */images/*) [[ "$url" != *benutzt ]]; exit ;;
  */logs*) datei=logs ;;
  */containers/json) datei=liste ;;
  */containers/*) datei=container ;;
  */api/stacks/*) datei=stack ;;
esac
head -1 "$ABLAGE/$datei"
if [ "$(wc -l < "$ABLAGE/$datei")" -gt 1 ]; then sed 1d "$ABLAGE/$datei" > "$ABLAGE/neu"; mv "$ABLAGE/neu" "$ABLAGE/$datei"; fi
"""


@pytest.fixture
def bash(tmp_path):
    (tmp_path / "bin").mkdir()
    curl = tmp_path / "bin" / "curl"
    curl.write_text(CURL, encoding="utf-8")
    curl.chmod(0o755)

    def lauf(befehl, **antworten):
        antworten = {"liste": [[{"Id": "abc"}]], "logs": ["Traceback: kaputt"], **antworten}
        for name, zeilen in antworten.items():
            (tmp_path / name).write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")
        umgebung = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "ABLAGE": str(tmp_path),
                    "PORTAINER_URL": "http://portainer", "PORTAINER_API_KEY": "x", "PORTAINER_ENDPOINT_ID": "1",
                    "STACK_NAME": "tennis", "DEPLOY_WARTEN": "2", "DEPLOY_TAKT": "0.1"}
        ergebnis = subprocess.run(["bash", "-c", f"set -euo pipefail; source '{WURZEL}/scripts/portainer.sh'; {befehl}"],
                                  cwd=tmp_path, env=umgebung, capture_output=True, text=True, timeout=30)
        return ergebnis, (tmp_path / "aufrufe").read_text(encoding="utf-8")
    return lauf


def _app(zustand, neustarts=0):
    return {"RestartCount": neustarts, "State": {"Status": "running", "Health": {"Status": zustand}}}


def test_wartet_bis_stack_aktiv_und_app_gesund(bash):
    ergebnis, aufrufe = bash("warte_auf_stack 7", stack=[{"Status": 3}, {"Status": 3}, {"Status": 1}],
                             container=[_app("starting"), _app("healthy")])
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert aufrufe.count("/api/stacks/7") == 3 and aufrufe.count("/containers/abc/json") == 2


@pytest.mark.parametrize("stack, container, meldung", [
    ({"Status": 4, "DeploymentStatus": [{"Status": 4, "Message": "pull failed"}]}, _app("healthy"), "pull failed"),
    ({"Status": 3}, _app("healthy"), "noch um"),
    ({"Status": 1}, _app("unhealthy"), "Traceback: kaputt"),
    ({"Status": 1}, _app("starting", neustarts=3), "Traceback: kaputt"),
    ({"Status": 1}, _app("starting"), "nicht gesund (starting)"),
])
def test_meldet_gescheiterten_start(bash, stack, container, meldung):
    ergebnis, _ = bash("warte_auf_stack 7", stack=[stack], container=[container])
    assert ergebnis.returncode == 1 and meldung in ergebnis.stderr


def test_raeumt_nur_alte_eigene_images_weg(bash):
    images = [{"Created": 5, "RepoTags": ["reg:5/app:neu", "reg:5/app:latest"]}, {"Created": 1, "RepoTags": ["reg:5/app:alt"]},
              {"Created": 4, "RepoTags": ["reg:5/app:vorher"]}, {"Created": 2, "RepoTags": ["reg:5/app:benutzt"]},
              {"Created": 0, "RepoTags": ["postgres:16"]}, {"Created": 0, "RepoTags": None}]
    ergebnis, aufrufe = bash("raeume_host_auf reg:5/app 2", images=[images])
    assert ergebnis.returncode == 0, ergebnis.stderr
    geloescht = [z.rsplit(":", 1)[1] for z in aufrufe.splitlines() if z.startswith("DELETE")]
    assert geloescht == ["benutzt", "alt"]
    assert "benutzt übersprungen" in ergebnis.stdout and "1 Image(s) entfernt" in ergebnis.stdout
