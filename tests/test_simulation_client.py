import asyncio
import json

import httpx
import pytest

from backend.modules.matches import simulation_client as simulation
from backend.modules.matches.models import MatchShotSimulationStatus
from backend.modules.matches.models import MatchShotType


def test_simulation_client_validates_successful_response() -> None:
    async def run() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            request_payload = json.loads(request.content)
            assert request_payload["shot"] == {
                "angle": -0.74,
                "power": 0.86,
                "type": "bomb",
                "ability_activation_ms": 750,
            }
            assert request_payload["client_world"] == {
                "sequence": 1,
                "entities": {
                    "footballer:1": {"destroyed": False, "hp": 2},
                },
                "bodies": {
                    "footballer:1:body": {"x": 10, "y": 20, "angle": 0},
                },
            }
            assert request_payload["bomb_diagnostic"] == {
                "tick": 45,
                "x": 1285.25,
                "y": 587.5,
            }
            payload = {
                "sequence": 1,
                "world_source": "client",
                "post_hit": True,
                "status": "settled",
                "ticks": 241,
                "simulated_ms": 4016.667,
                "initial_result": {
                    "goal_scored": False,
                    "objects_remaining": 15,
                    "footballers_remaining": 11,
                },
                "result": {
                    "goal_scored": True,
                    "objects_remaining": 8,
                    "footballers_remaining": 9,
                },
                "world_snapshot": {
                    "schema_version": 2,
                    "sequence": 1,
                },
            }
            assert request.url.path == "/simulate/shot"
            return httpx.Response(200, json=payload)

        client = simulation.SimulationClient(
            "http://simulation.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            response = await client.simulate_shot(
                sequence=1,
                source={"type": "defense", "defense": {}},
                angle=-0.74,
                power=0.86,
                shot_type=MatchShotType.BOMB,
                ability_activation_ms=750,
                bomb_diagnostic={
                    "tick": 45,
                    "x": 1285.25,
                    "y": 587.5,
                },
                client_world={
                    "sequence": 1,
                    "entities": {
                        "footballer:1": {"destroyed": False, "hp": 2},
                    },
                    "bodies": {
                        "footballer:1:body": {
                            "x": 10,
                            "y": 20,
                            "angle": 0,
                        },
                    },
                },
            )
        finally:
            await client.close()

        assert response.status == MatchShotSimulationStatus.SETTLED
        assert response.post_hit is True
        assert response.result.goal_scored is True
        assert response.initial_result.footballers_remaining == 11
        assert response.world_snapshot["sequence"] == 1

    asyncio.run(run())


def test_simulation_client_maps_service_and_contract_errors() -> None:
    async def run() -> None:
        responses = iter([
            httpx.Response(503, json={"error": {"code": "busy"}}),
            httpx.Response(200, json={"sequence": 1}),
        ])

        async def handler(_: httpx.Request) -> httpx.Response:
            return next(responses)

        client = simulation.SimulationClient(
            "http://simulation.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(simulation.SimulationUnavailableError):
                await client.simulate_shot(
                    sequence=1,
                    source={"type": "defense", "defense": {}},
                    angle=-0.5,
                    power=1,
                )
            with pytest.raises(simulation.SimulationResponseError):
                await client.simulate_shot(
                    sequence=1,
                    source={"type": "defense", "defense": {}},
                    angle=-0.5,
                    power=1,
                )
        finally:
            await client.close()

    asyncio.run(run())
