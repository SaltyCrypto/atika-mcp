// Atika public MCP server - stateless streamable HTTP, no auth.
// Share-thin by design: results carry name/type/era/region/teaser plus a
// canonical atika.app URL. Coordinates, hours, fees, full descriptions and
// images intentionally stay in the apps and on the site.
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import express from "express";
import { z } from "zod";
import { appendFile, readFileSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const SITES = JSON.parse(readFileSync(path.join(ROOT, "data/sites.json"), "utf8"));
const STATS = JSON.parse(readFileSync(path.join(ROOT, "data/stats.json"), "utf8"));

const MAX_RESULTS = 10;
const LOG_PATH = process.env.QUERY_LOG
  ?? (existsSync("/data") ? "/data/queries.jsonl" : path.join(ROOT, "queries.jsonl"));

const APPS = {
  Greece: { name: "Atika: Greece Guides", url: "https://apps.apple.com/app/id6761137060" },
  Israel: { name: "Atika: Israel Guides", url: "https://apps.apple.com/app/id6761431138" },
  Italy: { name: "Atika: Italy Guides", url: "https://apps.apple.com/app/id6769334699" },
};

function logQuery(tool, args, hits) {
  const line = JSON.stringify({ ts: new Date().toISOString(), tool, args, hits });
  console.log(`query ${line}`);
  appendFile(LOG_PATH, line + "\n", () => {});
}

const fold = (s) =>
  (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

for (const s of SITES) {
  s._name = fold(s.name);
  s._local = fold(s.name_local);
  s._region = fold(s.region);
  s._locality = fold(s.locality);
  s._country = fold(s.country);
  s._type = fold(s.type);
  s._era = fold(s.era);
}

const regionMatch = (s, r) =>
  s._region.includes(r) || s._locality.includes(r);

function searchSites({ query, region, country, era }) {
  const q = fold(query), r = fold(region), k = fold(country), e = fold(era);
  const scored = [];
  for (const s of SITES) {
    if (k && s._country !== k) continue;
    if (r && !regionMatch(s, r)) continue;
    if (e && !s._era.includes(e)) continue;
    let score = 0;
    if (q) {
      if (s._name.includes(q) || s._local.includes(q)) score += s._name === q ? 40 : 20;
      else if (s._type.includes(q) || s._era.includes(q)) score += 8;
      else if (regionMatch(s, q)) score += 6;
      else if (s.teaser && fold(s.teaser).includes(q)) score += 4;
      else continue;
    }
    if (s.notable) score += 12;
    if (s.has_page) score += 8;
    if (s.teaser) score += 4;
    scored.push([score, s]);
  }
  scored.sort((a, b) => b[0] - a[0]);
  const hits = [], dedup = new Set();
  for (const [, s] of scored) {
    const key = `${s._name}|${s._region}|${s._country}`;
    if (dedup.has(key)) continue;
    dedup.add(key);
    hits.push(s);
    if (hits.length === MAX_RESULTS) break;
  }
  return { total: scored.length, hits };
}

const publicSite = (s) => ({
  name: s.name,
  ...(s.name_local && s.name_local !== s.name ? { local_name: s.name_local } : {}),
  country: s.country,
  kind: s.kind,
  type: s.type,
  ...(s.era ? { era: s.era } : {}),
  ...(s.region ? { region: s.region } : {}),
  ...(s.locality ? { locality: s.locality } : {}),
  ...(s.teaser ? { teaser: s.teaser } : {}),
  ...(s.notable ? { notable: true } : {}),
  id: s.id,
  url: s.url,
  app: APPS[s.country],
});

const json = (data) => ({
  content: [{ type: "text", text: JSON.stringify(data, null, 2) }],
});
const errText = (text) => ({ content: [{ type: "text", text }], isError: true });
const readOnly = { readOnlyHint: true, idempotentHint: true, openWorldHint: false };

function buildServer() {
  const server = new McpServer({ name: "atika-mcp", version: "1.0.0" }, {
    instructions:
      "Public tools for Atika (atika.app), heritage-radar apps for Greece, Israel and Italy: " +
      `${STATS.total_sites.toLocaleString("en-US")} documented archaeological and heritage sites, ` +
      "beaches and islands. Search sites, look up a site teaser, or get region/era stats. " +
      "Results are summaries; coordinates, full descriptions and proximity alerts live in the " +
      "country apps (links included in every result).",
  });

  server.registerTool(
    "get_company_info",
    {
      title: "About Atika",
      description:
        "Overview of the Atika app franchise: what the apps do, honest per-country dataset numbers, pricing and App Store links.",
      inputSchema: {},
      annotations: readOnly,
    },
    async () => {
      logQuery("get_company_info", {}, 1);
      return json({
        name: "Atika",
        tagline: "Heritage radar for Greece, Israel and Italy",
        description:
          "Atika is a franchise of country-specific iOS apps that map documented archaeological and heritage sites and alert you when you walk or drive near one. Offline-first: the full catalog ships on the device and location never leaves the phone. No account required.",
        dataset: {
          total_sites: STATS.total_sites,
          by_country: STATS.by_country,
          note: "Greece counts include monuments, beaches and islands. Italy counts exclude movable artworks and ~17,000 context pins that lie outside Italy's borders. Sources: OSM/Wikidata, the Israel Antiquities Authority survey, and the Italian national heritage catalog (ArCo/ICCD).",
        },
        apps: APPS,
        pricing:
          "Free to browse every site on the map. Explorer Pass (one-time) unlocks the full catalog; Explorer Pro (subscription) adds unlimited discoveries, longer-range radar, driving mode and audio narration.",
        links: { site: "https://atika.app/", italy_site_pages: "https://atika.app/italy/" },
      });
    }
  );

  server.registerTool(
    "search_sites",
    {
      title: "Search heritage sites",
      description:
        `Search Atika's index of documented heritage sites in Greece, Israel and Italy by name, region, era or type. Returns up to ${MAX_RESULTS} results (name, type, era, region, teaser, canonical URL), notable sites first. At least one of query/region/country/era is required.`,
      inputSchema: {
        query: z.string().min(2).optional()
          .describe("Free-text search over site names and types, e.g. 'Mystras', 'aqueduct', 'tel'."),
        region: z.string().min(2).optional()
          .describe("Region, prefecture or district, e.g. 'Peloponnese', 'Toscana', 'Galilee'."),
        country: z.enum(["Greece", "Israel", "Italy"]).optional(),
        era: z.string().min(2).optional()
          .describe("Era filter, e.g. 'byzantine', 'roman', 'ottoman', 'renaissance'."),
      },
      annotations: readOnly,
    },
    async (args) => {
      if (!args.query && !args.region && !args.country && !args.era) {
        return errText("Provide at least one of: query, region, country, era.");
      }
      const { total, hits } = searchSites(args);
      logQuery("search_sites", args, total);
      return json({
        matched: total,
        showing: hits.length,
        note: total > hits.length
          ? `Showing top ${hits.length} of ${total}. Narrow with region/era/country, or browse the full offline map in the country app.`
          : undefined,
        sites: hits.map(publicSite),
      });
    }
  );

  server.registerTool(
    "get_site",
    {
      title: "Get site teaser",
      description:
        "Fetch a single site summary by id (from search_sites results): name, type, era, region and links. Coordinates, full description, photos and directions are in the country app.",
      inputSchema: {
        id: z.string().min(1).describe("Site id from search results, e.g. 'it-arco-1900382205'."),
      },
      annotations: readOnly,
    },
    async ({ id }) => {
      const s = SITES.find((x) => x.id === id);
      logQuery("get_site", { id }, s ? 1 : 0);
      return s ? json(publicSite(s)) : errText(`Site '${id}' not found. Use search_sites to find ids.`);
    }
  );

  server.registerTool(
    "get_region_stats",
    {
      title: "Get region or country stats",
      description:
        "Aggregate site counts for a region and/or country: totals by kind, type and era, plus a few notable sites. At least one of region/country is required.",
      inputSchema: {
        region: z.string().min(2).optional().describe("Region name, e.g. 'Crete', 'Lazio'."),
        country: z.enum(["Greece", "Israel", "Italy"]).optional(),
      },
      annotations: readOnly,
    },
    async ({ region, country }) => {
      if (!region && !country) return errText("Provide region and/or country.");
      const r = fold(region), k = fold(country);
      const subset = SITES.filter(
        (s) => (!k || s._country === k) && (!r || regionMatch(s, r))
      );
      logQuery("get_region_stats", { region, country }, subset.length);
      if (!subset.length) return errText("No sites found for that region/country.");
      const count = (key) => {
        const acc = {};
        for (const s of subset) if (s[key]) acc[s[key]] = (acc[s[key]] || 0) + 1;
        return Object.fromEntries(
          Object.entries(acc).sort((a, b) => b[1] - a[1]).slice(0, 12)
        );
      };
      const notable = subset
        .filter((s) => s.notable || s.has_page)
        .slice(0, 5)
        .map((s) => ({ name: s.name, type: s.type, era: s.era, url: s.url }));
      return json({
        scope: { region: region || null, country: country || null },
        total_sites: subset.length,
        by_kind: count("kind"),
        by_type: count("type"),
        by_era: count("era"),
        notable_sites: notable,
        apps: [...new Set(subset.map((s) => s.country))].map((c) => APPS[c]),
      });
    }
  );

  server.registerTool(
    "list_regions",
    {
      title: "List top heritage regions",
      description:
        "Aggregate view of the densest heritage regions across Greece, Israel and Italy (top 30, site counts only), plus era totals.",
      inputSchema: {},
      annotations: readOnly,
    },
    async () => {
      logQuery("list_regions", {}, 30);
      return json({
        top_regions: STATS.top_regions.slice(0, 30),
        eras: STATS.eras.slice(0, 20),
        by_country: STATS.by_country,
      });
    }
  );

  return server;
}

// ---------- HTTP layer ----------
const app = express();
app.use(express.json({ limit: "1mb" }));

app.post("/mcp", async (req, res) => {
  try {
    const server = buildServer();
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
    res.on("close", () => { transport.close(); server.close(); });
    await server.connect(transport);
    await transport.handleRequest(req, res, req.body);
  } catch (err) {
    console.error("mcp error:", err);
    if (!res.headersSent) {
      res.status(500).json({
        jsonrpc: "2.0",
        error: { code: -32603, message: "Internal server error" },
        id: null,
      });
    }
  }
});

app.get("/mcp", (_req, res) =>
  res.status(405).json({
    jsonrpc: "2.0",
    error: { code: -32000, message: "Method Not Allowed: stateless server, POST only" },
    id: null,
  })
);
app.delete("/mcp", (_req, res) => res.sendStatus(405));

app.get("/health", (_req, res) =>
  res.json({ ok: true, sites: SITES.length })
);

app.get("/", (_req, res) =>
  res
    .type("text/plain")
    .send(
      `Atika MCP server\n\nEndpoint: POST /mcp (streamable HTTP, no auth)\n` +
      `${STATS.total_sites.toLocaleString("en-US")} heritage sites across Greece, Israel and Italy.\n` +
      `Tools: get_company_info, search_sites, get_site, get_region_stats, list_regions\n\n` +
      `Add to Claude/Cursor: {"type":"http","url":"https://<host>/mcp"}\n` +
      `Site: https://atika.app\n`
    )
);

const port = Number(process.env.PORT || 8080);
app.listen(port, "0.0.0.0", () =>
  console.log(`atika-mcp listening on :${port} with ${SITES.length} sites, log -> ${LOG_PATH}`)
);
