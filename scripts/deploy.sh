#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────────────
# Tennis Tournament Planner — Deploy auf Portainer-Host.
#
# Ablauf:
#   1) App-Image bauen (lokal mit `docker compose build`) und via skopeo mit
#      Version + ``latest`` in die Registry pushen
#   2) Bei einem Release (Argument v1.2.0) stattdessen das fertige Image aus
#      GHCR in die Registry kopieren
#   3) Datenbank sichern, dann Portainer-Stack via API anlegen (erstes Mal)
#      oder updaten mit Pull
#
# Konfiguration kommt aus deploy/.env.deploy (siehe Beispiel) ODER aus
# Umgebungsvariablen. Letztere überschreiben Datei-Werte.
#
# Voraussetzungen lokal: docker, skopeo, jq, curl
# Voraussetzung auf Portainer-Host: Docker-Daemon kennt die Registry als
# ``insecure-registry`` (siehe deploy/README.md).
# ──────────────────────────────────────────────────────────────────────────
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

# Lädt deploy/.env.deploy und stellt die Portainer-Funktionen bereit.
source scripts/portainer.sh

# ──────────────────────────────────────────────────────────────────────────
# Pflichtprüfung
# ──────────────────────────────────────────────────────────────────────────
require_var REGISTRY
require_var PORTAINER_URL
require_var PORTAINER_API_KEY
require_var POSTGRES_PASSWORD
require_var SECRET_KEY
require_var BETREIBER_NAME
require_var BETREIBER_STRASSE
require_var BETREIBER_ORT
require_var BETREIBER_EMAIL
require_var SICHERUNG_NFS_SERVER
require_var SICHERUNG_NFS_PATH

for tool in docker skopeo jq curl gh; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "✗ Werkzeug nicht installiert: $tool" >&2
    echo "  brew install $tool" >&2
    exit 1
  }
done

