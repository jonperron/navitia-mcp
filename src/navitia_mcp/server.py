import dataclasses
import enum
import os
from datetime import datetime
from functools import cache, wraps
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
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
from pydantic import Field

from navitia_mcp.models import (
    Journey,
    LineReports,
    Passage,
    Place,
    PtObject,
    Region,
    RouteSchedule,
    StopSchedule,
    TrafficReports,
)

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

# Every tool only reads the public Navitia API.
READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=True)

RegionId = Annotated[
    str,
    Field(description='Navitia region (coverage) id, e.g. "sncf" or "fr-idf"; see list_regions.'),
]
StopAreaId = Annotated[
    str,
    Field(
        description='Stop area id, e.g. "stop_area:SNCF:87391003", from search_places '
        "or places_nearby."
    ),
]
DatetimeIso = Annotated[
    str | None,
    Field(description='Local date-time in ISO 8601, e.g. "2026-03-14T08:30:00". Defaults to now.'),
]
Count = Annotated[int, Field(ge=1, description="Maximum number of results to return.")]
Lon = Annotated[float, Field(description="Longitude in WGS84 decimal degrees, e.g. 2.3522.")]
Lat = Annotated[float, Field(description="Latitude in WGS84 decimal degrees, e.g. 48.8566.")]


