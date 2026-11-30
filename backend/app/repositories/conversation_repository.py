
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.message import Message
from app.models.trip import Trip


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        owner_id: UUID,
        title: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> Conversation:
        conversation = Conversation(
            owner_id=owner_id,
            title=title,
            created_at=created_at,
            expires_at=expires_at,
        )
        self.session.add(conversation)
        await self.session.flush()
        return conversation

    async def list_active(
        self,
        *,
        owner_id: UUID,
        now: datetime,
        limit: int,
        offset: int,
    ) -> list[Conversation]:
        statement = (
            select(Conversation)
            .where(
                Conversation.owner_id == owner_id,
                Conversation.expires_at > now,
            )
            .order_by(Conversation.created_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.scalars(statement)).all())

    async def get_active(
        self,
        *,
        conversation_id: UUID,
        owner_id: UUID,
        now: datetime,
        for_update: bool = False,
    ) -> Conversation | None:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == owner_id,
            Conversation.expires_at > now,
        )
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement)

    async def first_searches(self, conversation_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        if not conversation_ids:
            return {}

        lookup_requirements = Message.lookup_response["requirements"]
        searches = union_all(
            select(Trip.conversation_id, Trip.id, Trip.created_at, Trip.requirements).where(
                Trip.conversation_id.in_(conversation_ids),
                Trip.status.in_(("completed", "needs_clarification")),
                Trip.requirements["destinations"][0].astext.is_not(None),
            ),
            select(
                Message.conversation_id, Message.id, Message.created_at,
                lookup_requirements.label("requirements"),
            ).where(
                Message.conversation_id.in_(conversation_ids),
                Message.role == "assistant",
                lookup_requirements["destinations"][0].astext.is_not(None),
            ),
        ).subquery()
        ranked = select(
            searches.c.conversation_id,
            searches.c.requirements,
            func.row_number().over(
                partition_by=searches.c.conversation_id,
                order_by=(searches.c.created_at, searches.c.id),
            ).label("search_order"),
        ).subquery()
        result = await self.session.execute(
            select(ranked.c.conversation_id, ranked.c.requirements).where(ranked.c.search_order == 1)
        )
        return {conversation_id: requirements for conversation_id, requirements in result}

    async def delete(self, conversation: Conversation) -> None:
        await self.session.delete(conversation)

    async def list_ids_for_owner(self, owner_id: UUID) -> tuple[list[UUID], list[UUID]]:
        conversation_ids = list(
            (
                await self.session.scalars(
                    select(Conversation.id).where(Conversation.owner_id == owner_id)
                )
            ).all()
        )
        if not conversation_ids:
            return [], []
        trip_ids = list(
            (
                await self.session.scalars(
                    select(Trip.id).where(Trip.conversation_id.in_(conversation_ids))
                )
            ).all()
        )
        return conversation_ids, trip_ids

    async def delete_all_for_owner(self, owner_id: UUID) -> None:
        await self.session.execute(delete(Conversation).where(Conversation.owner_id == owner_id))
