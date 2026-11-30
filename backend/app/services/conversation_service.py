
import hashlib
from uuid import UUID

from pydantic import ValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_CONVERSATION_TITLE, SAVED_CONVERSATION_TTL
from app.core.exceptions import AppError
from app.core.security import utc_now
from app.models.conversation import Conversation
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.conversation import ConversationResponse
from app.schemas.trip import TripRequirements


def _planning_stream_keys(trip_id: UUID) -> tuple[str, str]:
    digest = hashlib.sha256(str(trip_id).encode()).hexdigest()
    return f"planning:stream:{digest}", f"planning:metadata:{digest}"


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


class ConversationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.conversations = ConversationRepository(db)

    async def create(self, *, owner_id: UUID, title: str) -> Conversation:
        created_at = utc_now()
        conversation = await self.conversations.create(
            owner_id=owner_id,
            title=title,
            created_at=created_at,
            expires_at=created_at + SAVED_CONVERSATION_TTL,
        )
        await self.db.commit()
        await self.db.refresh(conversation)
        return conversation

    async def list_active(
        self, *, owner_id: UUID, limit: int, offset: int
    ) -> list[ConversationResponse]:
        conversations = await self.conversations.list_active(
            owner_id=owner_id,
            now=utc_now(),
            limit=limit,
            offset=offset,
        )
        return await self._with_search_titles(conversations)

    async def get_details(self, *, conversation_id: UUID, owner_id: UUID) -> ConversationResponse:
        conversation = await self.get_required(conversation_id=conversation_id, owner_id=owner_id)
        return (await self._with_search_titles([conversation]))[0]

    async def _search_titles(self, conversations: list[Conversation]) -> dict[UUID, str]:
        candidates = [item.id for item in conversations if item.title == DEFAULT_CONVERSATION_TITLE]
        searches = await self.conversations.first_searches(candidates)
        titles: dict[UUID, str] = {}
        for conversation_id, payload in searches.items():
            try:
                title = _search_title(TripRequirements.model_validate(payload))
            except ValidationError:
                continue
            if title:
                titles[conversation_id] = title
        return titles

    async def _with_search_titles(self, conversations: list[Conversation]) -> list[ConversationResponse]:
        # Resolve old default titles for display without writing during an API read.
        titles = await self._search_titles(conversations)
        return [
            ConversationResponse.model_validate(item).model_copy(
                update={"title": titles.get(item.id, item.title)}
            )
            for item in conversations
        ]

    async def set_first_search_title(self, conversation: Conversation) -> None:
        titles = await self._search_titles([conversation])
        if conversation.id in titles:
            conversation.title = titles[conversation.id]

    async def get_required(
        self, *, conversation_id: UUID, owner_id: UUID, for_update: bool = False
    ) -> Conversation:
        conversation = await self.conversations.get_active(
            conversation_id=conversation_id,
            owner_id=owner_id,
            now=utc_now(),
            for_update=for_update,
        )
        if conversation is None:
            raise AppError(404, "conversation_not_found", "Conversation not found.")
        return conversation

    async def rename(
        self, *, conversation_id: UUID, owner_id: UUID, title: str
    ) -> Conversation:
        conversation = await self.get_required(
            conversation_id=conversation_id, owner_id=owner_id, for_update=True
        )
        conversation.title = title
        await self.db.commit()
        await self.db.refresh(conversation)
        return conversation

    async def delete(self, *, conversation_id: UUID, owner_id: UUID) -> None:
        conversation = await self.get_required(
            conversation_id=conversation_id, owner_id=owner_id, for_update=True
        )
        await self.conversations.delete(conversation)
        await self.db.commit()

    async def delete_all(self, *, owner_id: UUID, redis: Redis) -> None:
        conversation_ids, trip_ids = await self.conversations.list_ids_for_owner(owner_id)
        if not conversation_ids:
            return
        await self.conversations.delete_all_for_owner(owner_id)
        await self.db.commit()
        keys = [
            key
            for trip_id in trip_ids
            for key in _planning_stream_keys(trip_id)
        ]
        if keys:
            await redis.delete(*keys)