def tool(fn):
    """Register fn as a read-only MCP tool, reporting expected failures to the model."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except EXPECTED_ERRORS as exc:
            raise ToolError(f"{type(exc).__name__}: {exc}") from exc

    return mcp.tool(annotations=READ_ONLY)(wrapper)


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
def list_regions() -> list[Region]:
    """List the Navitia regions (coverages) with their id, name and validity period.
    Call this first when you do not know which region_id covers the place the user asks
    about. Region shapes are omitted."""
    return _to_json(_client().coverage.list_covered_areas(CoverageRequest(count=100)).results)


@tool
def search_places(
    region_id: RegionId,
    query: Annotated[str, Field(description='Free-text name, e.g. "Gare de Lyon".')],
) -> list[Place]:
    """Find stop areas, addresses and points of interest by name in a Navitia region.
    Each result has an id, a name and an embedded_type; use the ids in plan_journey,
    next_departures, next_arrivals and stop_schedules. To search by coordinate instead,
    use places_nearby."""
    return _to_json(_client().places.list_places(region_id, PlaceRequest(query=query)).results)


@tool
def plan_journey(
    region_id: RegionId,
    from_id: Annotated[
        str, Field(description='Origin: a place id from search_places, or "lon;lat".')
    ],
    to_id: Annotated[
        str, Field(description='Destination: a place id from search_places, or "lon;lat".')
    ],
    datetime_iso: DatetimeIso = None,
    arrive_by: Annotated[
        bool, Field(description="If true, datetime_iso is the latest arrival time.")
    ] = False,
    max_journeys: Annotated[
        int, Field(ge=1, description="Maximum number of alternative journeys to return.")
    ] = 3,
) -> list[Journey]:
    """Plan door-to-door public-transport journeys between two places, with real-time data
    where available. Each journey lists its departure and arrival times, duration,
    transfers and sections (walking, lines taken, stops). Use this to get from A to B;
    to see what leaves a single stop, use next_departures instead. Fails with
    NavitiaNotFoundError when no journey exists."""
    request = JourneyRequest(
        from_=from_id,
        to_=to_id,
        datetime_=_when(datetime_iso),
        datetime_represents="arrival" if arrive_by else "departure",
        max_nb_journeys=max_journeys,
    )
    return _to_json(_client().journeys.list_journeys_with_region_id(region_id, request).results)


@tool
def next_departures(
    region_id: RegionId, stop_area_id: StopAreaId, count: Count = 10
) -> list[Passage]:
    """List the next departures from a stop area over the coming 24 hours, soonest first,
    using real-time data where available. Each departure gives the line, direction and
    base and real-time departure times. Use next_arrivals for trains or buses arriving,
    stop_schedules for a full timetable at a given date, plan_journey to reach a
    destination."""
    response = _client().departures.list_departures_by_region_id_and_path(
        region_id, f"stop_areas/{stop_area_id}", DepartureRequest(count=count)
    )
    return _to_json(response.results)


@tool
def traffic_reports(region_id: RegionId) -> TrafficReports:
    """List the disruptions currently affecting a region's networks, grouped by network.
    Returns "traffic_reports" (each network with the lines and stops impacted, by
    disruption id) and "disruptions" (each with severity, cause, messages and application
    periods). Use line_reports instead for disruptions of one line or grouped by line."""
    response = _client().traffic_reports.list_traffic_reports(
        TrafficReportRequest(), region_id=region_id
    )
    return {
        "disruptions": _to_json(response.disruptions),
        "traffic_reports": _to_json(response.results),
    }


@tool
def places_nearby(
    region_id: RegionId,
    lon: Lon,
    lat: Lat,
    distance_m: Annotated[int, Field(ge=1, description="Search radius in metres.")] = 500,
    count: Count = 10,
) -> list[Place]:
    """List stop areas, stop points and points of interest within distance_m metres of a
    coordinate, nearest first, each with its id and distance. Use it to find the stops
    near the user; use search_places to search by name."""
    response = _client().places_nearby.list_objects_by_region_id_and_coordinates(
        region_id, lon, lat, PlacesNearbyRequest(distance=distance_m, count=count)
    )
    return _to_json(response.results)


@tool
def search_lines(
    region_id: RegionId,
    query: Annotated[str, Field(description='Line or network name, e.g. "RER A".')],
) -> list[PtObject]:
    """Find lines and networks by name (e.g. "RER A", "TER Bretagne").
    Use the returned line ids in stop_schedules and line_reports."""
    request = PublicTransportObjectRequest(query=query, type=("network", "line"))
    return _to_json(_client().pt_objects.list_public_transport_objects(region_id, request).results)


@tool
def next_arrivals(
    region_id: RegionId, stop_area_id: StopAreaId, count: Count = 10
) -> list[Passage]:
    """List the next arrivals at a stop area over the coming 24 hours, soonest first,
    using real-time data where available. Each arrival gives the line, origin direction
    and base and real-time arrival times. Use next_departures for what leaves the stop,
    stop_schedules for a full timetable at a given date."""
    response = _client().arrivals.list_arrivals_by_region_id_and_path(
        region_id, f"stop_areas/{stop_area_id}", ArrivalRequest(count=count)
    )
    return _to_json(response.results)


@tool
def stop_schedules(
    region_id: RegionId,
    stop_area_id: Annotated[
        str | None, Field(description="Stop area id from search_places, to get its timetable.")
    ] = None,
    line_id: Annotated[
        str | None, Field(description="Line id from search_lines, to restrict to one line.")
    ] = None,
    datetime_iso: DatetimeIso = None,
) -> list[StopSchedule] | list[RouteSchedule]:
    """Timetables for the 24 hours from datetime_iso, in the region's local time.
    With stop_area_id: one timetable per route serving the stop, limited to line_id if
    given. With only line_id: the whole line's timetable, one row per stop. Give at least
    one of the two, or the call fails. Use this for a timetable at a chosen date;
    next_departures and next_arrivals are quicker for "what leaves or arrives now"."""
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
def line_reports(
    region_id: RegionId,
    line_id: Annotated[
        str | None, Field(description="Line id from search_lines; omit for every line.")
    ] = None,
) -> LineReports:
    """List current disruptions per line in a region, or for one line if line_id is given.
    Returns "line_reports" (each line with its impacted objects) and "disruptions".
    Use traffic_reports instead for a per-network overview."""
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
def reverse_geocode(
    lon: Lon,
    lat: Lat,
    region_id: Annotated[
        str | None, Field(description="Region id from list_regions; omit to let Navitia find it.")
    ] = None,
) -> list[Place]:
    """Find the address at a coordinate, with its id usable as a place in plan_journey.
    Without region_id, Navitia also finds the region."""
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
