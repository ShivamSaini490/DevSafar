import asyncio
import json
import logging
import secrets
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import LangGraphTripPlanner, TripPlanningFailure
from app.agents.llm import GroqIntentModel, IntentModel
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limiter import (
    ExternalCallBudget,
    PlanningAdmissionService,
)
from app.core.security import utc_now
from app.db.session import create_redis_client
from app.integrations.base import ProviderBundle
from app.models.conversation import Conversation
from app.models.itinerary import Itinerary
from app.models.message import Message
from app.models.trip import Trip
from app.rag.retriever import RetrievalResult
from app.schemas.trip import TripRequirements
from app.services.planning_service import PlanningStreamStore
from app.services.price_engine import PriceEngine


def _csrf_headers(client: AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


async def _signup_login(
    client: AsyncClient,
    payload: dict[str, str],
) -> None:
    assert (await client.post("/api/v1/auth/signup", json=payload)).status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200


async def _conversation(client: AsyncClient) -> str:
    response = await client.post(
        "/api/v1/conversations",
        json={},
        headers=_csrf_headers(client),
    )
    assert response.status_code == 201
    return response.json()["id"]


def _sse_events(text: str) -> list[tuple[str | None, dict[str, Any]]]:
    events: list[tuple[str | None, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        if not block or block.startswith(":"):
            continue
        event_id: str | None = None
        data: str | None = None
        for line in block.splitlines():
            if line.startswith("id: "):
                event_id = line[4:]
            elif line.startswith("data: "):
                data = line[6:]
        if data is not None:
            events.append((event_id, json.loads(data)))
    return events


class FlightClarificationModel:
    async def ainvoke(self, messages: list[Any]) -> dict[str, Any]:
        payload = json.loads(messages[-1].content.split("\n", 1)[1])
        if payload["user_prompt"] == "mujhe flight batao":
            return {"lookup_kind": "transport"}
        assert payload["user_prompt"] == "delhi se hyderabad"
        assert payload["pending_lookup"]["requirements"]["preferred_modes"] == ["flight"]
        # Deliberately return an itinerary-shaped result for the route-only reply.
        return {"lookup_kind": None, "origin": "Delhi", "destinations": ["Hyderabad"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["saved", "temporary"])
@pytest.mark.parametrize("async_mode", [False, True])
async def test_flight_clarification_keeps_lookup_scope_across_turns(
    app: FastAPI, client: AsyncClient, db_session: AsyncSession, settings: Settings,
    valid_signup: dict[str, str], mode: str, async_mode: bool,
) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("intent-test-key")})
    providers = Mock(side_effect=AssertionError("Full research must not run"))
    prices = Mock(spec=PriceEngine)
    prices.lookup_transport.side_effect = lambda **args: args["options"]
    now = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    app.state.trip_planner = LangGraphTripPlanner(
        configured, intent_model=GroqIntentModel(configured, client=FlightClarificationModel()),
        provider_factory=providers, price_engine=prices, now_provider=lambda: now,
    )
    headers = {}
    session_id = secrets.token_urlsafe(32)
    token = None
    if mode == "saved":
        await _signup_login(client, valid_signup)
        conversation_id = await _conversation(client)
        url = f"/api/v1/conversations/{conversation_id}/messages"
        headers = _csrf_headers(client)
    else:
        url = "/api/v1/chat/temporary"
    if async_mode:
        url += "?async=true"
        if mode == "saved":
            url += "&inline_replies=true"

    async def send(prompt: str) -> dict[str, Any]:
        nonlocal token
        payload = {"content": prompt}
        if mode == "temporary":
            payload["temp_session_id"] = session_id
            if token is not None:
                payload["temp_token"] = token
        response = await client.post(url, json=payload, headers=headers)
        streamed = async_mode and not (mode == "saved" and prompt == "thanks")
        assert response.status_code == (202 if streamed else 201 if mode == "saved" else 200)
        body = response.json()
        token = body.get("temp_token") or token
        if not streamed:
            return body["trip"]
        params = {"temp_session_id": session_id, "temp_token": token} if mode == "temporary" else {}
        stream = await client.get(body["events_url"], params=params)
        assert stream.status_code == 200
        events = [event for _, event in _sse_events(stream.text)]
        assert all(event.get("stage") in {None, "intent", "research"} for event in events)
        assert events[-1]["event"] == "completed"
        return events[-1]["trip"]

    initial = await send("mujhe flight batao")
    assert initial["assistant_reply"] and "pending_lookup" not in initial
    assert not initial["booking_links"]
    thanks = await send("thanks")
    assert thanks["assistant_reply"] and not thanks["booking_links"]
    route = await send("delhi se hyderabad")
    assert "kis date" in route["assistant_reply"]
    assert route["itinerary_days"] == []
    assert not route["booking_links"]
    prices.lookup_transport.assert_not_awaited()
    if mode == "saved":
        assert (await client.get(f"/api/v1/conversations/{conversation_id}")).json()["title"] == "New trip"
    fares = await send("kal")
    assert "Flight · Delhi → Hyderabad" in fares["assistant_reply"]
    assert fares["itinerary_days"] == []
    assert {link["mode"] for link in fares["booking_links"]} == {"flight"}
    prices.lookup_transport.assert_awaited_once()
    options = prices.lookup_transport.await_args.kwargs["options"]
    assert [option.mode for option in options] == ["flight"]
    assert options[0].travel_date.isoformat() == "2026-12-01"
    providers.assert_not_called()
    assert await db_session.scalar(select(func.count(Trip.id))) == 0
    assert await db_session.scalar(select(func.count(Itinerary.id))) == 0
    if mode == "temporary":
        assert await db_session.scalar(select(func.count(Message.id))) == 0
    else:
        assert (await client.get(f"/api/v1/conversations/{conversation_id}")).json()["title"] == (
            "Delhi → Hyderabad"
        )
        assert (await client.get("/api/v1/conversations")).json()[0]["title"] == "Delhi → Hyderabad"
        history = await client.get(f"/api/v1/conversations/{conversation_id}/messages")
        assert history.status_code == 200
        assert history.json()[-1]["trip"]["booking_links"] == fares["booking_links"]
        pending_rows = (await db_session.scalars(
            select(Message.pending_lookup).where(Message.role == "assistant")
            .order_by(Message.created_at, Message.id)
        )).all()
        assert [row is not None for row in pending_rows] == [True, True, True, False]


@pytest.mark.asyncio
async def test_sync_saved_mode_remains_unchanged(
    client: AsyncClient,
    valid_signup: dict[str, str],
) -> None:
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "Plan synchronously"},
        headers=_csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["trip"]["status"] == "completed"
    assert "events_url" not in response.json()


@pytest.mark.asyncio
async def test_saved_chats_run_in_parallel_and_save_replies_to_their_own_history(
    app: FastAPI, client: AsyncClient, valid_signup: dict[str, str],
) -> None:
    await _signup_login(client, valid_signup)
    first_chat, second_chat = await _conversation(client), await _conversation(client)
    entered: asyncio.Queue[str] = asyncio.Queue()
    releases = {chat: asyncio.Event() for chat in (first_chat, second_chat)}
    planner = app.state.trip_planner

    async def wait_before_planning(**kwargs: Any) -> Any:
        chat = str(kwargs["conversation_id"])
        entered.put_nowait(chat)
        await releases[chat].wait()
        return await planner.run(**kwargs)

    app.state.trip_planner = Mock(run=wait_before_planning)

    async def send(chat: str, content: str) -> Any:
        return await client.post(
            f"/api/v1/conversations/{chat}/messages?async=true",
            json={"content": content}, headers=_csrf_headers(client),
        )

    async with asyncio.TaskGroup() as group:
        try:
            first = group.create_task(send(first_chat, "First chat trip"))
            assert await asyncio.wait_for(entered.get(), timeout=5) == first_chat

            duplicate = await send(first_chat, "Duplicate while pending")
            assert duplicate.status_code == 409
            assert duplicate.json()["error"]["code"] == "planning_already_running"

            second = group.create_task(send(second_chat, "Second chat trip"))
            assert await asyncio.wait_for(entered.get(), timeout=5) == second_chat
            releases[second_chat].set()
            second_response = await asyncio.wait_for(second, timeout=5)
            assert second_response.status_code == 202
            assert not first.done()
        finally:
            for release in releases.values():
                release.set()

    first_response = first.result()
    assert first_response.status_code == 202
    assert first_response.json()["trip_id"] != second_response.json()["trip_id"]
    for chat, result, prompt in (
        (first_chat, first_response, "First chat trip"),
        (second_chat, second_response, "Second chat trip"),
    ):
        stream = await client.get(result.json()["events_url"])
        assert _sse_events(stream.text)[-1][1]["event"] == "completed"
        history = (await client.get(f"/api/v1/conversations/{chat}/messages")).json()
        assert [message["role"] for message in history] == ["user", "assistant"]
        assert history[0]["content"] == prompt
        assert all(message["conversation_id"] == chat for message in history)


@pytest.mark.asyncio
async def test_parallel_saved_chats_finish_when_research_and_bus_search_stall(
    app: FastAPI, client: AsyncClient, valid_signup: dict[str, str], settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _signup_login(client, valid_signup)
    chats = [await _conversation(client) for _ in range(2)]
    started_places: list[str] = []
    cancelled_places: list[str] = []
    started_buses: list[UUID] = []
    cancelled_buses: list[UUID] = []
    both_researching = asyncio.Event()
    both_pricing = asyncio.Event()

    async def intent(*, user_prompt: str, **_kwargs: Any) -> TripRequirements:
        origin, destination = ("Mathura", "Agra") if "Mathura" in user_prompt else (
            "Delhi", "Haridwar",
        )
        return TripRequirements(
            origin=origin, destinations=[destination], budget=1 if destination == "Agra" else None,
        )

    async def slow_places(requirements: TripRequirements) -> Any:
        city = requirements.destinations[0]
        started_places.append(city)
        if len(started_places) == 2 and not cancelled_places:
            both_researching.set()
        try:
            await asyncio.Future()
        finally:
            cancelled_places.append(city)

    async def slow_buses(*, trip_id: UUID, **_kwargs: Any) -> Any:
        started_buses.append(trip_id)
        if len(started_buses) == 2 and not cancelled_buses:
            both_pricing.set()
        try:
            await asyncio.Future()
        finally:
            cancelled_buses.append(trip_id)

    def providers(now: datetime) -> ProviderBundle:
        return ProviderBundle.stubs(now).with_places(
            Mock(attractions=slow_places, degradation_reason="provider_error", degradation_warnings=[]),
            source_name="tavily",
        )

    now = datetime(2026, 12, 2, 8, tzinfo=UTC)
    configured = settings.model_copy(update={"graph_timeout_seconds": 2.0, "maps_provider": "stub"})
    prices = PriceEngine(
        configured, app.state.redis, app.state.db_session_factory, now_provider=lambda: now,
    )
    monkeypatch.setattr(prices, "_enrich_buses", slow_buses)
    app.state.trip_planner = LangGraphTripPlanner(
        configured, intent_model=Mock(extract_requirements=intent),
        provider_factory=providers, price_engine=prices, now_provider=lambda: now,
    )

    prompts = ["mujhe Mathura se Agra jana hai kl", "Plan a trip from Delhi to Haridwar tomorrow"]
    async with asyncio.timeout(5):
        replies = await asyncio.gather(*(
            client.post(f"/api/v1/conversations/{chat}/messages?async=true",
                        json={"content": prompt}, headers=_csrf_headers(client))
            for chat, prompt in zip(chats, prompts, strict=True)
        ))

    assert both_researching.is_set() and both_pricing.is_set()
    assert sorted(cancelled_places) == ["Agra", "Haridwar"]
    assert sorted(started_buses) == sorted(cancelled_buses)
    assert len(set(started_buses)) == len(started_buses) == 2
    for reply, chat, destination in zip(replies, chats, ["Agra", "Haridwar"], strict=True):
        assert reply.status_code == 202
        event_response = await client.get(reply.json()["events_url"])
        events = [event for _, event in _sse_events(event_response.text)]
        assert events[-1]["event"] == "completed"
        assert any(e.get("stage") == "planning" and e.get("status") == "degraded" for e in events)
        history = (await client.get(f"/api/v1/conversations/{chat}/messages")).json()
        trip = history[-1]["trip"]
        assert trip["requirements"]["destinations"] == [destination]
        assert trip["requirements"]["start_date"] == "2026-12-03"
        assert trip["route_legs"] and trip["transport_options"]
        sources = {item["name"]: item for item in trip["data_sources"]}
        assert len(sources) == len(trip["data_sources"])
        assert sources["tavily"]["reason"] == sources["apify_redbus"]["reason"] == "timeout"
        assert all(option["price"]["price_type"] != "live_quote" for option in trip["transport_options"])
        if destination == "Agra":
            assert trip["feasible"] is False
            assert sum(e.get("stage") == "planning" and e.get("status") == "started" for e in events) > 1


@pytest.mark.asyncio
async def test_saved_check_in_streams_and_saves_text_without_creating_a_trip(
    client: AsyncClient, db_session: AsyncSession, valid_signup: dict[str, str],
) -> None:
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    url = f"/api/v1/conversations/{conversation_id}/messages"
    started = await client.post(
        f"{url}?async=true", json={"content": "how are you"}, headers=_csrf_headers(client),
    )
    assert started.status_code == 202
    stream = await client.get(started.json()["events_url"])
    events = [event for _, event in _sse_events(stream.text)]
    assert all(event.get("stage") in (None, "intent") for event in events)
    assert events[-1]["trip"]["assistant_reply"].startswith("I'm doing well")
    assert await db_session.scalar(select(func.count(Trip.id))) == 0
    assert await db_session.scalar(
        select(Message.content).where(Message.role == "assistant")
    ) == events[-1]["trip"]["assistant_reply"]
    conversation_url = f"/api/v1/conversations/{conversation_id}"
    before = (await client.get(conversation_url)).json()
    assert before["title"] == "New trip"

    search = await client.post(
        f"{url}?async=true&inline_replies=true", json={"content": "Hi, plan the example trip"},
        headers=_csrf_headers(client),
    )
    assert search.status_code == 202
    search_stream = await client.get(search.json()["events_url"])
    assert _sse_events(search_stream.text)[-1][1]["event"] == "completed"
    after = (await client.get(conversation_url)).json()
    assert after["title"] == "Hyderabad → Puducherry → Rameshwaram"
    assert after["expires_at"] == before["expires_at"]


@pytest.mark.asyncio
async def test_inline_greeting_saves_history_without_a_planner_or_stream(
    app: FastAPI, client: AsyncClient, settings: Settings, db_session: AsyncSession,
    valid_signup: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    planner_run = AsyncMock(side_effect=AssertionError("A greeting should not run the graph"))
    stream_create = AsyncMock(side_effect=AssertionError("A greeting should not start a stream"))
    monkeypatch.setattr(app.state.trip_planner, "run", planner_run)
    monkeypatch.setattr(PlanningStreamStore, "create_saved", stream_create)
    await app.state.redis.set(PlanningAdmissionService.GLOBAL_KEY, settings.planning_max_concurrent)

    url = f"/api/v1/conversations/{conversation_id}/messages"
    reply = await client.post(
        f"{url}?async=true&inline_replies=true", json={"content": " Hi! "},
        headers=_csrf_headers(client),
    )
    assert reply.status_code == 201
    body = reply.json()
    assert "events_url" not in body
    assert body["assistant_message"]["content"].startswith("Hi!")
    history = (await client.get(url)).json()
    assert [entry["id"] for entry in history] == [
        body["user_message"]["id"], body["assistant_message"]["id"],
    ]
    assert await db_session.scalar(select(func.count(Trip.id))) == 0
    assert await app.state.redis.get(PlanningAdmissionService.GLOBAL_KEY) == str(
        settings.planning_max_concurrent
    )
    planner_run.assert_not_awaited()
    stream_create.assert_not_awaited()


@pytest.mark.asyncio
async def test_saved_async_stream_stages_resume_and_persists_result(
    client: AsyncClient,
    valid_signup: dict[str, str],
) -> None:
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    started = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages?async=true",
        json={"content": "Plan asynchronously"},
        headers=_csrf_headers(client),
    )

    assert started.status_code == 202
    body = started.json()
    assert body["status"] == "running"
    assert body["user_message"]["role"] == "user"
    assert body["events_url"].endswith(f"/{body['trip_id']}/events")

    stream = await client.get(body["events_url"])
    assert stream.status_code == 200
    assert stream.headers["cache-control"] == "no-store"
    assert stream.headers["x-accel-buffering"] == "no"
    events = _sse_events(stream.text)
    progress = [event for _, event in events if event["event"] == "progress"]
    assert [(event["stage"], event["status"]) for event in progress] == [
        ("intent", "started"),
        ("intent", "completed"),
        ("research", "started"),
        ("research", "completed"),
        ("planning", "started"),
        ("planning", "completed"),
        ("validation", "started"),
        ("validation", "completed"),
        ("response", "started"),
        ("response", "completed"),
    ]
    assert events[-1][1] == {"event": "completed", "trip_id": body["trip_id"]}

    first_id = events[0][0]
    assert first_id is not None
    resumed = await client.get(
        body["events_url"],
        headers={"Last-Event-ID": first_id},
    )
    resumed_events = _sse_events(resumed.text)
    assert resumed_events
    assert all(event_id != first_id for event_id, _ in resumed_events)
    assert resumed_events[-1][1]["event"] == "completed"

    stored = await client.get(f"/api/v1/trips/{body['trip_id']}")
    assert stored.status_code == 200
    assert stored.json()["trip_id"] == body["trip_id"]
    history = await client.get(f"/api/v1/conversations/{conversation_id}/messages")
    assert history.status_code == 200
    assert history.json()[-1]["trip"]["trip_id"] == body["trip_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing_routes", [False, True])
async def test_research_stream_displays_route_limits_only_for_missing_routes(
    app: FastAPI, client: AsyncClient, valid_signup: dict[str, str], settings: Settings,
    fake_intent_model: IntentModel, missing_routes: bool,
) -> None:
    places = Mock(
        attractions=AsyncMock(return_value=[]), degradation_reason="quota_exhausted",
        degradation_warnings=[],
    )
    rag = Mock(retrieve=AsyncMock(return_value=RetrievalResult([], True, "timeout")))

    def providers(fetched_at: datetime) -> ProviderBundle:
        bundle = ProviderBundle.stubs(fetched_at).with_places(places, source_name="tavily")
        if missing_routes:
            return bundle.with_maps(Mock(route_legs=AsyncMock(return_value=[])), source_name="osrm")
        return bundle

    app.state.trip_planner = LangGraphTripPlanner(
        settings.model_copy(update={"rag_enabled": True}), intent_model=fake_intent_model,
        provider_factory=providers, rag_retriever=rag,
        now_provider=lambda: datetime(2026, 10, 29, 8, 0, tzinfo=UTC),
    )
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    started = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages?async=true",
        json={"content": "Plan my trip"}, headers=_csrf_headers(client),
    )
    assert started.status_code == 202

    stream = await client.get(started.json()["events_url"])
    assert stream.status_code == 200
    events = [event for _, event in _sse_events(stream.text)]
    research = [event["status"] for event in events if event.get("stage") == "research"]
    assert research == ["started", "degraded" if missing_routes else "completed"]
    assert events[-1]["event"] == "completed"

    trip = await client.get(f"/api/v1/trips/{started.json()['trip_id']}")
    assert trip.status_code == 200
    sources = {source["name"]: source for source in trip.json()["data_sources"]}
    assert sources["tavily"]["reason"] == "quota_exhausted"
    assert sources["tavily"]["status"] == "degraded"
    assert sources["rag"]["reason"] == "timeout"
    assert sources["rag"]["status"] == "degraded"
    if missing_routes:
        assert sources["osrm"]["status"] == "degraded"


@pytest.mark.asyncio
async def test_saved_stream_hides_other_user_and_expired_conversation(
    client: AsyncClient,
    db_session: AsyncSession,
    valid_signup: dict[str, str],
) -> None:
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    started = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages?async=true",
        json={"content": "Private async plan"},
        headers=_csrf_headers(client),
    )
    events_url = started.json()["events_url"]

    await client.post("/api/v1/auth/logout", headers=_csrf_headers(client))
    second = {
        "name": "Second User",
        "email": "second-stream-user@example.com",
        "password": "A-strong-password-84",
        "confirm_password": "A-strong-password-84",
    }
    await _signup_login(client, second)
    assert (await client.get(events_url)).status_code == 404

    await db_session.execute(
        update(Conversation)
        .where(Conversation.id == UUID(conversation_id))
        .values(expires_at=utc_now() - timedelta(seconds=1))
    )
    await db_session.commit()
    await client.post("/api/v1/auth/logout", headers=_csrf_headers(client))
    await client.post(
        "/api/v1/auth/login",
        json={"email": valid_signup["email"], "password": valid_signup["password"]},
    )
    assert (await client.get(events_url)).status_code == 404


