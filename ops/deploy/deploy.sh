#!/usr/bin/env bash
# Puts this working copy live:  ops/deploy/deploy.sh root@SERVER_IP   (or: make deploy SERVER=root@SERVER_IP)
#
# Needs an Ubuntu 22.04+ server with root SSH access; 2 CPUs and 4 GB of memory are enough.
# The first run installs Docker, adds swap, copies the API keys from apps/server/.env, turns YouTube
# links off (YouTube refuses data-centre servers) and creates the site's login. Every run ships the
# files git tracks (never .env), rebuilds and restarts.
# The site gets HTTPS at https://vantage.<ip-with-dashes>.sslip.io, a free name for the server's IP.
# For your own name, point its DNS A record at the server and run with SITE=vantage.example.com.
# The login is saved on this Mac in ops/deploy/secrets/<server>.txt, which git ignores.
# Server-only settings live in /opt/vantage/keys.env (keys, and e.g. LOCATOR_TILESET__KIND=ion) and
# /opt/vantage/site.env (address, login); edit them there and run this again.
set -euo pipefail
TARGET=${1:?usage: ops/deploy/deploy.sh root@SERVER_IP}
HOST=${TARGET#*@}
NEW_SITE=${SITE:-}
SITE=${SITE:-vantage.${HOST//./-}.sslip.io}
cd "$(dirname "$0")/../.."
LOGIN_FILE="ops/deploy/secrets/$HOST.txt"
remote() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$TARGET" "$@"; }
# The first git on PATH that runs: an old Intel-only git cannot start on Apple silicon without Rosetta.
GIT=$(type -ap git | while read -r g; do "$g" --version >/dev/null 2>&1 && echo "$g" && break; done)
: "${GIT:?no working git found}"

echo "== preparing the server (Docker and swap, only the first time)"
remote 'bash -s' <<'SH'
set -euo pipefail
if ! command -v docker >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq docker.io docker-compose-v2 docker-buildx >/dev/null
  systemctl enable --now docker >/dev/null
fi
if [ -z "$(swapon --show --noheadings)" ]; then # building the client and matching can pass 4 GB
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi
mkdir -p /opt/vantage
SH

if ! remote test -s /opt/vantage/keys.env; then
  echo "== copying the API keys from apps/server/.env (only the first time)"
  {
    grep -E '^LOCATOR_(GOOGLE_MAPS_API_KEY|PUBLIC_MAPS_API_KEY|CESIUM_ION_TOKEN|ANTHROPIC_API_KEY|TILESET__KIND)=' apps/server/.env
    echo "# YouTube refuses downloads from data-centre servers, so the site offers uploads only."
    echo "LOCATOR_YOUTUBE_ENABLED=false"
  } | remote 'umask 077; cat >/opt/vantage/keys.env'
fi

if ! remote test -s /opt/vantage/site.env; then
  echo "== creating the site's login (only the first time)"
  password=$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')
  hash=$(printf '%s\n' "$password" | remote 'docker run --rm -i caddy:2 caddy hash-password')
  printf "SITE_ADDRESS=%s\nLOGIN_USER=vantage\nLOGIN_HASH='%s'\n" "$SITE" "$hash" |
    remote 'umask 077; cat >/opt/vantage/site.env'
  mkdir -p "$(dirname "$LOGIN_FILE")"
  (umask 077 && printf 'Username: vantage\nPassword: %s\n' "$password" >"$LOGIN_FILE")
elif [ -n "$NEW_SITE" ]; then
  remote "sed -i 's/^SITE_ADDRESS=.*/SITE_ADDRESS=$NEW_SITE/' /opt/vantage/site.env"
fi

echo "== shipping the code"
tar_opts=()
tar --version | grep -q bsdtar && tar_opts=(--no-xattrs --no-mac-metadata)
"$GIT" ls-files -z --cached --others --exclude-standard |
  COPYFILE_DISABLE=1 tar --null -T - ${tar_opts[@]+"${tar_opts[@]}"} -czf - |
  remote 'set -e; rm -rf /opt/vantage/src.new; mkdir /opt/vantage/src.new
    tar --warning=no-unknown-keyword -xzf - -C /opt/vantage/src.new
    rm -rf /opt/vantage/src; mv /opt/vantage/src.new /opt/vantage/src'

echo "== building and starting (the first build takes about 10 minutes)"
remote 'set -e; cd /opt/vantage/src
  docker compose -f ops/deploy/compose.yml --env-file /opt/vantage/site.env up -d --build --remove-orphans
  docker image prune -f >/dev/null'

echo "== waiting for the app"
if ! remote 'for _ in $(seq 60); do
    [ "$(docker inspect -f "{{.State.Health.Status}}" vantage-app-1 2>/dev/null)" = healthy ] && exit 0; sleep 5
  done; exit 1'; then
  echo "!! the app did not become healthy; its last log lines:"
  remote 'docker logs --tail 40 vantage-app-1'
  exit 1
fi
echo
echo "Live at https://$(remote "sed -n 's/^SITE_ADDRESS=//p' /opt/vantage/site.env")"
if [ -f "$LOGIN_FILE" ]; then echo "Login: $LOGIN_FILE"; fi
