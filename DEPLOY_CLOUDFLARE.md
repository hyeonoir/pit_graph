# Cloudflare Pages Static Demo Deployment

This deployment path publishes the React dashboard with a static public JSON dataset.

No `.env`, API keys, or `data/demo.duckdb` file should be committed or uploaded.

## What Gets Deployed

- `frontend/dist/`
- `frontend/public/data/dashboard.json`

The dashboard runs in `VITE_API_MODE=static` and reads:

```text
/data/dashboard.json
```

## Local Build Check

Run this before pushing:

```bash
make export-static
npm --prefix frontend run build
```

Preview locally:

```bash
npm --prefix frontend run preview -- --host 0.0.0.0 --port 4173
```

Open:

```text
http://localhost:4173
```

## GitHub Push

Initialize and push the repository:

```bash
git init
git add .
git status
git commit -m "Build PIT-aware semiconductor event graph demo"
git branch -M main
git remote add origin git@github.com:<YOUR_ORG_OR_USER>/<YOUR_REPO>.git
git push -u origin main
```

Before committing, verify secrets and large local DB files are excluded:

```bash
git status --short
```

Expected exclusions:

- `.env`
- `.venv/`
- `data/demo.duckdb`
- `data/*.duckdb.wal`
- `frontend/node_modules/`

## Cloudflare Pages Setup

In Cloudflare Dashboard:

1. Go to Workers & Pages.
2. Create Pages project.
3. Connect the GitHub repository.
4. Use these build settings:

```text
Framework preset: None
Build command: uv sync --python 3.12 --dev && npm --prefix frontend ci && uv run python scripts/seed_demo_data.py && uv run python scripts/export_public_dashboard_data.py && npm --prefix frontend run build
Build output directory: frontend/dist
Root directory: /
```

5. Add environment variable:

```text
VITE_API_MODE=static
```

For the pure seeded static demo, no EODHD or OpenAI keys are required in Cloudflare.

## Optional GitHub Actions Deployment

The workflow in `.github/workflows/cloudflare-pages.yml` can deploy through Wrangler.

Add these GitHub repository secrets:

```text
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
```

The workflow builds seeded public JSON during CI. If you want to publish your local live-enriched dataset instead, run `make export-static` locally and commit `frontend/public/data/dashboard.json`.

## Custom Domain

After the Pages project is deployed:

1. Open the Pages project in Cloudflare.
2. Go to Custom domains.
3. Add the domain or subdomain.
4. Cloudflare will create or validate the needed DNS record.

Recommended subdomain:

```text
grapher.<your-domain>
```

## Data Safety Notes

Everything in `frontend/public/data/dashboard.json` is public to browser users.

Do not export:

- API keys
- Raw vendor credentials
- Private research notes
- Non-public portfolio or trading data
- Any data you are not allowed to redistribute

The export script intentionally publishes curated dashboard fields only.
