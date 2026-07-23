// Atika desktop extension: a thin stdio bridge to the public Atika MCP
// endpoint. No credentials, no local state; tool calls are forwarded
// verbatim and results returned unchanged.
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";

const ENDPOINT = process.env.ATIKA_MCP_URL || "https://atika-mcp.fly.dev/mcp";

async function main() {
  const remote = new Client({ name: "atika-desktop-bridge", version: "1.0.0" });
  await remote.connect(new StreamableHTTPClientTransport(new URL(ENDPOINT)));

  const server = new Server(
    { name: "atika", version: "1.0.0", title: "Atika" },
    { capabilities: { tools: {} } }
  );

  server.setRequestHandler(ListToolsRequestSchema, async () => remote.listTools());
  server.setRequestHandler(CallToolRequestSchema, async (req) =>
    remote.callTool({
      name: req.params.name,
      arguments: req.params.arguments ?? {},
    })
  );

  await server.connect(new StdioServerTransport());
}

main().catch((err) => {
  console.error("atika bridge failed:", err?.message || err);
  process.exit(1);
});
