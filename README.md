# navitia-mcp

An MCP server that exposes [Navitia](https://doc.navitia.io) public-transport data,
built on [python-navitia-client](https://github.com/jonperron/python-navitia-client).

## Tools

| Tool | What it does |
|------|--------------|
| `list_regions` | Navitia regions and their ids. Start here when the region is unknown. |
| `search_places` | Find stop areas, addresses and POIs by name. Gives the ids the other tools need. |
| `places_nearby` | Stops and POIs within a distance of a coordinate. |
| `reverse_geocode` | Address at a coordinate. |
| `search_lines` | Find lines and networks by name. |
| `plan_journey` | Plan journeys between two place ids or `lon;lat` coordinates. |
| `next_departures` | Next departures from a stop area. |
| `next_arrivals` | Next arrivals at a stop area. |
| `stop_schedules` | Timetable of a stop (optionally for one line), or of a whole line. |
| `traffic_reports` | Current disruptions in a region. |
| `line_reports` | Current disruptions per line, or for one line. |

Bulky fields (`geojson`, `path`, `links`, `shape`) are dropped from responses to save model context.

## Configuration

| Variable | Required | Description |
|---|---|---|
| `NAVITIA_TOKEN` | Yes, for tool calls | Your [Navitia API token](https://navitia.io). Without it the server still starts and lists its tools, but every tool call returns an error saying it is not set. |

## Client setup

Install the dependencies first: `uv sync`.

### Claude Code

```bash
claude mcp add navitia -e NAVITIA_TOKEN=... -- uv --directory /path/to/navitia-mcp run navitia-mcp
```

### Claude Desktop, Cursor, Windsurf and other `mcpServers` clients

Add to `claude_desktop_config.json`, `~/.cursor/mcp.json`,
`~/.codeium/windsurf/mcp_config.json` or your client's equivalent:

```json
{
  "mcpServers": {
    "navitia": {
      "command": "uv",
      "args": ["--directory", "/path/to/navitia-mcp", "run", "navitia-mcp"],
      "env": { "NAVITIA_TOKEN": "..." }
    }
  }
}
```

### VS Code

`.vscode/mcp.json`. The `inputs` entry makes VS Code prompt for the token once
and store it, so it never lands in the file:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "navitia-token",
      "description": "Navitia API token",
      "password": true
    }
  ],
  "servers": {
    "navitia": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "/path/to/navitia-mcp", "run", "navitia-mcp"],
      "env": { "NAVITIA_TOKEN": "${input:navitia-token}" }
    }
  }
}
```

Then run **MCP: List Servers** from the command palette and start `navitia`;
its tools show up in Copilot Chat's agent mode.

## Docker

```bash
docker build -t navitia-mcp .
docker run -i --rm -e NAVITIA_TOKEN=... navitia-mcp
```

The container speaks MCP over stdio, so keep `-i`. In a client config use
`"command": "docker"` with `"args": ["run", "-i", "--rm", "-e", "NAVITIA_TOKEN", "navitia-mcp"]`
(a bare `-e NAVITIA_TOKEN` passes the value from the client's `env`).

Released images are published to `ghcr.io/jonperron/navitia-mcp` (tags `X.Y.Z` and `X.Y`),
so `docker pull ghcr.io/jonperron/navitia-mcp` works without building.

## Glama

The repository is set up for hosting on [Glama](https://glama.ai) (`glama.json`,
`Dockerfile`). Glama runs the stdio server and exposes it over Streamable HTTP.
Set `NAVITIA_TOKEN` in the Glama deployment environment.

## Test

```bash
uv run pytest
uvx ruff format --check .
uvx ruff check .
```
