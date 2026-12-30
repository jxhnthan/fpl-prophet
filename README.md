# fpl-prophet

Fantasy Premier League squad optimiser, prediction tracker, and web dashboard.

It projects player points from live FPL data, picks an optimal squad, and tracks how predictions compare with real gameweek results over time.

## Requirements

- Python 3.11+
- Node.js 18+ (only if rebuilding the frontend)

## Quick start

```bash
pip install -r requirements.txt
python -m fpl optimise
```

Start the dashboard:

```bash
python -m fpl ui
```

Open http://127.0.0.1:8000.

## CLI commands

| Command | What it does |
| --- | --- |
| `python -m fpl optimise` | Optimise a squad for the next gameweek (default command) |
| `python -m fpl players --top 20` | List top projected players |
| `python -m fpl snapshot` | Save the optimised squad before the deadline |
| `python -m fpl track` | Compare saved snapshots with actual FPL results |
| `python -m fpl ui` | Serve the web dashboard and JSON API |

Useful flags:

```bash
python -m fpl optimise --gw 20 --horizon 3 --budget 100 --risk 0.5
python -m fpl optimise --ban "Player Name" --lock "Player Name"
python -m fpl players --search "Salah" --refresh
```

- `--risk` (0–1): `0` = expected points, `1` = chase historical ceilings.
- `--refresh`: ignore cached FPL API responses.

## Dashboard

`python -m fpl ui` serves both the JSON API and the built React frontend from `fpl/web`.

- API routes: `/api/summary`, `/api/gameweek/<gw>`, `/api/players`, `/api/accuracy`, `/api/risk`, `/api/refresh`, `/api/health`
- The **Accuracy** tab shows model diagnostics for finished gameweeks from `/api/accuracy`: predicted-vs-actual scatter, calibration curve, per-gameweek MAE/RMSE/Spearman/top-20 trends, residuals by position and price band, and biggest misses.
- Snapshot lifecycle: one snapshot per gameweek is recorded before its deadline and kept in `data/fpl.sqlite` (`FPL_DATA_DIR`). The next gameweek's squad is only launched once the current gameweek has finished (`finished` in the FPL bootstrap), never while it is still being played and never after the target deadline. Existing pre-deadline snapshots are refreshed as projections change.

Frontend development:

```bash
cd frontend
npm install
npm run dev   # proxies /api to http://127.0.0.1:8000
```

Rebuild the frontend served by the Python server:

```bash
cd frontend
npm run build   # outputs to ../fpl/web
```

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `FPL_DATA_DIR` | `data` | Directory for the SQLite snapshot store (`fpl.sqlite`) |
| `FPL_CACHE_DIR` | `~/.cache/fpl` | Cache for FPL API responses |
| `FPL_HOST` | `127.0.0.1` | Dashboard bind address (`0.0.0.0` when `PORT` is set) |
| `PORT` | `8000` | Dashboard port |
| `FPL_REFRESH_INTERVAL` | `21600` | Idle seconds between automatic refresh checks |
| `FPL_RISK` | `0.5` | Default risk appetite for new snapshots |

## Deploying

- **Render**: deploys the Python web service (API + built frontend) using `render.yaml`.
  - Build: `pip install -r requirements.txt`
  - Start: `python -m fpl ui --host 0.0.0.0 --port $PORT`
  - Health check: `/api/health`
  - Background refresh: every 5 min while a gameweek is live, every 10 min while a finished gameweek awaits FPL data checks, otherwise every `FPL_REFRESH_INTERVAL` (default 6h). `FPL_CACHE_DIR` is set to `data/cache` so the FPL response cache persists alongside the database if a Render disk is mounted at `data`.
- **Vercel**: deploys the React frontend. `vercel.json` (repo root) and `frontend/vercel.json` (if Root Directory is `frontend`) build with Vite and proxy `/api/*` to the Render service via `rewrites`.

## Tests

```bash
python -m unittest discover -s tests
```