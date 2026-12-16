#!/bin/bash
# Build the sparrow binary ON the droplet (the box-built binary uses CPU instructions the droplet lacks -> SIGILL).
set -euo pipefail
cd "$(dirname "$0")/.."
IP=134.209.38.221; KEY=secrets/do_engine_key
SSH="ssh -i $KEY -o UserKnownHostsFile=secrets/known_hosts root@$IP"
tar -C engine-src --exclude=sparrow/target --exclude=sparrow/.git -czf - sparrow | $SSH "mkdir -p /opt/evermore/build && rm -rf /opt/evermore/build/sparrow && tar -C /opt/evermore/build -xzf -"
$SSH 'set -e; apt-get install -y -q build-essential pkg-config >/dev/null; [ -x /root/.cargo/bin/cargo ] || curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal; . /root/.cargo/env; rustup update stable -q >/dev/null 2>&1 || true
cd /opt/evermore/build/sparrow && CARGO_TARGET_DIR=/opt/evermore/build/target cargo build --release --features=only_final_svg -q
mkdir -p /opt/evermore/bin && install -m 755 /opt/evermore/build/target/release/sparrow /opt/evermore/bin/sparrow
/opt/evermore/bin/sparrow --help | head -1'
