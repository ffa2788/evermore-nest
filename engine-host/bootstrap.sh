#!/bin/bash
# One-time droplet setup (run as root on the droplet). Idempotent.
set -euo pipefail
HOST="$1"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3-venv python3-pip rsync ufw debian-keyring debian-archive-keyring apt-transport-https curl gnupg
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q && apt-get install -y -q caddy
fi
id evermore >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/evermore --shell /usr/sbin/nologin evermore
mkdir -p /opt/evermore/marker-opt /var/lib/evermore/data /etc/evermore
chown -R evermore:evermore /opt/evermore /var/lib/evermore
[ -d /opt/evermore/venv ] || python3 -m venv /opt/evermore/venv
/opt/evermore/venv/bin/pip install -q --upgrade pip
/opt/evermore/venv/bin/pip install -q -r /opt/evermore/marker-opt/requirements.txt
cat > /etc/systemd/system/evermore-engine.service <<UNIT
[Unit]
Description=Evermore marker optimizer engine
After=network.target
[Service]
User=evermore
WorkingDirectory=/opt/evermore/marker-opt/app
Environment=MARKEROPT_DATA=/var/lib/evermore/data
Environment=SPARROW_BIN=/opt/evermore/bin/sparrow
Environment=ENGINE_API_KEY_FILE=/etc/evermore/api_key
Environment=ALLOWED_ORIGINS=https://evermore.hn,https://www.evermore.hn,https://evermore-marcadores.vercel.app,https://evermore-marcadores-ffa2788-5166s-projects.vercel.app
Environment=MPLBACKEND=Agg
ExecStart=/opt/evermore/venv/bin/uvicorn engine_host:app --app-dir /opt/evermore/marker-opt --host 127.0.0.1 --port 8765
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/caddy/Caddyfile <<CADDY
$HOST {
  request_body {
    max_size 50MB
  }
  reverse_proxy 127.0.0.1:8765
}
CADDY
ufw default deny incoming; ufw default allow outgoing
ufw allow 22/tcp; ufw allow 80/tcp; ufw allow 443/tcp
ufw --force enable
systemctl daemon-reload
systemctl enable --now evermore-engine
systemctl restart evermore-engine
systemctl enable caddy; systemctl restart caddy