@pytest.mark.asyncio
async def test_temporary_async_stream_binding_full_trip_and_no_postgres(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    session_id = secrets.token_urlsafe(32)
    started = await client.post(
        "/api/v1/chat/temporary?async=true",
        json={"temp_session_id": session_id, "content": "Temporary async plan"},
    )
    assert started.status_code == 202
    body = started.json()
    token = body["temp_token"]
    assert token
    assert (
        await client.get(
            body["events_url"],
            params={"temp_session_id": session_id, "temp_token": secrets.token_urlsafe(32)},
        )
    ).status_code == 404

    stream = await client.get(
        body["events_url"],
        params={"temp_session_id": session_id, "temp_token": token},
    )
    assert stream.status_code == 200
    final = _sse_events(stream.text)[-1][1]
    assert final["event"] == "completed"
    assert final["trip"]["trip_id"] == body["trip_id"]
    assert await db_session.scalar(select(func.count(Conversation.id))) == 0
    assert await db_session.scalar(select(func.count(Message.id))) == 0
    assert await db_session.scalar(select(func.count(Trip.id))) == 0
    assert await db_session.scalar(select(func.count(Itinerary.id))) == 0


@pytest.mark.asyncio
async def test_temporary_greeting_keeps_the_previous_plan(
    app: FastAPI, client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.temporary_chat_service import TemporaryChatService

    service = TemporaryChatService(app.state.redis, settings, app.state.trip_planner)
    session_id = secrets.token_urlsafe(32)
    plan = await service.send_turn(
        temp_session_id=session_id, temp_token=None, content="Plan a trip",
    )
    planner_run = AsyncMock(side_effect=AssertionError("A check-in should not run the graph"))
    monkeypatch.setattr(app.state.trip_planner, "run", planner_run)
    await app.state.redis.set(PlanningAdmissionService.GLOBAL_KEY, settings.planning_max_concurrent)
    greeting = await client.post(
        "/api/v1/chat/temporary",
        json={"temp_session_id": session_id, "temp_token": plan.issued_token, "content": "how are you"},
    )
    assert greeting.status_code == 200
    reply = greeting.json()
    assert reply["assistant_message"].startswith("I'm doing well")
    assert reply["trip"]["assistant_reply"] == reply["assistant_message"]
    restored = await service.prepare_turn(
        temp_session_id=session_id, temp_token=plan.issued_token,
    )
    assert restored.previous_trip is not None
    assert restored.previous_trip.trip_id == plan.trip.trip_id
    planner_run.assert_not_awaited()


class TimeoutPlanner:
    async def run(self, **_kwargs: Any) -> Any:
        raise TripPlanningFailure(
            "Trip planning timed out",
            code="planning_timeout",
            public_message="Trip planning timed out. Please try again.",
        )


@pytest.mark.asyncio
async def test_async_timeout_publishes_safe_failed_event(
    app: FastAPI,
    client: AsyncClient,
    valid_signup: dict[str, str],
) -> None:
    app.state.trip_planner = TimeoutPlanner()
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)
    started = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages?async=true",
        json={"content": "PRIVATE TIMEOUT PROMPT"},
        headers=_csrf_headers(client),
    )

    events = _sse_events((await client.get(started.json()["events_url"])).text)
    assert events[-1][1] == {
        "event": "failed",
        "code": "planning_timeout",
        "message": "Trip planning timed out. Please try again.",
    }
    assert "PRIVATE TIMEOUT PROMPT" not in json.dumps(events)


