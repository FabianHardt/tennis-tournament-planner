#!/usr/bin/env bash
# Startet ein Release: prüft den Stand und pusht den Tag, den Rest macht .github/workflows/release.yml.
#   scripts/release.sh v1.2.0        oder v1.2.0-rc.1 für einen Kandidaten
#   PROBE=1 scripts/release.sh …     prüft nur
set -euo pipefail
cd "$(dirname "$0")/.."

GH_KONTO="${GH_KONTO:-FabianHardt}"
VERSION="${1:-}"
FORMAT='^v[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?$'

abbruch() { echo "✗ $1" >&2; exit 1; }

git_remote() {
  # shellcheck disable=SC2016
  GH_KONTO="$GH_KONTO" git -c credential.helper= \
    -c 'credential.helper=!f(){ echo username=$GH_KONTO; echo password=$(gh auth token -u $GH_KONTO); }; f' "$@"
}

# `sort -V` ordnet v1.0.0-rc.1 hinter v1.0.0 ein, mit dem Anhang -z stimmt die Reihenfolge.
hoechste() { sed '/-rc\./!s/$/-z/' | sort -V | tail -1 | sed 's/-z$//'; }

[[ "$VERSION" =~ $FORMAT ]] || abbruch "Aufruf: make release VERSION=v1.2.0 (Kandidat: v1.2.0-rc.1)"
[ -z "$(git status --porcelain --untracked-files=no)" ] || abbruch "Es gibt geänderte Dateien. Erst committen oder verwerfen."

git_remote fetch --quiet --tags origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] \
  || abbruch "Releases entstehen aus dem aktuellen main: git switch main && git pull"
if git rev-parse -q --verify "refs/tags/$VERSION" >/dev/null; then abbruch "Den Tag $VERSION gibt es schon."; fi

LETZTE="$(git tag -l 'v*' | grep -E "$FORMAT" | hoechste || true)"
if [ -n "$LETZTE" ] && [ "$(printf '%s\n' "$LETZTE" "$VERSION" | hoechste)" != "$VERSION" ]; then
  abbruch "$VERSION ist nicht höher als $LETZTE."
fi

echo "Release $VERSION aus $(git log -1 --format='%h %s')"
if [ -n "$LETZTE" ]; then
  echo ""
  echo "Neu seit $LETZTE:"
  git log --first-parent --format='  %h %s%n     %b' "$LETZTE..HEAD" | sed '/^ *$/d'
  if ! git diff --quiet "$LETZTE" HEAD -- migrations/versions; then
    echo ""
    echo "⚠ Enthält Datenbank-Migrationen, siehe Abschnitt Zurückrollen in deploy/README.md."
  fi
fi
echo ""

if [ "${PROBE:-0}" = 1 ]; then echo "✓ Alles bereit, nichts gepusht (PROBE=1)."; exit 0; fi

read -r -p "Zum Starten die Version eintippen: " ANTWORT
[ "$ANTWORT" = "$VERSION" ] || abbruch "Abgebrochen, nichts gepusht."

git tag -a "$VERSION" -m "$VERSION"
if ! git_remote push --quiet origin "refs/tags/$VERSION"; then
  git tag -d "$VERSION" >/dev/null
  abbruch "Der Push ist gescheitert, der lokale Tag ist wieder entfernt."
fi
echo "✓ $VERSION ist gepusht. GitHub testet, baut und legt den Release-Entwurf an:"
echo "  https://github.com/FabianHardt/tennis-tournament-planner/actions/workflows/release.yml"
