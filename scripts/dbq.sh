#!/usr/bin/env bash
# dbq <project> <env> <name> [client args]
# dbq --test <project> <env> <name>
# Reads the URI at <project>/<env>/db/<name> in `pass` and opens the right client by scheme
# (mongosh, mysql, redis-cli). The URI and password are never printed.
# --test only checks the connection: one line, "OK" (exit 0) or "FAILED: <reason>" (exit 1).
# The client's own output is never shown there, because it can echo the URI, the user or the host.
set -euo pipefail
usage() { echo "usage: dbq <project> <env> <name> [client args] | dbq --test <project> <env> <name>" >&2; exit 2; }
testing=
if [[ ${1:-} == --test ]]; then testing=1; shift; [[ $# -eq 3 ]] || usage; fi
[[ $# -ge 3 ]] || usage
entry="$1/$2/db/$3"; shift 3

fail() {
  if [[ $testing ]]; then echo "FAILED: $1"; else echo "dbq: $1" >&2; fi
  exit 1
}

need() { command -v "$1" >/dev/null || fail "$1 is not installed"; }

# Runs a command for at most DBQ_TEST_TIMEOUT seconds (10); 124 when it passes that. macOS has no `timeout`.
# `set -m` gives the command its own process group, so its children are stopped with it.
limited() {
  local pid end=$((SECONDS + ${DBQ_TEST_TIMEOUT:-10}))
  set -m
  "$@" </dev/null & pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if ((SECONDS >= end)); then
      kill -- "-$pid" 2>/dev/null || true
      return 124
    fi
    sleep 0.1
  done
  wait "$pid"
}

# Runs the client in test mode and turns its error into plain words.
check() {
  local rc=0 said code=
  said=$(LC_ALL=C limited "$@" 2>&1) || rc=$?
  seen() { [[ $said =~ $1 ]]; }
  if [[ $rc -eq 124 ]] || seen 'ETIMEDOUT|[Tt]imed out|ERROR 2003 .*\((110|60)\)'; then
    fail "no answer from the server (timeout): check the network or the VPN"
  elif seen 'ERROR (1044|1045|1698) |[Aa]uthentication failed|WRONGPASS|NOAUTH|invalid password|invalid username-password'; then
    fail "user or password refused"
  elif seen 'ERROR 1049 '; then
    fail "the server answered, but the database in the URI does not exist"
  elif seen 'ENOTFOUND|EAI_AGAIN|ENODATA|ERROR 2005 |Name or service not known|name resolution|No address associated|nodename nor servname'; then
    fail "host name not found (DNS): check the host in the URI, or the VPN"
  elif seen 'ECONNREFUSED|Connection refused|ERROR 2003 .*\((111|61)\)'; then
    fail "connection refused: nothing answers on that host and port"
  elif seen 'ENETUNREACH|EHOSTUNREACH|Network is unreachable|No route to host|ERROR 2003 .*\((101|113|51|65)\)'; then
    fail "no route to the server: check the network or the VPN"
  elif seen 'MongoParseError|MongoInvalidArgumentError|URI malformed|Invalid URI'; then
    fail "invalid URI (is a special character in the password not percent-encoded?)"
  elif [[ $rc -ne 0 ]] || { [[ $1 == redis-cli ]] && ! seen 'PONG'; }; then
    if seen '(^|[[:space:]])(ERROR [0-9]+|Mongo[A-Za-z]*Error)'; then code=${BASH_REMATCH[2]}; fi
    fail "the client gave an error this test does not know (${code:-$1, exit $rc})"
  fi
  echo "OK"
  exit 0
}

err=$(mktemp); trap 'rm -f "$err"' EXIT
rc=0
if [[ $testing ]]; then uri=$(limited pass show "$entry" 2>"$err") || rc=$?; else uri=$(pass show "$entry" 2>"$err") || rc=$?; fi
if [[ $rc -ne 0 ]]; then
  if grep -q "is not in the password store" "$err"; then
    fail "'$entry' is not in the pass store (list the entries with: pass ls)"
  elif [[ $testing ]]; then
    fail "pass could not read '$entry' (is the GPG agent locked? unlock it in your terminal)"
  fi
  echo "dbq: pass could not read '$entry' (is the GPG agent locked? unlock it in your terminal):" >&2
  head -n3 "$err" >&2
  exit 1
fi
uri=${uri%%$'\n'*}
rm -f "$err"; trap - EXIT

case "$uri" in
  mongodb://*|mongodb+srv://*)
    need mongosh
    [[ -z $testing ]] || check mongosh "$uri" --quiet --eval 'db.hello().ok'
    exec mongosh "$uri" --quiet "$@" ;;
  mysql://*)
    re='^mysql://([^:@/]+)(:([^@]*))?@([^:/?]+)(:([0-9]+))?(/([^?]*))?'
    [[ $uri =~ $re ]] || fail "invalid mysql URI in '$entry'"
    user=${BASH_REMATCH[1]} pass=${BASH_REMATCH[3]} host=${BASH_REMATCH[4]} port=${BASH_REMATCH[6]:-3306} db=${BASH_REMATCH[8]}
    pass=$(printf '%b' "${pass//%/\\x}")
    need mysql
    export MYSQL_PWD=$pass
    [[ -z $testing ]] || check mysql -h "$host" -P "$port" -u "$user" ${db:+"$db"} -e 'SELECT 1'
    exec mysql -h "$host" -P "$port" -u "$user" ${db:+"$db"} "$@" ;;
  redis://*|rediss://*)
    need redis-cli
    [[ -z $testing ]] || check redis-cli -u "$uri" PING
    exec redis-cli -u "$uri" "$@" ;;
  *)
    fail "unsupported scheme in '$entry' (mongodb, mysql, redis)" ;;
esac
