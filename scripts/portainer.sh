# Gemeinsames für deploy.sh und sicherung.sh, wird per `source` eingebunden.
# Werte aus deploy/.env.deploy laden, falls vorhanden.
# Bewusst kein ``source`` — sonst würden Shell-Sonderzeichen in Werten
# (z. B. Passwörter mit ``&`` oder ``#``) interpretiert. Eigener Parser:
#   - Zeilen ohne ``=`` oder mit ``#`` am Anfang werden übersprungen
#   - Anführungszeichen drumherum werden entfernt
#   - Alles nach dem ersten ``=`` ist der Wert (egal welche Sonderzeichen)
if [ -f deploy/.env.deploy ]; then
  while IFS= read -r raw || [ -n "$raw" ]; do
    line="${raw#"${raw%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [ -z "$line" ] && continue
    case "$line" in '#'*) continue ;; esac
    [ "${line#*=}" = "$line" ] && continue
    key="${line%%=*}"
    value="${line#*=}"
    case "$value" in
      \"*\") value="${value#\"}"; value="${value%\"}" ;;
      \'*\') value="${value#\'}"; value="${value%\'}" ;;
    esac
    export "$key=$value"
  done < deploy/.env.deploy
fi

require_var() {
  local var_name="$1"
  if [ -z "${!var_name:-}" ]; then
    echo "✗ Fehlende Variable: $var_name" >&2
    echo "  Trage sie in deploy/.env.deploy ein oder exportiere sie." >&2
    exit 1
  fi
}

ermittle_endpoint() {
  ENDPOINTS_JSON=$(
    curl -fsS -H "X-API-Key: $PORTAINER_API_KEY" \
      "$PORTAINER_URL/api/endpoints" 2>/dev/null
  ) || {
    echo "✗ Portainer-API nicht erreichbar unter $PORTAINER_URL" >&2
    echo "  Prüfe PORTAINER_URL und PORTAINER_API_KEY." >&2
    exit 1
  }

  ENDPOINT_LIST=$(echo "$ENDPOINTS_JSON" | jq -r '.[] | "  ID=\(.Id)  Name=\(.Name)"')

  if [ -z "${PORTAINER_ENDPOINT_ID:-}" ]; then
    COUNT=$(echo "$ENDPOINTS_JSON" | jq 'length')
    if [ "$COUNT" = "1" ]; then
      PORTAINER_ENDPOINT_ID=$(echo "$ENDPOINTS_JSON" | jq -r '.[0].Id')
      echo "→ PORTAINER_ENDPOINT_ID nicht gesetzt — nutze ID $PORTAINER_ENDPOINT_ID (einziger Endpoint)."
    else
      echo "✗ Mehrere Portainer-Endpoints — setze PORTAINER_ENDPOINT_ID in .env.deploy:" >&2
      echo "$ENDPOINT_LIST" >&2
      exit 1
    fi
  elif ! echo "$ENDPOINTS_JSON" | jq -e --arg id "$PORTAINER_ENDPOINT_ID" \
          '.[] | select(.Id == ($id | tonumber))' >/dev/null; then
    echo "✗ PORTAINER_ENDPOINT_ID=$PORTAINER_ENDPOINT_ID existiert nicht. Verfügbar:" >&2
    echo "$ENDPOINT_LIST" >&2
    exit 1
  fi
}

docker_api() {
  curl -fsS -X "$1" -H "X-API-Key: $PORTAINER_API_KEY" -H "Content-Type: application/json" \
    "${@:3}" "$PORTAINER_URL/api/endpoints/$PORTAINER_ENDPOINT_ID/docker$2"
}

# ID des laufenden Containers zu einem Dienst des Stacks, sonst leer.
container_von() {
  docker_api GET /containers/json -G --data-urlencode \
    "filters={\"label\":[\"com.docker.compose.project=$STACK_NAME\",\"com.docker.compose.service=$1\"]}" \
    | jq -r '.[0].Id // empty'
}

# Befehl im Container ausführen, Ausgabe zeigen, dessen Exitcode zurückgeben.
fuehre_aus() {
  local container="$1" exec_id code; shift
  exec_id=$(docker_api POST "/containers/$container/exec" \
    -d "$(jq -n '{AttachStdout:true,AttachStderr:true,Tty:true,Cmd:$ARGS.positional}' --args -- "$@")" | jq -r .Id) || return 1
  docker_api POST "/exec/$exec_id/start" -d '{"Detach":false,"Tty":true}' || return 1
  code=$(docker_api GET "/exec/$exec_id/json" | jq -r 'if .Running then 1 else .ExitCode end') || return 1
  return "$code"
}

# Portainer nimmt ein Update nur an und stellt danach um. Wartet, bis der Stack aktiv und die App gesund ist.
warte_auf_stack() {
  local stack_id="$1" ende stack status app zustand
  ende=$((SECONDS + ${DEPLOY_WARTEN:-300}))
  while :; do
    stack=$(curl -fsS -m 15 -H "X-API-Key: $PORTAINER_API_KEY" "$PORTAINER_URL/api/stacks/$stack_id") || stack='{}'
    status=$(jq -r '.Status // 0' <<<"$stack")
    # 1 aktiv, 2 gestoppt, 3 wird umgestellt, 4 Fehler
    case "$status" in
      1) break ;;
      2|4)
        echo "✗ Portainer konnte den Stack nicht umstellen (Status $status):" >&2
        jq -r '.DeploymentStatus[-1]?.Message // empty' <<<"$stack" >&2
        return 1 ;;
    esac
    [ "$SECONDS" -lt "$ende" ] || { echo "✗ Portainer stellt den Stack nach ${DEPLOY_WARTEN:-300} s noch um." >&2; return 1; }
    sleep "${DEPLOY_TAKT:-3}"
  done

  while :; do
    app=$(container_von app) || app=""
    zustand=""
    [ -z "$app" ] || zustand=$(docker_api GET "/containers/$app/json" -m 15 \
      | jq -r 'if .RestartCount >= 3 then "neustart" else .State.Health.Status // .State.Status end') || zustand=""
    [ "$zustand" != healthy ] || return 0
    if [ "$zustand" = neustart ] || [ "$zustand" = unhealthy ] || [ "$SECONDS" -ge "$ende" ]; then
      echo "✗ Die App ist nicht gesund (${zustand:-kein laufender Container}). Letzte Meldungen:" >&2
      [ -z "$app" ] || docker_api GET "/containers/$app/logs?stdout=1&stderr=1&tail=20" -m 15 \
        | LC_ALL=C tr -d '\000-\010\016-\037' >&2 || true
      return 1
    fi
    sleep "${DEPLOY_TAKT:-3}"
  done
}

# Löscht auf dem Host alle Tags von $1 bis auf die $2 neuesten. Benutzte Images lehnt Docker ab.
raeume_host_auf() {
  local repo="$1" behalten="$2" tag anzahl=0 veraltet
  veraltet=$(docker_api GET /images/json -m 30 | jq -r --arg repo "$repo:" --argjson n "$behalten" '
    [.[] | .Created as $c | (.RepoTags // [])[] | select(startswith($repo) and . != $repo + "latest") | {c: $c, t: .}]
    | sort_by(.c) | reverse | .[$n:][].t') || { echo "  … Images nicht abrufbar, nichts entfernt"; return 0; }
  for tag in $veraltet; do
    if docker_api DELETE "/images/$tag" -m 60 >/dev/null 2>&1; then
      echo "  ✂ ${tag##*:}"
      anzahl=$((anzahl + 1))
    else
      echo "  … ${tag##*:} übersprungen (noch in Benutzung?)"
    fi
  done
  echo "  → $anzahl Image(s) entfernt"
}
