import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Literal, TypedDict, cast

from redis.asyncio import Redis

from app.agents.graph import TripPlanner
from app.agents.nodes.intent_node import build_social_reply
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limiter import RateLimitRule, enforce_rate_limit
from app.core.tracing import temporary_chat_tracing_enabled
from app.schemas.trip import FocusedLookup, TripResponse
from app.services.chat_service import summarize_trip

TEMPORARY_CHAT_KEY_PREFIX = "devsafar:temp-chat:v1"


class TemporaryMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class TemporaryChatTurn:
    assistant_message: str
    issued_token: str | None
    context_message_count: int
    trip: TripResponse


@dataclass(frozen=True, slots=True)
class PreparedTemporaryTurn:
    token: str
    issued_token: str | None
    messages: list[TemporaryMessage]
    previous_trip: TripResponse | None
    pending_lookup: FocusedLookup | None


class TemporaryChatService:
    def __init__(self, redis: Redis, settings: Settings, planner: TripPlanner) -> None:
        self.redis = redis
        self.settings = settings
        self.planner = planner

    async def enforce_limits(self, *, client_ip: str, temp_session_id: str) -> None:
        window = self.settings.temporary_chat_rate_limit_window_seconds
        await enforce_rate_limit(
            self.redis,
            rule=RateLimitRule(
                "temporary-chat-ip",
                self.settings.temporary_chat_rate_limit_per_ip,
                window,
            ),
            identity=client_ip,
            settings=self.settings,
        )
        await enforce_rate_limit(
            self.redis,
            rule=RateLimitRule(
                "temporary-chat-session",
                self.settings.temporary_chat_rate_limit_per_session,
                window,
            ),
            identity=temp_session_id,
            settings=self.settings,
        )

    async def send_turn(
        self,
        *,
        temp_session_id: str,
        temp_token: str | None,
        content: str,
    ) -> TemporaryChatTurn:
        prepared = await self.prepare_turn(
            temp_session_id=temp_session_id,
            temp_token=temp_token,
        )

        return await self.run_prepared(
            temp_session_id=temp_session_id,
            content=content,
            prepared=prepared,
        )

    async def run_prepared(
        self,
        *,
        temp_session_id: str,
        content: str,
        prepared: PreparedTemporaryTurn,
    ) -> TemporaryChatTurn:
        trip = build_social_reply(
            content,
            previous_trip=prepared.previous_trip,
            pending_lookup=prepared.pending_lookup,
        )
        if trip is None:
            temporary_chat_tracing_enabled(self.settings)
            trip = await self.planner.run(
                conversation_id=None,
                user_prompt=content,
                previous_trip=prepared.previous_trip,
                chat_mode="temporary",
                pending_lookup=prepared.pending_lookup,
            )
        return await self.complete_turn(
            temp_session_id=temp_session_id,
            content=content,
            prepared=prepared,
            trip=trip,
        )

    async def prepare_turn(
        self,
        *,
        temp_session_id: str,
        temp_token: str | None,
    ) -> PreparedTemporaryTurn:
        issued_token: str | None = None
        if temp_token is None:
            temp_token = secrets.token_urlsafe(32)
            issued_token = temp_token
            messages: list[TemporaryMessage] = []
            previous_trip: TripResponse | None = None
            pending_lookup: FocusedLookup | None = None
        else:
            raw_context = await self.redis.get(self._context_key(temp_session_id, temp_token))
            if raw_context is None:
                raise AppError(404, "temporary_chat_not_found", "Temporary chat not found.")
            messages, previous_trip, pending_lookup = self._decode_context(cast(str, raw_context))
        return PreparedTemporaryTurn(
            token=temp_token,
            issued_token=issued_token,
            messages=messages,
            previous_trip=previous_trip,
            pending_lookup=pending_lookup,
        )

    async def complete_turn(
        self,
        *,
        temp_session_id: str,
        content: str,
        prepared: PreparedTemporaryTurn,
        trip: TripResponse,
    ) -> TemporaryChatTurn:
        assistant_summary = summarize_trip(trip)

        messages = list(prepared.messages)
        messages.extend(
            (
                TemporaryMessage(role="user", content=content),
                TemporaryMessage(role="assistant", content=assistant_summary),
            )
        )
        previous_trip = prepared.previous_trip if trip.assistant_reply is not None else trip
        messages = self._bounded_messages(messages, previous_trip, trip.pending_lookup)
        serialized = self._serialize_context(messages, previous_trip, trip.pending_lookup)
        await self.redis.set(
            self._context_key(temp_session_id, prepared.token),
            serialized,
            ex=self.settings.temporary_chat_ttl_seconds,
        )
        return TemporaryChatTurn(
            assistant_message=assistant_summary,
            issued_token=prepared.issued_token,
            context_message_count=len(messages),
            trip=trip,
        )

    def _context_key(self, temp_session_id: str, temp_token: str) -> str:
        payload = f"{temp_session_id}:{temp_token}".encode()
        digest = hmac.new(self.settings.auth_secret.encode(), payload, hashlib.sha256).hexdigest()
        return f"{TEMPORARY_CHAT_KEY_PREFIX}:{digest}"

    def _bounded_messages(
        self, messages: list[TemporaryMessage], trip: TripResponse | None,
        pending_lookup: FocusedLookup | None,
    ) -> list[TemporaryMessage]:
        bounded = messages[-self.settings.temporary_chat_max_messages :]
        if bounded and bounded[0]["role"] == "assistant":
            bounded = bounded[1:]
        while len(bounded) > 2 and len(self._serialize_context(bounded, trip, pending_lookup).encode()) > (
            self.settings.temporary_chat_max_bytes
        ):
            bounded = bounded[2:]
        if len(self._serialize_context(bounded, trip, pending_lookup).encode()) > (
            self.settings.temporary_chat_max_bytes
        ):
            raise AppError(413, "temporary_chat_context_too_large", "Message is too large.")
        return bounded

    @staticmethod
    def _serialize_context(
        messages: list[TemporaryMessage], trip: TripResponse | None,
        pending_lookup: FocusedLookup | None,
    ) -> str:
        # Alternatives are rebuilt from the route and do not need to consume tab context.
        previous = (
            trip.model_dump(mode="json", exclude={"connecting_routes"})
            if trip is not None else None
        )
        context = {"messages": messages, "previous_trip": previous}
        if pending_lookup is not None:
            context["pending_lookup"] = pending_lookup.model_dump(mode="json")
        return json.dumps(context, separators=(",", ":"), ensure_ascii=False)

    @staticmethod
    def _decode_context(
        raw_context: str,
    ) -> tuple[list[TemporaryMessage], TripResponse | None, FocusedLookup | None]:
        try:
            decoded = json.loads(raw_context)
            messages = decoded["messages"]
            if not isinstance(messages, list):
                raise TypeError
            previous = decoded.get("previous_trip")
            trip = TripResponse.model_validate(previous) if previous is not None else None
            lookup = decoded.get("pending_lookup")
            pending = FocusedLookup.model_validate(lookup) if lookup is not None else None
            return cast(list[TemporaryMessage], messages), trip, pending
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise AppError(404, "temporary_chat_not_found", "Temporary chat not found.") from exc
