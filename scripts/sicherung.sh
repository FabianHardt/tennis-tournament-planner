#!/usr/bin/env bash
# Sicherungen der Produktivdatenbank: jetzt | liste | wiederherstellen NAME
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/portainer.sh

require_var PORTAINER_URL
require_var PORTAINER_API_KEY
STACK_NAME="${STACK_NAME:-tennis-tournament-planner}"
PORTAINER_URL="${PORTAINER_URL%/}"
ermittle_endpoint

DIENST=$(container_von sicherung)
[ -n "$DIENST" ] || { echo "✗ Der Dienst 'sicherung' läuft im Stack '$STACK_NAME' nicht." >&2; exit 1; }

case "${1:-}" in
  jetzt|liste)
    fuehre_aus "$DIENST" python -m tennis.sicherung "$1"
    ;;
  wiederherstellen)
    NAME="${2:?Name der Sicherung fehlt, siehe: make sicherungen}"
    echo "Ersetzt alle Daten in '$STACK_NAME' durch $NAME."
    echo "Der jetzige Stand wird vorher gesichert. Die App ist kurz nicht erreichbar."
    read -r -p "Zum Bestätigen 'wiederherstellen' eintippen: " ANTWORT
    [ "$ANTWORT" = "wiederherstellen" ] || { echo "Abgebrochen, nichts geändert."; exit 1; }
    APP=$(container_von app)
    fuehre_aus "$DIENST" python -m tennis.sicherung wiederherstellen "$NAME"
    # Beim Start holt die App fehlende Migrationen nach.
    if [ -n "$APP" ] && docker_api POST "/containers/$APP/restart" --max-time 60; then
      echo "✓ Fertig, die App startet neu."
    else
      echo "⚠ Daten sind eingespielt. Bitte den Container 'app' in Portainer neu starten." >&2
      exit 1
    fi
    ;;
  *)
    echo "Aufruf: $0 jetzt | liste | wiederherstellen NAME" >&2
    exit 1
    ;;
esac
