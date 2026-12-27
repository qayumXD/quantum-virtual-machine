"""One-shot helper to register the QVM API service on Render.

Credentials are read from the environment - never hardcode them:

    export RENDER_API_KEY=rnd_...
    export RENDER_OWNER_ID=tea_...
    # Optional:
    export SUPABASE_URL=https://<ref>.supabase.co
    export SUPABASE_KEY=<anon-or-service-key>
    export ALLOWED_ORIGINS=https://your-workbench.vercel.app
    python deploy_render.py
"""
import json
import os
import sys
import urllib.error
import urllib.request

RENDER_API_KEY = os.environ.get("RENDER_API_KEY")
RENDER_OWNER_ID = os.environ.get("RENDER_OWNER_ID")
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS")

missing = [name for name, val in [
    ("RENDER_API_KEY", RENDER_API_KEY),
    ("RENDER_OWNER_ID", RENDER_OWNER_ID),
] if not val]
if missing:
    sys.exit(f"Missing required environment variables: {', '.join(missing)}")

env_vars = [{"key": "QVM_ENABLE_REMOTE_PERSISTENCE", "value": "false"}]
if SUPABASE_URL and SUPABASE_KEY:
    env_vars.append({"key": "SUPABASE_URL", "value": SUPABASE_URL})
    env_vars.append({"key": "SUPABASE_KEY", "value": SUPABASE_KEY})
if ALLOWED_ORIGINS:
    env_vars.append({"key": "ALLOWED_ORIGINS", "value": ALLOWED_ORIGINS})

payload = {
    "type": "web_service",
    "name": "qvm-api",
    "ownerId": RENDER_OWNER_ID,
    "repo": "https://github.com/qayumXD/quantum-virtual-machine",
    "autoDeploy": "yes",
    "branch": "main",
    "envVars": env_vars,
    "serviceDetails": {
        "plan": "free",
        "env": "docker",
        "region": "singapore",
        "healthCheckPath": "/health",
        "envSpecificDetails": {
            "dockerCommand": "",
            "dockerContext": ".",
        },
    },
}

req = urllib.request.Request(
    "https://api.render.com/v1/services",
    data=json.dumps(payload).encode("utf-8"),
    method="POST",
    headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {RENDER_API_KEY}",
        "Content-Type": "application/json",
    },
)

try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        status = resp.status
        body = json.loads(resp.read().decode("utf-8"))
except urllib.error.HTTPError as exc:
    sys.exit(f"Render API request failed with HTTP {exc.code}: {exc.reason}")
except urllib.error.URLError as exc:
    sys.exit(f"Render API network error: {exc.reason}")

if not (200 <= status < 300):
    sys.exit(f"Render API returned unexpected status HTTP {status}")

service = body.get("service", body)
print(f"Created Render service id={service.get('id')} url={service.get('serviceDetails', {}).get('url')}")
