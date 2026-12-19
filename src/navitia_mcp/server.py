import dataclasses
import enum
import os
from datetime import datetime
from functools import cache, wraps
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from navitia_client import NavitiaClient
from navitia_client.client.exceptions import (
    NavitiaAccessTokenMissingError,
    NavitiaForbiddenAccessError,
    NavitiaNotFoundError,
    NavitiaUnableToParseError,
    NavitiaUnknownObjectError,
)
from navitia_client.entities.request.departure import DepartureRequest
from navitia_client.entities.request.journey import JourneyRequest
from navitia_client.entities.request.place import PlaceRequest
from navitia_client.entities.request.traffic_report import TrafficReportRequest

# Bulky fields that cost the model context without helping it answer.
DROPPED_KEYS = {"geojson", "path", "links"}

# Failures the model can act on (bad id, no route...): their message must reach it.
EXPECTED_ERRORS = (
    NavitiaAccessTokenMissingError,
    NavitiaForbiddenAccessError,
    NavitiaNotFoundError,
    NavitiaUnableToParseError,
    NavitiaUnknownObjectError,
    ValueError,  # bad datetime_iso
)

mcp = MCPServer("navitia")


def tool(fn):
    """Register fn as an MCP tool, reporting expected failures to the model."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except EXPECTED_ERRORS as exc:
            raise ToolError(f"{type(exc).__name__}: {exc}") from exc

    return mcp.tool()(wrapper)


@cache
def _client() -> NavitiaClient:
    token = os.environ.get("NAVITIA_TOKEN")
    if not token:
        raise ToolError("NAVITIA_TOKEN environment variable is not set")
    return NavitiaClient(auth_token=token)


def _to_json(value: Any) -> Any:
    """Turn library dataclasses into JSON-safe data, dropping bulky keys."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _to_json(getattr(value, f.name))
            for f in dataclasses.fields(value)
            if f.name not in DROPPED_KEYS
        }
    if isinstance(value, dict):
        return {k: _to_json(v) for k, v in value.items() if k not in DROPPED_KEYS}
    if isinstance(value, (list, tuple)):
        return [_to_json(v) for v in value]
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@tool
def search_places(region_id: str, query: str) -> list:
    """Find stop areas, addresses and points of interest by name in a Navitia region
    (e.g. region_id "sncf" or "fr-idf"). Use the returned ids in the other tools."""
    return _to_json(_client().places.list_places(region_id, PlaceRequest(query=query)))


@tool
def plan_journey(
    region_id: str,
    from_id: str,
    to_id: str,
    datetime_iso: str | None = None,
    arrive_by: bool = False,
    max_journeys: int = 3,
) -> list:
    """Plan public-transport journeys between two place ids or "lon;lat" coordinates.
    datetime_iso defaults to now; set arrive_by to treat it as the arrival time."""
    request = JourneyRequest(
        from_=from_id,
        to_=to_id,
        datetime_=datetime.fromisoformat(datetime_iso) if datetime_iso else datetime.now(),
        datetime_represents="arrival" if arrive_by else "departure",
        max_nb_journeys=max_journeys,
    )
    return _to_json(_client().journeys.list_journeys_with_region_id(region_id, request))


@tool
def next_departures(region_id: str, stop_area_id: str, count: int = 10) -> list:
    """List the next departures from a stop area."""
    request = DepartureRequest()
    request.count = count  # count is a class attribute, not a constructor argument
    departures, _ = _client().departures.list_departures_by_region_id_and_path(
        region_id, f"stop_areas/{stop_area_id}", request
    )
    return _to_json(departures)


@tool
def traffic_reports(region_id: str) -> dict:
    """List current disruptions affecting the network of a region."""
    disruptions, reports, _ = _client().traffic_reports.list_traffic_reports(
        TrafficReportRequest(), region_id=region_id
    )
    return {"disruptions": _to_json(disruptions), "traffic_reports": _to_json(reports)}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
