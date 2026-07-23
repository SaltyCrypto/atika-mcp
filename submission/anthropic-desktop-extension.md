# Atika: Claude desktop extension (MCPB) submission pack

Same free path as Saunasto's: desktop extensions submit via
https://clau.de/desktop-extention-submission (Google Form, requires your
Google sign-in), no Team/Enterprise org needed.

## The bundle (BUILT and TESTED)

**File: `submission/atika.mcpb`** (119 KB)

- Node-type MCPB, manifest_version 0.3, `mcpb validate` passes.
- Single-file stdio bridge (esbuild-bundled MCP SDK) forwarding to the
  public endpoint https://atika-mcp.fly.dev/mcp; override with env
  `ATIKA_MCP_URL`. No credentials, nothing stored locally.
- Tested end to end over stdio 2026-07-23: Peloponnese+byzantine search
  (946 matched), Toscana region stats (2,348 sites).
- `privacy_policies: ["https://atika.app/privacy/"]`; the policy's new
  section 1.3 discloses the MCP query logging.
- Manual install test: drag `atika.mcpb` into Claude Desktop → Settings →
  Extensions, then ask "Byzantine monasteries in the Peloponnese".

## Form answers

- **Extension name**: Atika
- **Developer / company**: Commodified Media Ltd
- **Contact email**: daniel.m@atika.app
- **Website**: https://atika.app
- **Documentation**: https://atika.app/connect/
- **Privacy policy**: https://atika.app/privacy/
- **Description** (short):
> Search 97,000+ documented heritage sites across Greece, Israel and Italy from Claude: monuments, tels, Roman villas, Byzantine churches, plus Greek beaches and islands, each linking to atika.app. Read-only public data, no account or key.
- **Tools**: get_company_info, search_sites (capped at 10 results),
  get_site, get_region_stats, list_regions; all read-only and annotated.
- **Authentication**: none.
- **Data handling**: first-party dataset (app seed DBs); server logs tool
  name + arguments + result count only, disclosed in the privacy policy.
- **File**: attach `atika.mcpb`.

## Dataset notes a reviewer might probe

- Israel honeytoken records are excluded at export; a honeytoken id can
  never resolve (asserted in scripts/verify.sh).
- Italy counts exclude movable artworks AND ~17k pin-layer points that
  lie outside Italy's borders (Tunisia/Slovenia/Austria context pins);
  get_company_info discloses this.
- Regions are derived from coordinates at export time (point-in-polygon
  against geoBoundaries/openpolis polygons); coordinates never ship.

## Rebuild steps (after dataset or server changes)

```bash
cd ~/Projects/atika-mcp
npx esbuild mcpb/server/index.js --bundle --platform=node --format=cjs \
  --outfile=mcpb/server/bundle.cjs "--external:node:*"
cd mcpb && npx @anthropic-ai/mcpb validate manifest.json \
  && npx @anthropic-ai/mcpb pack . ../submission/atika.mcpb
```
Bump `version` in mcpb/manifest.json when resubmitting.
