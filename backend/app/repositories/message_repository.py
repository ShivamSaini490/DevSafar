
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.message import Message
from app.models.trip import Trip


class MessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        conversation_id: UUID,
        role: str,
        content: str,
        created_at: datetime,
        pending_lookup: dict[str, Any] | None = None,
        lookup_response: dict[str, Any] | None = None,
    ) -> Message:
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            created_at=created_at,
            pending_lookup=pending_lookup,
            lookup_response=lookup_response,
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def latest_assistant_lookup(self, conversation_id: UUID) -> dict[str, Any] | None:
        return await self.session.scalar(
            select(Message.pending_lookup)
            .where(Message.conversation_id == conversation_id, Message.role == "assistant")
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )

    async def list_for_owned_active_conversation(
        self,
        *,
        conversation_id: UUID,
        owner_id: UUID,
        now: datetime,
        limit: int,
        offset: int,
    ) -> list[tuple[Message, dict[str, Any] | None]]:
        # Both saved turn writers insert the assistant reply and then its trip under the
        # conversation lock. Plain chat replies have no trip in their time window.
        assistant_windows = (
            select(
                Message.id.label("message_id"),
                func.lead(Message.created_at)
                .over(order_by=(Message.created_at, Message.id))
                .label("next_reply_at"),
            )
            .where(Message.conversation_id == conversation_id, Message.role == "assistant")
            .subquery()
        )
        saved_trip = (
            select(Trip.response_json)
            .where(
                assistant_windows.c.message_id.is_not(None),
                Trip.conversation_id == Message.conversation_id,
                Trip.created_at >= Message.created_at,
                or_(
                    assistant_windows.c.next_reply_at.is_(None),
                    Trip.created_at < assistant_windows.c.next_reply_at,
                ),
            )
            .order_by(Trip.created_at, Trip.id)
            .limit(1)
            .correlate(Message, assistant_windows)
            .lateral()
        )
        statement = (
            select(Message, saved_trip.c.response_json)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .outerjoin(assistant_windows, assistant_windows.c.message_id == Message.id)
            .outerjoin(saved_trip, true())
            .where(
                Message.conversation_id == conversation_id,
                Conversation.owner_id == owner_id,
                Conversation.expires_at > now,
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
            .limit(limit)
            .offset(offset)
        )
        return [(row, payload) for row, payload in await self.session.execute(statement)]
