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
