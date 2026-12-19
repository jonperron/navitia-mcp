# navitia-mcp

An MCP server that exposes [Navitia](https://doc.navitia.io) public-transport data,
built on [python-navitia-client](https://github.com/jonperron/python-navitia-client).

## Tools

| Tool | What it does |
|------|--------------|
| `search_places` | Find stop areas, addresses and POIs by name. Gives the ids the other tools need. |
| `plan_journey` | Plan journeys between two place ids or `lon;lat` coordinates. |
| `next_departures` | Next departures from a stop area. |
| `traffic_reports` | Current disruptions in a region. |

Bulky fields (`geojson`, `path`, `links`) are dropped from responses to save model context.

## Run

Requires a Navitia token in `NAVITIA_TOKEN`.

```bash
uv sync
NAVITIA_TOKEN=... uv run navitia-mcp
```

Add it to Claude Code:

```bash
claude mcp add navitia -e NAVITIA_TOKEN=... -- uv --directory /path/to/navitia-mcp run navitia-mcp
```

## Test

```bash
uv run pytest
```
