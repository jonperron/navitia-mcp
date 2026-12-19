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
from navitia_client.entities.request.arrival import ArrivalRequest
from navitia_client.entities.request.coverage import CoverageRequest
from navitia_client.entities.request.departure import DepartureRequest
from navitia_client.entities.request.journey import JourneyRequest
from navitia_client.entities.request.line_report import LineReportRequest
from navitia_client.entities.request.place import PlaceRequest
from navitia_client.entities.request.places_nearby import PlacesNearbyRequest
from navitia_client.entities.request.public_transport_object import PublicTransportObjectRequest
from navitia_client.entities.request.route_schedule import RouteScheduleRequest
from navitia_client.entities.request.stop_schedule import StopScheduleRequest
from navitia_client.entities.request.traffic_report import TrafficReportRequest

# Bulky fields that cost the model context without helping it answer.
DROPPED_KEYS = {"geojson", "path", "links", "shape"}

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


def _when(datetime_iso: str | None) -> datetime:
    return datetime.fromisoformat(datetime_iso) if datetime_iso else datetime.now()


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
def list_regions() -> list:
    """List the Navitia regions (coverages) and their ids. Call this first when you do not
    know which region_id covers the place the user asks about."""
    return _to_json(_client().coverage.list_covered_areas(CoverageRequest(count=100)).results)


@tool
def search_places(region_id: str, query: str) -> list:
    """Find stop areas, addresses and points of interest by name in a Navitia region
    (e.g. region_id "sncf" or "fr-idf"). Use the returned ids in the other tools."""
    return _to_json(_client().places.list_places(region_id, PlaceRequest(query=query)).results)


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
        datetime_=_when(datetime_iso),
        datetime_represents="arrival" if arrive_by else "departure",
        max_nb_journeys=max_journeys,
    )
    return _to_json(_client().journeys.list_journeys_with_region_id(region_id, request).results)


@tool
def next_departures(region_id: str, stop_area_id: str, count: int = 10) -> list:
    """List the next departures from a stop area."""
    response = _client().departures.list_departures_by_region_id_and_path(
        region_id, f"stop_areas/{stop_area_id}", DepartureRequest(count=count)
    )
    return _to_json(response.results)


@tool
def traffic_reports(region_id: str) -> dict:
    """List current disruptions affecting the network of a region."""
    response = _client().traffic_reports.list_traffic_reports(
        TrafficReportRequest(), region_id=region_id
    )
    return {
        "disruptions": _to_json(response.disruptions),
        "traffic_reports": _to_json(response.results),
    }


@tool
def places_nearby(
    region_id: str, lon: float, lat: float, distance_m: int = 500, count: int = 10
) -> list:
    """List stop areas, stop points and points of interest within distance_m metres
    of a coordinate."""
    response = _client().places_nearby.list_objects_by_region_id_and_coordinates(
        region_id, lon, lat, PlacesNearbyRequest(distance=distance_m, count=count)
    )
    return _to_json(response.results)


@tool
def search_lines(region_id: str, query: str) -> list:
    """Find lines and networks by name (e.g. "RER A", "TER Bretagne").
    Use the returned line ids in stop_schedules and line_reports."""
    request = PublicTransportObjectRequest(query=query, type=("network", "line"))
    return _to_json(_client().pt_objects.list_public_transport_objects(region_id, request).results)


@tool
def next_arrivals(region_id: str, stop_area_id: str, count: int = 10) -> list:
    """List the next arrivals at a stop area."""
    response = _client().arrivals.list_arrivals_by_region_id_and_path(
        region_id, f"stop_areas/{stop_area_id}", ArrivalRequest(count=count)
    )
    return _to_json(response.results)


@tool
def stop_schedules(
    region_id: str,
    stop_area_id: str | None = None,
    line_id: str | None = None,
    datetime_iso: str | None = None,
) -> list:
    """Timetable from datetime_iso (default now). With stop_area_id: the stop's timetable,
    limited to line_id if given. With only line_id: the whole line's timetable."""
    if stop_area_id:
        path = f"stop_areas/{stop_area_id}"
        if line_id:
            path = f"lines/{line_id}/{path}"
        response = _client().stop_schedules.list_stop_schedules_by_region_id_and_path(
            region_id, path, StopScheduleRequest(from_datetime=_when(datetime_iso))
        )
    elif line_id:
        response = _client().route_schedules.list_route_schedules_by_region_id_and_path(
            region_id, f"lines/{line_id}", RouteScheduleRequest(from_datetime=_when(datetime_iso))
        )
    else:
        raise ValueError("give stop_area_id, line_id or both")
    return _to_json(response.results)


@tool
def line_reports(region_id: str, line_id: str | None = None) -> dict:
    """List current disruptions per line in a region, or for one line if line_id is given."""
    response = _client().line_reports.list_line_reports(
        LineReportRequest(),
        region_id=region_id,
        resource_path=f"lines/{line_id}" if line_id else None,
    )
    return {
        "disruptions": _to_json(response.disruptions),
        "line_reports": _to_json(response.results),
    }


@tool
def reverse_geocode(lon: float, lat: float, region_id: str | None = None) -> list:
    """Find the address at a coordinate. Without region_id, Navitia also finds the region."""
    geocoding = _client().inverted_geocoding
    if region_id:
        response = geocoding.get_address_from_region_id_and_coordinates(region_id, lon, lat)
    else:
        response = geocoding.get_address_and_region_from_coordinates(lon, lat)
    return _to_json(response.results)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
