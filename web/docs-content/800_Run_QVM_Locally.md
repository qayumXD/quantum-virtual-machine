---
title: Run QVM on your computer
group: Reference
order: 10
summary: Start the API and the Workbench locally, and point the Workbench at another server.
---
# Run QVM on your computer

The hosted demo is shared and can be slow to wake up. Running QVM locally gives you the same Workbench with your own CPU, no queue, and no cold starts.

## What you need

- Python 3.10 or newer.
- The QVM repository, with its server extra installed in a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[server]"
```

## Start the server and the Workbench

One command starts the API and serves the Workbench next to it:

```bash
PYTHONPATH=src python3 -m uvicorn api.app:app --host 127.0.0.1 --port 8000 --reload
```

Then open **http://127.0.0.1:8000/web/** in your browser. There is nothing to build: the Workbench is plain HTML, CSS and JavaScript, and it works offline.

The footer of the Workbench shows which API it is talking to, for example `API: http://127.0.0.1:8000`.

To point a Workbench page at a different local server, add `?api=http://127.0.0.1:8001` to its address. For safety, only `localhost`, `127.0.0.1` or the page's own site are accepted. Any other address is ignored, so a link someone sends you cannot redirect your circuits to their server.

## Server settings

All settings are environment variables, so you never edit code to change them:

| Variable | Default | What it controls |
| --- | --- | --- |
| `ALLOWED_ORIGINS` | (none) | Comma-separated sites allowed to call the API from a browser (CORS). |
| `QVM_PREFLIGHT_MAX_CONCURRENT` | `1` | How many Pre-Flight checks may run at the same time. |
| `QVM_PREFLIGHT_BUDGET_S` | `180` | Seconds a single Pre-Flight check may run before it is stopped. |
| `QVM_ENABLE_REMOTE_PERSISTENCE` | off | Store runs in Supabase instead of only in the browser. Needs `SUPABASE_URL`, `SUPABASE_KEY` and `QVM_API_TOKEN`. |

## Building the documentation diagrams

The diagrams in these docs are drawn with [Graphviz](https://graphviz.org/) from the `.dot` files in `web/docs-content/diagrams/src/`. After editing one, rebuild the SVG files:

```bash
python3 scripts/build_doc_diagrams.py
```

The test suite fails if an SVG is older than its source.

## Using the API directly

Every action in the Workbench is an HTTP call you can make yourself. The **Export** window in Studio shows the exact `cURL` command for the current circuit, and [REST API](/docs/810_REST_API_Reference) lists every endpoint.
