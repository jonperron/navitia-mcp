import enum
from dataclasses import dataclass
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from navitia_client.entities.response.navitia_response import NavitiaResponse

from navitia_mcp import server


class Mode(enum.Enum):
    BUS = "bus"


@dataclass
class Leg:
    mode: Mode
    at: datetime
    geojson: dict
    links: list


def test_to_json_converts_and_drops_bulky_keys():
    leg = Leg(Mode.BUS, datetime(2026, 1, 1, 8), {"big": 1}, [1])
    assert server._to_json([leg, {"path": 1, "ok": (1, 2)}]) == [
        {"mode": "bus", "at": "2026-01-01T08:00:00"},
        {"ok": [1, 2]},
    ]


def test_next_departures_sets_count_and_path():
    client = MagicMock()
    client.departures.list_departures_by_region_id_and_path.return_value = NavitiaResponse(
        results=[]
    )
    with patch.object(server, "_client", return_value=client):
        assert server.next_departures("sncf", "stop_area:X", count=3) == []
    region, path, request = client.departures.list_departures_by_region_id_and_path.call_args.args
    assert (region, path, request.count) == ("sncf", "stop_areas/stop_area:X", 3)


def test_expected_navitia_errors_reach_the_model():
    import asyncio

    from navitia_client.client.exceptions import NavitiaNotFoundError

    client = MagicMock()
    client.journeys.list_journeys_with_region_id.side_effect = NavitiaNotFoundError("no solution")
    with (
        patch.object(server, "_client", return_value=client),
        pytest.raises(ToolError, match="no solution"),
    ):
        asyncio.run(
            server.mcp.call_tool("plan_journey", {"region_id": "r", "from_id": "a", "to_id": "b"})
        )


def test_traffic_reports_splits_results_and_disruptions():
    client = MagicMock()
    client.traffic_reports.list_traffic_reports.return_value = NavitiaResponse(
        results=[{"id": "r"}], disruptions=[{"id": "d"}]
    )
    with patch.object(server, "_client", return_value=client):
        assert server.traffic_reports("sncf") == {
            "disruptions": [{"id": "d"}],
            "traffic_reports": [{"id": "r"}],
        }


def _call(tool, **kwargs):
    client = MagicMock()
    with patch.object(server, "_client", return_value=client):
        return tool(**kwargs), client


def test_list_regions_drops_shapes():
    client = MagicMock()
    client.coverage.list_covered_areas.return_value = NavitiaResponse(
        results=[{"id": "sncf", "shape": "MULTIPOLYGON(...)"}]
    )
    with patch.object(server, "_client", return_value=client):
        assert server.list_regions() == [{"id": "sncf"}]


def test_places_nearby_passes_distance_and_count():
    _, client = _call(
        server.places_nearby, region_id="sncf", lon=2.3, lat=48.8, distance_m=200, count=5
    )
    region, lon, lat, request = (
        client.places_nearby.list_objects_by_region_id_and_coordinates.call_args.args
    )
    assert (region, lon, lat, request.distance, request.count) == ("sncf", 2.3, 48.8, 200, 5)


def test_search_lines_restricts_to_lines_and_networks():
    _, client = _call(server.search_lines, region_id="sncf", query="RER A")
    region, request = client.pt_objects.list_public_transport_objects.call_args.args
    assert (region, request.query, tuple(request.type)) == ("sncf", "RER A", ("network", "line"))


def test_next_arrivals_sets_count_and_path():
    _, client = _call(server.next_arrivals, region_id="sncf", stop_area_id="stop_area:X", count=3)
    region, path, request = client.arrivals.list_arrivals_by_region_id_and_path.call_args.args
    assert (region, path, request.count) == ("sncf", "stop_areas/stop_area:X", 3)


def test_stop_schedules_picks_endpoint_and_path():
    when = "2026-01-01T08:00:00"
    _, client = _call(
        server.stop_schedules, region_id="r", stop_area_id="sa", line_id="l", datetime_iso=when
    )
    _, path, request = (
        client.stop_schedules.list_stop_schedules_by_region_id_and_path.call_args.args
    )
    assert (path, request.from_datetime) == ("lines/l/stop_areas/sa", datetime(2026, 1, 1, 8))

    _, client = _call(server.stop_schedules, region_id="r", line_id="l")
    _, path, _ = client.route_schedules.list_route_schedules_by_region_id_and_path.call_args.args
    assert path == "lines/l"

    with pytest.raises(ToolError, match="stop_area_id"):
        server.stop_schedules(region_id="r")


def test_line_reports_filters_by_line():
    client = MagicMock()
    client.line_reports.list_line_reports.return_value = NavitiaResponse(
        results=[{"id": "lr"}], disruptions=[{"id": "d"}]
    )
    with patch.object(server, "_client", return_value=client):
        assert server.line_reports("sncf", line_id="line:A") == {
            "disruptions": [{"id": "d"}],
            "line_reports": [{"id": "lr"}],
        }
    assert client.line_reports.list_line_reports.call_args.kwargs["resource_path"] == "lines/line:A"


def test_reverse_geocode_with_and_without_region():
    _, client = _call(server.reverse_geocode, lon=2.3, lat=48.8, region_id="sncf")
    geocoding = client.inverted_geocoding
    geocoding.get_address_from_region_id_and_coordinates.assert_called_once_with("sncf", 2.3, 48.8)

    _, client = _call(server.reverse_geocode, lon=2.3, lat=48.8)
    client.inverted_geocoding.get_address_and_region_from_coordinates.assert_called_once_with(
        2.3, 48.8
    )


def test_every_tool_is_read_only_and_documents_its_parameters():
    import asyncio

    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 11
    for t in tools:
        assert t.annotations.read_only_hint, t.name
        assert t.output_schema, t.name
        for name, prop in t.input_schema.get("properties", {}).items():
            assert prop.get("description"), f"{t.name}.{name}"


def test_structured_output_keeps_undeclared_navitia_keys():
    import asyncio

    client = MagicMock()
    client.departures.list_departures_by_region_id_and_path.return_value = NavitiaResponse(
        results=[
            {
                "stop_date_time": {"departure_date_time": "2026-01-01T08:00:00", "links": []},
                "route": {"id": "route:A"},
                "stop_point": {"id": "sp"},
                "extra": 1,
            }
        ]
    )
    with patch.object(server, "_client", return_value=client):
        result = asyncio.run(
            server.mcp.call_tool("next_departures", {"region_id": "r", "stop_area_id": "sa"})
        )
    (departure,) = result.structured_content["result"]
    assert departure["extra"] == 1
    assert departure["stop_date_time"]["departure_date_time"] == "2026-01-01T08:00:00"