@pytest.mark.asyncio
async def test_stream_emits_heartbeat_without_events(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "planning_stream_heartbeat_seconds": 1,
            "planning_stream_max_seconds": 5,
        }
    )
    redis = create_redis_client(configured)
    streams = PlanningStreamStore(redis, configured)
    trip_id = uuid4()
    session_id = secrets.token_urlsafe(32)
    token = secrets.token_urlsafe(32)
    await streams.create_temporary(
        trip_id=trip_id,
        temp_session_id=session_id,
        temp_token=token,
    )

    generator = streams.event_stream(trip_id, last_event_id=None)
    assert await anext(generator) == ": heartbeat\n\n"
    await generator.aclose()
    await redis.aclose()


class SlowResearchGraph:
    async def run(self, progress_callback: Any) -> None:
        await progress_callback("intent", "started")
        await progress_callback("intent", "completed")
        await progress_callback("research", "started")
        await asyncio.sleep(1.2)
        await progress_callback("research", "completed")


@pytest.mark.asyncio
async def test_slow_stage_outlives_socket_timeout_and_stream_completes(
    settings: Settings,
) -> None:
    configured = settings.model_copy(
        update={
            "redis_socket_timeout_seconds": 0.05,
            "planning_stream_heartbeat_seconds": 1,
            "planning_stream_max_seconds": 10,
        }
    )
    redis = create_redis_client(configured)
    streams = PlanningStreamStore(redis, configured)
    trip_id = uuid4()
    await streams.create_temporary(
        trip_id=trip_id,
        temp_session_id=secrets.token_urlsafe(32),
        temp_token=secrets.token_urlsafe(32),
    )
    graph = SlowResearchGraph()

    async def produce() -> None:
        await graph.run(
            lambda stage, status: streams.publish_progress(trip_id, stage, status)
        )
        await streams.publish_completed(trip_id)

    producer = asyncio.create_task(produce())
    chunks = [
        chunk
        async for chunk in streams.event_stream(trip_id, last_event_id=None)
    ]
    await producer
    await redis.aclose()

    events = _sse_events("".join(chunks))
    assert any(chunk == ": heartbeat\n\n" for chunk in chunks)
    assert any(
        event.get("stage") == "research" and event.get("status") == "completed"
        for _, event in events
    )
    assert events[-1][1] == {"event": "completed", "trip_id": str(trip_id)}


