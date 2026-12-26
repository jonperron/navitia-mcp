"""Output schemas of the tools.

They mirror the navitia_client response dataclasses after server._to_json: datetimes are
local ISO 8601 strings, enums their values, bulky keys dropped. Only the fields worth
knowing are declared; extra="allow" keeps every other key Navitia returns.
"""

from typing import Any, TypedDict

from pydantic import ConfigDict, with_config

Obj = dict[str, Any]
_OPEN = with_config(ConfigDict(extra="allow"))


@_OPEN
class Region(TypedDict, total=False):
    """A Navitia coverage: pass its id as region_id."""

    id: str
    name: str | None
    status: str | None
    start_production_date: str | None
    end_production_date: str | None


@_OPEN
class Place(TypedDict, total=False):
    """A stop area, stop point, address, point of interest or administrative region.
    The object itself is under the key named by embedded_type."""

    id: str
    name: str
    embedded_type: str
    quality: int | None
    distance: int | None  # metres, places_nearby only
    stop_area: Obj | None
    stop_point: Obj | None
    address: Obj | None
    poi: Obj | None
    administrative_region: Obj | None


@_OPEN
class DisplayInformation(TypedDict, total=False):
    """How a vehicle is shown to travellers."""

    network: str
    commercial_mode: str | None
    physical_mode: str | None
    code: str
    name: str
    label: str | None
    direction: str
    headsign: str | None
    color: str


@_OPEN
class Section(TypedDict, total=False):
    """One leg of a journey: public_transport, street_network (walk, bike...), transfer
    or waiting."""

    type: str
    mode: str | None
    duration: int  # seconds
    departure_date_time: str
    arrival_date_time: str
    base_departure_date_time: str | None
    base_arrival_date_time: str | None
    from_: Obj | None
    to: Obj | None
    display_informations: DisplayInformation | None
    stop_date_times: list[Obj] | None


@_OPEN
class Journey(TypedDict, total=False):
    """A door-to-door itinerary."""

    type: str  # e.g. best, rapid, comfort, fastest
    status: str
    duration: int  # seconds
    nb_transfers: int
    requested_date_time: str
    departure_date_time: str
    arrival_date_time: str
    tags: list[str]
    fare: Obj | None
    sections: list[Section]


@_OPEN
class StopDateTime(TypedDict, total=False):
    """Real-time times, with the base (scheduled) ones when they differ."""

    departure_date_time: str
    arrival_date_time: str
    base_departure_date_time: str | None
    base_arrival_date_time: str | None
    data_freshness: str | None  # realtime or base_schedule


@_OPEN
class Passage(TypedDict, total=False):
    """A departure or arrival at a stop."""

    display_informations: DisplayInformation | None
    stop_date_time: StopDateTime
    stop_point: Obj
    route: Obj


@_OPEN
class Disruption(TypedDict, total=False):
    """An incident; traffic and line reports refer to it by id."""

    id: str
    status: str | None  # past, active or future
    severity: Obj | None  # name, effect, color, priority
    cause: str | None
    category: str | None
    messages: list[Obj] | None  # text per channel
    application_periods: list[Obj] | None  # begin, end
    impacted_objects: list[Obj] | None
    updated_at: str | None


@_OPEN
class TrafficReport(TypedDict, total=False):
    """The disrupted objects of one network."""

    network: Obj
    lines: list[Obj] | None
    stop_areas: list[Obj] | None
    vehicle_journeys: list[Obj] | None


class TrafficReports(TypedDict):
    disruptions: list[Disruption]
    traffic_reports: list[TrafficReport]


@_OPEN
class LineReport(TypedDict, total=False):
    """A disrupted line with the objects impacted on it."""

    line: Obj
    pt_objects: list[Obj]


class LineReports(TypedDict):
    disruptions: list[Disruption]
    line_reports: list[LineReport]


@_OPEN
class PtObject(TypedDict, total=False):
    """A line or network; the object itself is under the key named by embedded_type."""

    id: str
    name: str
    embedded_type: str
    quality: int | None
    line: Obj | None
    network: Obj | None


@_OPEN
class ScheduleTime(TypedDict, total=False):
    date_time: str | None
    base_date_time: str | None
    data_freshness: str | None
    additional_informations: list[str]


@_OPEN
class StopSchedule(TypedDict, total=False):
    """The timetable of one route at a stop (stop_area_id given)."""

    display_informations: DisplayInformation
    route: Obj
    stop_point: Obj
    date_times: list[ScheduleTime]
    additional_informations: str | None  # e.g. no_departure_this_day, terminus


@_OPEN
class RouteSchedule(TypedDict, total=False):
    """The timetable of a whole route (only line_id given): table.headers holds one
    vehicle per column, table.rows one stop per row with its date_times."""

    display_informations: DisplayInformation
    table: Obj
