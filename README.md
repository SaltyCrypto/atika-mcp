# atika-mcp

Public, read-only MCP server for Atika, the heritage-site guide apps for
Greece, Israel and Italy (atika.app). It lets AI assistants search the
combined site index and get per-region stats over stateless streamable HTTP,
with no authentication.

The server is "share-thin" by design: results carry name, local name,
country, kind, type, era, coarse region and locality, a short teaser and a
canonical atika.app URL. Coordinates, opening hours, entry fees, full
descriptions and images are never exported into this repo's dataset; they
stay in the apps and on the site.

Status: deployed to Fly as `atika-mcp` (see `fly.toml`). A desktop extension
bundle (MCPB) that bridges stdio to the public endpoint is in `mcpb/` and
`submission/`.

## Tools

`get_company_info`, `search_sites`, `get_site`, `get_region_stats`,
`list_regions`. Search returns at most 10 results.

## Layout

| Path | What it is |
|---|---|
| `server.js` | The MCP server (Express, `POST /mcp`, `GET /health`, `GET /`) |
| `data/sites.json`, `data/stats.json` | The thin dataset the server loads at startup (generated, committed) |
| `scripts/export_thin.py` | Regenerates `data/` from the three apps' seed databases |
| `scripts/boundaries/*.geojson` | Country and region boundaries used to derive a region from coordinates at export time |
| `scripts/verify.sh` | End-to-end check of the tool surface and the share-thin policy |
| `Dockerfile`, `fly.toml` | Container and Fly app config |
| `mcpb/` | Desktop extension: manifest, stdio bridge source (`server/index.js`) and its bundle |
| `submission/` | Desktop extension submission notes, icon and the packed `atika.mcpb` |

## Run locally

```sh
npm install
npm run dev        # serves on port 3459
npm run verify     # runs scripts/verify.sh against http://localhost:3459
```

`scripts/verify.sh <base-url>` runs the same checks against any deployment.
`npm start` runs on `PORT` (default 8080), as the container does.

## Regenerating the data

```sh
npm run export
```

`scripts/export_thin.py` reads the SQLite seed databases shipped in the
Greece, Israel and Italy app projects from fixed local paths outside this
repo (see the constants at the top of the script). Coordinates are used only
to assign a region and are not written out. Honeytoken (canary) rows, ids
starting `ht-`, are excluded from every seed. It rewrites `data/sites.json`
and `data/stats.json`; commit them and redeploy to publish.

## Configuration

| Variable | Used by | Purpose |
|---|---|---|
| `PORT` | `server.js` | Listen port (default 8080) |
| `QUERY_LOG` | `server.js` | Path of the query log; defaults to `/data/queries.jsonl` when `/data` exists, else `queries.jsonl` in the repo |
| `ATIKA_MCP_URL` | `mcpb/server/index.js` | Overrides the endpoint the desktop bridge forwards to |

No secrets are required.

## Deploy and operate

- `fly deploy` builds the Dockerfile. The Fly volume `atika_mcp_data` is
  mounted at `/data` and holds the query log. Machines stop when idle and
  start on request; the health check is `GET /health`.
- Every tool call is logged (timestamp, tool, arguments, hit count) to
  stdout and to the query log as demand telemetry.

## Not in git

Per `.gitignore`: `node_modules/` and `queries.jsonl`. The app seed
databases are not part of this repo; only the thin export is.
