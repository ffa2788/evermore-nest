# NEST · Evermore — web front end (Vite + React, base path /nest/)
Live: https://evermore-marcadores.vercel.app/nest/  (Vercel project evermore-marcadores, team_A5Mh9fFuQC6Bqeowf3fws05w)
- Build: `npm run build` -> dist/ (rebuildable). Deployed files: dist/* under nest/, api/engine.mjs, vercel.json.
- Demo data (real measured results only): `../.venv/bin/python scripts/build_demo.py && ../.venv/bin/python scripts/build_demo_files.py` -> public/demo/.
- Engine wiring: the browser calls same-origin /nest/api/engine/* -> Vercel function api/engine.mjs -> ENGINE_URL (Vercel env) with header x-api-key = ENGINE_API_KEY (Vercel sensitive env; copy in ../secrets/engine_api_key). The key never reaches the browser.
  Override without rebuild: nest/config.json {"apiBase": "..."}; or VITE_API_BASE at build. If the health check (GET .../api/jobs) fails -> DEMO banner.
- Engine host: DigitalOcean droplet evermore-marcadores-engine (134.209.38.221), https://134-209-38-221.sslip.io (Caddy -> uvicorn engine_host:app on 127.0.0.1:8765, systemd evermore-engine, ufw 22/80/443). Push code: ../deploy_engine.sh [--build-engine].
