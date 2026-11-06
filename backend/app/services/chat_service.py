from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import TripPlanner
from app.core.security import utc_now
from app.i18n.messages import message
from app.models.message import Message
from app.repositories.message_repository import MessageRepository
from app.schemas.trip import TripResponse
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
    language = response.language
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

    if (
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
    clean_reason = reason.rstrip(".?!").lower()
    return message(
        "assistant.summary",
        language,
        feasibility=feasibility,
        reason=clean_reason,
        cost_sentence=cost_sentence,
    )


def _format_inr(value: Decimal) -> str:
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


class ChatService:
    def __init__(self, db: AsyncSession, planner: TripPlanner | None = None) -> None:
        self.db = db
        self.planner = planner
        self.conversation_service = ConversationService(db)
        self.messages = MessageRepository(db)
        self.trips = TripService(db)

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
    ) -> list[Message]:
        await self.conversation_service.get_required(
            conversation_id=conversation_id,
            owner_id=owner_id,
        )
        return await self.messages.list_for_owned_active_conversation(
            conversation_id=conversation_id,
            owner_id=owner_id,
            now=utc_now(),
            limit=limit,
            offset=offset,
        )
