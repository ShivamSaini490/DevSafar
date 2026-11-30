from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import TripPlanner
from app.core.constants import DEFAULT_CONVERSATION_TITLE
from app.core.security import utc_now
from app.i18n.messages import message
from app.models.conversation import Conversation
from app.models.message import Message
from app.repositories.message_repository import MessageRepository
from app.schemas.message import MessageResponse
from app.schemas.trip import TripRequirements, TripResponse
from app.services.conversation_service import ConversationService
from app.services.trip_service import TripService


@dataclass(frozen=True, slots=True)
class SavedChatTurn:
    user_message: Message
    assistant_message: Message
    trip: TripResponse


@dataclass(frozen=True, slots=True)
class AsyncSavedTurn:
    user_message: Message
    previous_trip: TripResponse | None


def summarize_trip(response: TripResponse) -> str:
    if response.assistant_reply:
        return response.assistant_reply
    language = response.language
    if response.status == "needs_clarification":
        questions = [item.message for item in response.notices if item.severity == "blocking"]
        if questions:
            return " ".join(questions)
    if (
        response.status == "completed"
        and response.requirements.budget is not None
        and response.response_focus is not None
        and response.response_focus.kind == "budget"
        and any(row.budget_fit is not None for row in response.mode_comparison)
    ):
        return _summarize_budget(response, response.requirements.budget)
    feasibility = message(
        "assistant.feasibility.yes"
        if response.feasible is True
        else "assistant.feasibility.no"
        if response.feasible is False
        else "assistant.feasibility.unknown",
        language,
    )
    if response.status == "needs_clarification":
        reason = message("assistant.reason.clarification", language)
    elif response.feasible is False:
        reason = (
            next(
                (item.message for item in response.notices if item.severity == "blocking"),
                message("assistant.reason.blocked", language),
            )
        )
    elif response.feasible is None:
        reason = next(
            (
                item.message
                for item in response.notices
                if item.code in {"no_return_deadline", "rough_estimate"}
            ),
            message("assistant.reason.incomplete", language),
        )
    else:
        reason = message("assistant.reason.verified", language)

    if "Transport" in response.budget.unknown_categories and (
        response.requirements.preferred_modes or response.requirements.budget is not None
    ):
        cost_sentence = message("assistant.cost.unavailable", language)
    elif (
        response.budget.estimated_total_min is not None
        and response.budget.estimated_total_max is not None
    ):
        estimate_range = (
            f"INR {_format_inr(response.budget.estimated_total_min)}-"
            f"{_format_inr(response.budget.estimated_total_max)}"
        )
        if response.requirements.budget is None:
            cost_sentence = message(
                "assistant.cost.suggested_range",
                language,
                estimate_range=estimate_range,
            )
        else:
            cost_sentence = message(
                "assistant.cost.range_with_budget",
                language,
                estimate_range=estimate_range,
                budget=_format_inr(response.requirements.budget),
            )
            cap = response.requirements.budget
            budget_key = (
                "assistant.cost.budget_over" if response.budget.estimated_total_min > cap
                else "assistant.cost.budget_range" if response.budget.estimated_total_max > cap
                else "assistant.cost.budget_fit" if not response.budget.unknown_categories else None
            )
            if budget_key is not None:
                cost_sentence = f"{cost_sentence.rstrip('.')} ({message(budget_key, language)})."
    else:
        known_cost = _format_inr(response.budget.known_subtotal)
        if response.budget.known_subtotal == 0 and response.budget.unknown_categories:
            cost_sentence = message("assistant.cost.unavailable", language)
        elif response.requirements.budget is None:
            cost_sentence = message(
                "assistant.cost.known_no_budget",
                language,
                known_cost=known_cost,
            )
        else:
            cost_sentence = message(
                "assistant.cost.known_with_budget",
                language,
                known_cost=known_cost,
                budget=_format_inr(response.requirements.budget),
            )
    requirements = response.requirements
    requested_modes = requirements.preferred_modes
    selected = next((row.mode for row in response.mode_comparison if row.recommended), None)
    focus_modes = requested_modes or ([selected] if selected and requirements.budget is not None else [])
    mode_label = " / ".join("By road" if mode == "road" else mode.title() for mode in focus_modes)
    if (
        response.status == "completed"
        and response.trip_type == "one_way"
        and requirements.origin
        and requirements.destinations
        and requirements.start_date
    ):
        return message(
            "assistant.one_way_mode" if mode_label else "assistant.one_way",
            language,
            mode=mode_label,
            origin=requirements.origin,
            destination=" → ".join(requirements.destinations),
            date=requirements.start_date.strftime("%d %b %Y"),
            cost_sentence=cost_sentence,
        )
    clean_reason = reason.rstrip(".?!").lower()
    summary = message(
        "assistant.summary",
        language,
        feasibility=feasibility,
        reason=clean_reason,
        cost_sentence=cost_sentence,
    )
    return (
        message("assistant.mode_focus", language, mode=mode_label, summary=summary)
        if requested_modes and mode_label else summary
    )


