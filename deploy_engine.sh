#!/bin/bash
# Push the latest engine code (app/, real pieces, sparrow binary, wrapper) to the DigitalOcean droplet and restart it.
# Usage: ./deploy_engine.sh            (code update + restart)
#        ./deploy_engine.sh --build-engine (also rebuild sparrow from engine-src/sparrow on the droplet)
#        ./deploy_engine.sh --bootstrap (first-time setup: packages, venv, systemd, Caddy HTTPS, ufw)
# The engine queue is in-memory: restarting cancels running jobs (finished jobs stay on disk).
set -euo pipefail
cd "$(dirname "$0")"
IP=134.209.38.221
HOST=134-209-38-221.sslip.io
KEY=secrets/do_engine_key
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=secrets/known_hosts root@$IP"
STAGE=$(mktemp -d)
mkdir -p $STAGE/marker-opt/tukamark
tar -C . --exclude=__pycache__ --exclude=app/data -cf - app | tar -C $STAGE/marker-opt -xf -
cp tukamark/real_pieces_72.json tukamark/real_pieces_70.json $STAGE/marker-opt/tukamark/
cp engine-host/engine_host.py engine-host/requirements.txt $STAGE/marker-opt/
cp engine-host/nest_platform.py engine-host/nest_naming.py $STAGE/marker-opt/ && cp -r engine-host/seed $STAGE/marker-opt/seed
$SSH "mkdir -p /opt/evermore/marker-opt && rm -rf /opt/evermore/marker-opt.new && mkdir /opt/evermore/marker-opt.new"
tar -C $STAGE/marker-opt -czf - . | $SSH "tar -C /opt/evermore/marker-opt.new -xzf - && rm -rf /opt/evermore/marker-opt.old && (mv /opt/evermore/marker-opt /opt/evermore/marker-opt.old || true) && mv /opt/evermore/marker-opt.new /opt/evermore/marker-opt && mkdir -p /etc/evermore"
rm -rf $STAGE
# API key: copied from secrets/ (never printed)
scp -q -i $KEY -o UserKnownHostsFile=secrets/known_hosts secrets/engine_api_key root@$IP:/etc/evermore/api_key
$SSH "(id evermore >/dev/null 2>&1 || useradd --system --home-dir /opt/evermore --shell /usr/sbin/nologin evermore) && chown root:evermore /etc/evermore/api_key && chmod 640 /etc/evermore/api_key && chown -R evermore:evermore /opt/evermore/marker-opt"
# root-only admin CLI for NEST users/passwords (password read from stdin/prompt, never argv)
$SSH "mkdir -p /opt/evermore/bin && cat > /opt/evermore/bin/nest-user <<'WRAP'
#!/bin/sh
[ \"\$(id -u)\" = 0 ] || { echo 'nest-user: ejecute como root' >&2; exit 1; }
export NEST_DATA=/opt/evermore/data PYTHONDONTWRITEBYTECODE=1
exec /opt/evermore/venv/bin/python /opt/evermore/marker-opt/nest_platform.py \"\$@\"
WRAP
chown root:root /opt/evermore/bin/nest-user && chmod 700 /opt/evermore/bin/nest-user && ln -sf /opt/evermore/bin/nest-user /usr/local/sbin/nest-user"
# NEST data (SQLite users/sessions/audit/approved library + approved files): outside the swapped code dir, never touched by deploys
$SSH "mkdir -p /opt/evermore/data/approved && chown evermore:evermore /opt/evermore/data /opt/evermore/data/approved && chmod 750 /opt/evermore/data && \
  (test -f /etc/evermore/nest.env || printf 'NEST_AUTH_REQUIRED=0\nNEST_DATA=/opt/evermore/data\n' > /etc/evermore/nest.env) && chown root:evermore /etc/evermore/nest.env && chmod 640 /etc/evermore/nest.env && \
  mkdir -p /etc/systemd/system/evermore-engine.service.d && printf '[Service]\nEnvironmentFile=-/etc/evermore/nest.env\n' > /etc/systemd/system/evermore-engine.service.d/nest.conf && systemctl daemon-reload"
if [ "${1:-}" = "--bootstrap" ] || [ "${1:-}" = "--build-engine" ] || ! $SSH test -x /opt/evermore/bin/sparrow; then
  # sparrow must be compiled on the droplet (box binary -> SIGILL there); lives in /opt/evermore/bin/sparrow
  NEED_BUILD=1
fi
if [ "${1:-}" = "--bootstrap" ]; then
  scp -q -i $KEY -o UserKnownHostsFile=secrets/known_hosts engine-host/bootstrap.sh root@$IP:/root/bootstrap.sh
  $SSH "bash /root/bootstrap.sh $HOST"
else
  $SSH "/opt/evermore/venv/bin/pip install -q -r /opt/evermore/marker-opt/requirements.txt && systemctl restart evermore-engine"
fi
if [ "${NEED_BUILD:-0}" = 1 ]; then engine-host/build_sparrow_remote.sh; $SSH systemctl restart evermore-engine; fi
sleep 3
curl -s -o /dev/null -w "healthz %{http_code}\n" https://$HOST/healthz || true