STACK_NAME="${STACK_NAME:-tennis-tournament-planner}"
PORTAINER_URL="${PORTAINER_URL%/}"  # Trailing-Slash weg
# Das Argument geht vor, denn portainer.sh überschreibt VERSION mit dem Wert aus .env.deploy.
VERSION="${1:-${VERSION:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d-%H%M%S)}}"
export VERSION
GH_KONTO="${GH_KONTO:-FabianHardt}"
GH_REPO="FabianHardt/tennis-tournament-planner"
RELEASE=0
if [[ "$VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?$ ]]; then
  RELEASE=1
elif [[ "$VERSION" =~ ^v?[0-9]+\. ]]; then
  echo "✗ $VERSION ist keine Release-Version, erwartet wird z. B. v1.2.0." >&2
  exit 1
fi
APP_REPO="$REGISTRY/tennis-tournament-planner"

# ──────────────────────────────────────────────────────────────────────────
# Portainer-Endpoint ermitteln/validieren.
#
# Portainer nummeriert Docker-Umgebungen mit IDs (oft 1, kann aber jede
# andere Zahl sein). Wir lassen uns die Liste vom Server holen statt einen
# Default zu raten:
#  - Genau eine Umgebung & keine ENDPOINT_ID gesetzt → diese nehmen.
#  - Mehrere Umgebungen ohne explizite ENDPOINT_ID → klar abbrechen.
#  - Gesetzte ENDPOINT_ID nicht in der Liste → die verfügbaren ausgeben.
# ──────────────────────────────────────────────────────────────────────────
ermittle_endpoint

cat <<EOF
─────────────────────────────────────────────
  Deploy: tennis-tournament-planner
  Version     : $VERSION ($([ "$RELEASE" = 1 ] && echo "Release" || echo "lokaler Stand, kein Release"))
  Registry    : $REGISTRY
  Portainer   : $PORTAINER_URL
  Stack       : $STACK_NAME (endpoint $PORTAINER_ENDPOINT_ID)
─────────────────────────────────────────────
EOF

# ──────────────────────────────────────────────────────────────────────────
# 1) + 2) Image in die Registry bringen (TLS-Verify aus, sie läuft auf HTTP)
# ──────────────────────────────────────────────────────────────────────────
baue_und_pushe() {
  echo ""
  echo "Schritt 1/3: Image bauen"
  docker compose -f deploy/docker-compose.yml build --pull app

  echo ""
  echo "Schritt 2/3: Push in $REGISTRY"
  for tag in "$VERSION" latest; do
    local target="$APP_REPO:$tag"
    docker tag tennis-tournament-planner:latest "$target"
    echo "  → $target"
    skopeo copy --dest-tls-verify=false "docker-daemon:$target" "docker://$target" >/dev/null
  done
}

hole_release() {
  echo ""
  echo "Schritt 1/3: Release $VERSION prüfen"
  local token entwurf quelle
  token=$(gh auth token -u "$GH_KONTO")
  entwurf=$(GH_TOKEN="$token" gh release view "$VERSION" -R "$GH_REPO" --json isDraft --jq .isDraft) || {
    echo "✗ Das Release $VERSION gibt es nicht." >&2; exit 1; }
  [ "$entwurf" = false ] || { echo "✗ $VERSION ist noch ein Entwurf. Erst auf GitHub veröffentlichen." >&2; exit 1; }
  # Aus dem Tag, damit Stack und Image zusammenpassen.
  COMPOSE_BODY=$(GH_TOKEN="$token" gh api -H 'Accept: application/vnd.github.raw' \
    "repos/$GH_REPO/contents/deploy/docker-compose.prod.yml?ref=$VERSION")

  echo ""
  echo "Schritt 2/3: Image aus GHCR nach $REGISTRY kopieren"
  AUTHFILE=$(mktemp -d)/auth.json
  trap 'rm -rf "$(dirname "$AUTHFILE")"' EXIT
  printf '%s' "$token" | skopeo login --authfile "$AUTHFILE" -u "$GH_KONTO" --password-stdin ghcr.io >/dev/null
  quelle="ghcr.io/$(printf '%s' "$GH_REPO" | tr '[:upper:]' '[:lower:]'):$VERSION"
  for tag in "$VERSION" latest; do
    echo "  → $APP_REPO:$tag"
    skopeo copy --src-authfile "$AUTHFILE" --override-os linux --override-arch arm64 --preserve-digests \
      --dest-tls-verify=false "docker://$quelle" "docker://$APP_REPO:$tag" >/dev/null
  done
}

if [ "$RELEASE" = 1 ]; then hole_release; else baue_und_pushe; fi

# ──────────────────────────────────────────────────────────────────────────
# 2b) Alte lokale Tags aufräumen
#
# Jeder Deploy legt ein weiteres ~800-MB-Image an; nach ein paar Wochen sind das
# zweistellige Gigabyte, die niemand mehr braucht — das Image liegt ja in der
# Registry. Hier fallen nur die *lokalen* Tags dieses Projekts weg, und erst
# nachdem der Push durch ist.
#
# Drei Versionen reichen als Rückfallebene: die laufende und zwei Vorgänger. Wer
# weiter zurück muss, baut aus dem Git-Stand neu — der Tag ist ja der Commit.
# KEEP_IMAGES=0 schaltet das Aufräumen ganz ab.
# ──────────────────────────────────────────────────────────────────────────
KEEP_IMAGES="${KEEP_IMAGES:-3}"

if [ "$RELEASE" = 0 ] && [ "$KEEP_IMAGES" -gt 0 ] 2>/dev/null; then
  echo ""
  echo "Alte lokale Images aufräumen (die letzten $KEEP_IMAGES bleiben)"

  # Nach Erstellungszeit absteigend, ``latest`` und den frischen Tag ausgenommen —
  # die zeigen auf dasselbe Image und würden den Zähler verfälschen.
  VERALTET=$(docker images "$APP_REPO" --format '{{.Tag}}\t{{.CreatedAt}}' \
    | grep -v '^latest	' \
    | grep -v "^$VERSION	" \
    | sort -k2 -r \
    | tail -n "+$KEEP_IMAGES" \
    | cut -f1)

  if [ -z "$VERALTET" ]; then
    echo "  → nichts zu entfernen"
  else
    ANZAHL=0
    for tag in $VERALTET; do
      if docker rmi "$APP_REPO:$tag" >/dev/null 2>&1; then
        echo "  ✂ $tag"
        ANZAHL=$((ANZAHL + 1))
      else
        # Ein Tag, den ein Container noch benutzt, bleibt einfach stehen.
        echo "  … $tag übersprungen (noch in Benutzung)"
      fi
    done
    echo "  → $ANZAHL Image(s) entfernt"
  fi
fi

# ──────────────────────────────────────────────────────────────────────────
# 2c) Alte Tags in der Registry aufräumen
#
# Die Registry wächst sonst genauso mit — dort liegen die Images nur ein zweites
# Mal. Gelöscht wird über den Manifest-Digest; die Registry kennt keine
# Tag-Löschung.
#
# Zwei Fallstricke:
#   - ``latest`` zeigt auf denselben Digest wie der frisch gepushte Tag. Wer den
#     Digest löscht, nimmt ``latest`` mit — deshalb wird er ausgespart.
#   - Das Löschen gibt nur die Referenz frei, nicht den Plattenplatz. Der kommt
#     erst mit der Garbage Collection weiter unten.
#
# Vorgabe wie oben; REGISTRY_KEEP=0 schaltet das ab.
# ──────────────────────────────────────────────────────────────────────────
REGISTRY_KEEP="${REGISTRY_KEEP:-$KEEP_IMAGES}"

if [ "$REGISTRY_KEEP" -gt 0 ] 2>/dev/null; then
  echo ""
  echo "Alte Tags in der Registry aufräumen (die letzten $REGISTRY_KEEP bleiben)"

  REG_REPO="${APP_REPO#*/}"
  REG_BASE="http://$REGISTRY/v2/$REG_REPO"
  REG_ACCEPT="application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json"

  digest_von() {
    curl -sI -H "Accept: $REG_ACCEPT" "$REG_BASE/manifests/$1" \
      | grep -i '^docker-content-digest:' | tr -d '\r' | awk '{print $2}'
  }

  LATEST_DIGEST=$(digest_von latest)

  # Tags nach Erstellzeit sortieren. Die steht nur im Config-Blob, also je Tag
  # zwei Abfragen — bei einer Registry im LAN vertretbar.
  TAG_LISTE=""
  for tag in $(curl -s "$REG_BASE/tags/list" | jq -r '.tags[]? // empty'); do
    [ "$tag" = "latest" ] && continue
    manifest=$(curl -s -H "Accept: $REG_ACCEPT" "$REG_BASE/manifests/$tag")
    cfg=$(echo "$manifest" | jq -r '.config.digest // empty')
    [ -z "$cfg" ] && continue
    created=$(curl -s "$REG_BASE/blobs/$cfg" | jq -r '.created // empty')
    [ -z "$created" ] && continue
    TAG_LISTE="$TAG_LISTE$created\t$tag\n"
  done

  VERALTET=$(printf "%b" "$TAG_LISTE" | sort -r | tail -n "+$((REGISTRY_KEEP + 1))" | cut -f2)

  if [ -z "$VERALTET" ]; then
    echo "  → nichts zu entfernen"
  else
    ENTFERNT=0
    for tag in $VERALTET; do
      d=$(digest_von "$tag")
      if [ -z "$d" ]; then
        continue
      elif [ "$d" = "$LATEST_DIGEST" ]; then
        echo "  … $tag übersprungen (teilt den Digest mit latest)"
        continue
      fi
      CODE=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE "$REG_BASE/manifests/$d")
      if [ "$CODE" = "202" ]; then
        echo "  ✂ $tag"
        ENTFERNT=$((ENTFERNT + 1))
      else
        echo "  … $tag übersprungen (HTTP $CODE)"
      fi
    done
    echo "  → $ENTFERNT Tag(s) entfernt"

    # Erst die Garbage Collection gibt den Platz frei. Sie läuft im Registry-
    # Container auf dem Portainer-Host, deshalb über die Docker-API.
    #
    # Der Konfigurationspfad ist /etc/distribution/config.yml — nicht das früher
    # übliche /etc/docker/registry/config.yml. Mit dem falschen Pfad bricht der
    # Aufruf mit "configuration error" ab, ohne dass der Deploy davon Notiz nimmt;
    # gelöschte Tags geben dann nie Platz frei. Deshalb wird die Ausgabe unten auch
    # auf genau diesen Fall geprüft, statt sie nur abzuschneiden.
    # -m räumt zusätzlich Manifeste ohne Tag ab.
    if [ "$ENTFERNT" -gt 0 ] && [ "${REGISTRY_GC:-1}" = "1" ]; then
      echo "  → Garbage Collection anstoßen"
      GC_EXEC=$(curl -s -X POST \
        -H "X-API-Key: $PORTAINER_API_KEY" -H "Content-Type: application/json" \
        -d '{"AttachStdout":true,"AttachStderr":true,"Tty":true,
             "Cmd":["bin/registry","garbage-collect","/etc/distribution/config.yml","-m"]}' \
        "$PORTAINER_URL/api/endpoints/$PORTAINER_ENDPOINT_ID/docker/containers/docker-registry/exec" \
        | jq -r '.Id // empty')
      if [ -n "$GC_EXEC" ]; then
        GC_AUSGABE=$(curl -s -X POST -H "X-API-Key: $PORTAINER_API_KEY" \
          -H "Content-Type: application/json" -d '{"Detach":false,"Tty":true}' \
          "$PORTAINER_URL/api/endpoints/$PORTAINER_ENDPOINT_ID/docker/exec/$GC_EXEC/start")
        if printf '%s' "$GC_AUSGABE" | grep -qi 'configuration error\|^Usage:'; then
          echo "  ⚠ Garbage Collection fehlgeschlagen — Tags sind weg, der Platz bleibt belegt:"
          printf '%s\n' "$GC_AUSGABE" | head -3 | sed 's/^/     /'
        else
          printf '%s\n' "$GC_AUSGABE" | tail -2
        fi
      else
        echo "  … Garbage Collection nicht angestoßen (Registry-Container nicht erreichbar)"
      fi
    fi
  fi
fi

# ──────────────────────────────────────────────────────────────────────────
# 3) Portainer-Stack
# ──────────────────────────────────────────────────────────────────────────
echo ""
echo "Schritt 3/3: Portainer-Stack ($STACK_NAME)"

# Compose-Inhalt unverändert übermitteln; Portainer substituiert ${…}
# anhand des Env-Arrays beim Deploy.
[ "$RELEASE" = 1 ] || COMPOSE_BODY="$(cat deploy/docker-compose.prod.yml)"

# Whitelist der Env-Variablen, die an den Stack gehen. Verhindert, dass
# zufällige Variablen aus der Shell mitwandern.
STACK_ENV_KEYS=(
  REGISTRY VERSION
  POSTGRES_PASSWORD SECRET_KEY
  HOST_PORT
  ADMIN_USERNAME ADMIN_PASSWORD ADMIN_FORCE
  GUNICORN_WORKERS TZ
  SICHERUNG_NFS_SERVER SICHERUNG_NFS_PATH
  BETREIBER_NAME BETREIBER_STRASSE BETREIBER_ORT BETREIBER_EMAIL BETREIBER_TELEFON
)

ENV_JSON="[]"
for key in "${STACK_ENV_KEYS[@]}"; do
  val="${!key:-}"
  ENV_JSON=$(jq --arg n "$key" --arg v "$val" '. + [{name:$n, value:$v}]' <<<"$ENV_JSON")
done

# Stack-ID lookup (oder leer)
STACK_ID=$(
  curl -fsS -H "X-API-Key: $PORTAINER_API_KEY" \
    "$PORTAINER_URL/api/stacks?filters=%7B%22EndpointId%22%3A$PORTAINER_ENDPOINT_ID%7D" \
    2>/dev/null \
  | jq -r ".[] | select(.Name == \"$STACK_NAME\") | .Id" || true
)
# Fallback: ohne Filter abfragen, falls die Portainer-Version den Filter
# nicht so versteht.
if [ -z "$STACK_ID" ]; then
  STACK_ID=$(
    curl -fsS -H "X-API-Key: $PORTAINER_API_KEY" \
      "$PORTAINER_URL/api/stacks" \
    | jq -r ".[] | select(.Name == \"$STACK_NAME\") | .Id" || true
  )
fi

if [ -z "$STACK_ID" ] || [ "$STACK_ID" = "null" ]; then
  echo "  → Stack existiert noch nicht — wird neu angelegt."
  PAYLOAD=$(jq -n \
    --arg name "$STACK_NAME" \
    --arg compose "$COMPOSE_BODY" \
    --argjson env "$ENV_JSON" \
    '{Name:$name, StackFileContent:$compose, Env:$env, FromAppTemplate:false}')
  HTTP_CODE=$(
    curl -sS -o /tmp/portainer-resp.json -w "%{http_code}" \
      -X POST \
      -H "X-API-Key: $PORTAINER_API_KEY" \
      -H "Content-Type: application/json" \
      "$PORTAINER_URL/api/stacks/create/standalone/string?endpointId=$PORTAINER_ENDPOINT_ID" \
      -d "$PAYLOAD"
  )
else
  if [ "${SICHERUNG_UEBERSPRINGEN:-0}" = "1" ]; then
    echo "  ⚠ Ohne Sicherung vorab (SICHERUNG_UEBERSPRINGEN=1)."
  else
    echo "  → Datenbank sichern"
    SICHERUNG=$(container_von sicherung)
    if [ -z "$SICHERUNG" ] || ! fuehre_aus "$SICHERUNG" python -m tennis.sicherung jetzt; then
      echo "✗ Abbruch: Die Datenbank ließ sich nicht sichern, der Stack ist unverändert." >&2
      echo "  Läuft der Dienst 'sicherung' noch nicht (erster Deploy damit) oder eilt es:" >&2
      echo "  SICHERUNG_UEBERSPRINGEN=1 make deploy" >&2
      exit 1
    fi
  fi
  echo "  → Stack $STACK_ID gefunden — wird aktualisiert (PullImage=true)."
  PAYLOAD=$(jq -n \
    --arg compose "$COMPOSE_BODY" \
    --argjson env "$ENV_JSON" \
    '{StackFileContent:$compose, Env:$env, Prune:false, PullImage:true}')
  HTTP_CODE=$(
    curl -sS -o /tmp/portainer-resp.json -w "%{http_code}" \
      -X PUT \
      -H "X-API-Key: $PORTAINER_API_KEY" \
      -H "Content-Type: application/json" \
      "$PORTAINER_URL/api/stacks/$STACK_ID?endpointId=$PORTAINER_ENDPOINT_ID" \
      -d "$PAYLOAD"
  )
fi

if [ "$HTTP_CODE" -lt 200 ] || [ "$HTTP_CODE" -ge 300 ]; then
  echo ""
  echo "✗ Portainer-API antwortete mit HTTP $HTTP_CODE:" >&2
  cat /tmp/portainer-resp.json >&2
  echo "" >&2
  exit 1
fi

[ -n "$STACK_ID" ] && [ "$STACK_ID" != null ] || STACK_ID=$(jq -r .Id /tmp/portainer-resp.json)
echo "  → Warten, bis die App läuft"
warte_auf_stack "$STACK_ID" || exit 1

HOST_KEEP="${HOST_KEEP:-$KEEP_IMAGES}"
if [ "$HOST_KEEP" -gt 0 ] 2>/dev/null; then
  echo ""
  echo "Alte Images auf dem Portainer-Host aufräumen (die letzten $HOST_KEEP bleiben)"
  raeume_host_auf "$APP_REPO" "$HOST_KEEP"
fi

echo ""
echo "✓ Deploy fertig."
echo "  Image $VERSION ist in der Registry,"
echo "  Stack '$STACK_NAME' läuft mit dem neuen Image."