def _summarize_budget(response: TripResponse, cap: Decimal) -> str:
    eligible = [
        row.budget_fit for row in response.mode_comparison
        if row.budget_fit is not None and row.meets_deadline_estimate is not False
    ]
    if any(fit.trip == "within_budget" for fit in eligible):
        outcome = "fit"
    elif any(fit.trip == "possibly_within_budget" for fit in eligible):
        outcome = "possible"
    elif any(fit.transport == "within_budget" for fit in eligible):
        outcome = "transport_only"
    else:
        outcome = "check_options"
    return message(f"assistant.budget_compare.{outcome}", response.language, budget=_format_inr(cap))


def _format_inr(value: Decimal) -> str:
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _search_title(requirements: TripRequirements) -> str | None:
    def place_label(place: str) -> str:
        cleaned = " ".join(place.split())
        if not any(character.isalpha() for character in cleaned):
            return ""
        return cleaned.title() if cleaned.islower() else cleaned

    destinations = [place_label(item) for item in requirements.destinations]
    route = " → ".join(item for item in destinations if item)
    if not route:
        return None
    origin = place_label(requirements.origin or "")
    title = f"{origin} → {route}" if origin else f"Trip to {route}"
    return title if len(title) <= 80 else f"{title[:79].rstrip()}…"


class ChatService:
    def __init__(self, db: AsyncSession, planner: TripPlanner | None = None) -> None:
        self.db = db
        self.planner = planner
        self.conversation_service = ConversationService(db)
        self.messages = MessageRepository(db)
        self.trips = TripService(db)

    async def _set_first_search_title(
        self, conversation: Conversation, trip: TripResponse
    ) -> None:
        if conversation.title != DEFAULT_CONVERSATION_TITLE:
            return
        first_search = await self.trips.first_search_requirements(conversation.id)
        title = _search_title(first_search) if first_search is not None else None
        if title is None and trip.assistant_reply is None and trip.status != "failed":
            title = _search_title(trip.requirements)
        if title:
            conversation.title = title

    async def append_turn(
        self, *, conversation_id: UUID, owner_id: UUID, content: str
    ) -> SavedChatTurn:
        if self.planner is None:
            raise RuntimeError("Trip planner is required to append a chat turn")
        await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
        )
        previous_trip = await self.trips.latest_response(conversation_id)
        await self.db.rollback()
        trip = await self.planner.run(
            conversation_id=conversation_id,
            user_prompt=content,
            previous_trip=previous_trip,
            chat_mode="saved",
        )
        conversation = await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
            for_update=True,
        )
        user_message = await self.messages.create(
            conversation_id=conversation.id,
            role="user",
            content=content,
            created_at=utc_now(),
        )
        assistant_message = await self.messages.create(
            conversation_id=conversation.id,
            role="assistant",
            content=summarize_trip(trip),
            created_at=utc_now(),
        )
        await self._set_first_search_title(conversation, trip)
        await self.trips.persist(conversation_id=conversation.id, response=trip)
        await self.db.commit()
        await self.db.refresh(user_message)
        await self.db.refresh(assistant_message)
        return SavedChatTurn(user_message, assistant_message, trip)

    async def begin_async_turn(
        self,
        *,
        conversation_id: UUID,
        owner_id: UUID,
        content: str,
    ) -> AsyncSavedTurn:
        await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
        )
        previous_trip = await self.trips.latest_response(conversation_id)
        await self.db.rollback()
        conversation = await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
            for_update=True,
        )
        user_message = await self.messages.create(
            conversation_id=conversation.id,
            role="user",
            content=content,
            created_at=utc_now(),
        )
        await self.db.commit()
        await self.db.refresh(user_message)
        return AsyncSavedTurn(user_message=user_message, previous_trip=previous_trip)

    async def complete_async_turn(
        self,
        *,
        conversation_id: UUID,
        owner_id: UUID,
        trip: TripResponse,
    ) -> Message:
        conversation = await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
            for_update=True,
        )
        assistant_message = await self.messages.create(
            conversation_id=conversation.id,
            role="assistant",
            content=summarize_trip(trip),
            created_at=utc_now(),
        )
        await self._set_first_search_title(conversation, trip)
        await self.trips.persist(conversation_id=conversation.id, response=trip)
        await self.db.commit()
        await self.db.refresh(assistant_message)
        return assistant_message

    async def list_messages(
        self,
        *,
        conversation_id: UUID,
        owner_id: UUID,
        limit: int,
        offset: int,
    ) -> list[MessageResponse]:
        await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
        )
        rows = await self.messages.list_for_owned_active_conversation(
            conversation_id=conversation_id,
            owner_id=owner_id,
            now=utc_now(),
            limit=limit,
            offset=offset,
        )
        messages = []
        for row, payload in rows:
            reply = MessageResponse.model_validate(row)
            if payload is not None:
                try:
                    trip = TripResponse.model_validate(payload)
                except ValidationError:
                    # A legacy payload that cannot be read should not hide chat text.
                    pass
                else:
                    reply = reply.model_copy(update={"trip": trip, "language": trip.language})
            messages.append(reply)
        return messages