@pytest.mark.asyncio
async def test_stream_client_disconnect_mid_wait_closes_without_error_log(
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    configured = settings.model_copy(
        update={
            "redis_socket_timeout_seconds": 0.05,
            "planning_stream_heartbeat_seconds": 1,
            "planning_stream_max_seconds": 10,
        }
    )
    redis = create_redis_client(configured)
    streams = PlanningStreamStore(redis, configured)
    trip_id = uuid4()
    await streams.create_temporary(
        trip_id=trip_id,
        temp_session_id=secrets.token_urlsafe(32),
        temp_token=secrets.token_urlsafe(32),
    )

    generator = streams.event_stream(trip_id, last_event_id=None)
    with caplog.at_level(logging.WARNING):
        pending = asyncio.create_task(anext(generator))
        await asyncio.sleep(0.05)
        pending.cancel()
        with suppress(asyncio.CancelledError, StopAsyncIteration):
            await pending
        await generator.aclose()
    await redis.aclose()

    assert not any(
        record.getMessage() == "Planning stream Redis read failed"
        for record in caplog.records
    )


class RedisConnectionLoss:
    def __init__(self, redis: Any) -> None:
        self.redis = redis
        self.calls = 0

    async def xread(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        if self.calls == 1:
            return await self.redis.xread(*args, **kwargs)
        raise RedisConnectionError("simulated connection loss")


@pytest.mark.asyncio
async def test_redis_connection_loss_mid_stream_emits_failed_event(
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    configured = settings.model_copy(
        update={
            "redis_socket_timeout_seconds": 1,
            "planning_stream_heartbeat_seconds": 1,
            "planning_stream_max_seconds": 10,
        }
    )
    redis = create_redis_client(configured)
    trip_id = uuid4()
    streams = PlanningStreamStore(redis, configured)
    await streams.create_temporary(
        trip_id=trip_id,
        temp_session_id=secrets.token_urlsafe(32),
        temp_token=secrets.token_urlsafe(32),
    )
    await streams.publish_progress(trip_id, "intent", "started")
    broken_reader = RedisConnectionLoss(redis)
    broken_streams = PlanningStreamStore(
        redis,
        configured,
        blocking_redis=broken_reader,  # type: ignore[arg-type]
    )

    with caplog.at_level(logging.WARNING):
        chunks = [
            chunk
            async for chunk in broken_streams.event_stream(
                trip_id,
                last_event_id=None,
            )
        ]
    await redis.aclose()

    events = _sse_events("".join(chunks))
    assert events[0][1]["event"] == "progress"
    assert events[-1][1] == {
        "event": "failed",
        "code": "planning_stream_unavailable",
        "message": "Live planning updates became unavailable. Please fetch the trip again.",
    }
    assert broken_reader.calls == 4
    error_records = [
        record
        for record in caplog.records
        if record.getMessage() == "Planning stream Redis read failed"
    ]
    assert len(error_records) == 3
    assert all(record.error_type == "ConnectionError" for record in error_records)
    assert "simulated connection loss" not in caplog.text


@pytest.mark.asyncio
async def test_stale_stream_emits_safe_interrupted_failure(settings: Settings) -> None:
    configured = settings.model_copy(update={"planning_stream_max_seconds": 1})
    redis = create_redis_client(configured)
    streams = PlanningStreamStore(redis, configured)
    trip_id = uuid4()
    session_id = secrets.token_urlsafe(32)
    token = secrets.token_urlsafe(32)
    await streams.create_temporary(
        trip_id=trip_id,
        temp_session_id=session_id,
        temp_token=token,
    )
    await redis.hset(
        streams.metadata_key(trip_id),
        mapping={"created_at": (datetime.now(UTC) - timedelta(seconds=2)).isoformat()},
    )

    generator = streams.event_stream(trip_id, last_event_id=None)
    event = await anext(generator)
    await generator.aclose()
    await redis.aclose()

    parsed = _sse_events(event)
    assert parsed[-1][1] == {
        "event": "failed",
        "code": "planning_interrupted",
        "message": "Planning stopped before completion. Please start a new run.",
    }


@pytest.mark.asyncio
async def test_planning_hourly_daily_and_concurrency_limits(
    settings: Settings,
) -> None:
    configured = settings.model_copy(
        update={
            "planning_runs_per_hour": 1,
            "planning_runs_per_day": 1,
            "planning_max_concurrent": 1,
        }
    )
    redis = create_redis_client(configured)
    admission = PlanningAdmissionService(redis, configured)
    user_id = uuid4()
    first_chat, second_chat = uuid4(), uuid4()
    first = await admission.admit_saved(user_id, first_chat)
    with pytest.raises(AppError) as active_error:
        await admission.admit_saved(user_id, first_chat)
    assert active_error.value.status_code == 409

    with pytest.raises(AppError) as capacity_error:
        await admission.admit_temporary(
            client_ip="198.51.100.7",
            temp_session_id=secrets.token_urlsafe(32),
        )
    assert capacity_error.value.status_code == 429
    assert capacity_error.value.headers == {"Retry-After": "1"}
    await first.release()

    with pytest.raises(AppError) as quota_error:
        await admission.admit_saved(user_id, second_chat)
    assert quota_error.value.status_code == 429
    assert int(quota_error.value.headers["Retry-After"]) > 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_planning_counter_keys_never_contain_user_text(settings: Settings) -> None:
    redis = create_redis_client(settings)
    marker = "PRIVATE USER PROMPT NEVER IN COUNTERS"
    lease = await PlanningAdmissionService(redis, settings).admit_temporary(
        client_ip="203.0.113.9",
        temp_session_id=marker,
    )
    await lease.release()
    keys = [str(key) for key in await redis.keys("planning:*")]
    assert keys
    assert marker not in " ".join(keys)
    await redis.aclose()


class DenyGroqBudget(ExternalCallBudget):
    async def consume(self, service: Any) -> bool:
        assert service == "groq"
        return False


class NeverCalledCompletion:
    async def ainvoke(self, _input: Any) -> Any:
        raise AssertionError("Groq must not be called after budget exhaustion")


@pytest.mark.asyncio
async def test_groq_intent_budget_exhaustion_returns_safe_503(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
    valid_signup: dict[str, str],
) -> None:
    from app.agents.graph import LangGraphTripPlanner

    groq_settings = settings.model_copy(
        update={"groq_api_key": SecretStr("placeholder-test-key")}
    )
    app.state.trip_planner = LangGraphTripPlanner(
        groq_settings,
        intent_model=GroqIntentModel(
            groq_settings,
            client=NeverCalledCompletion(),
            call_budget=DenyGroqBudget(),
        ),
    )
    await _signup_login(client, valid_signup)
    conversation_id = await _conversation(client)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "private budget prompt"},
        headers=_csrf_headers(client),
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "planning_intent_budget_exhausted"
    assert response.json()["error"]["message"] == (
        "Trip planning capacity is unavailable right now. Please try later."
    )
    assert "private budget prompt" not in response.text
