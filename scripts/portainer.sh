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
