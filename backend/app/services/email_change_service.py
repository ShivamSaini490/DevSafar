import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import generate_otp_code, keyed_hash, utc_now, verify_password
from app.models.user import User
from app.repositories.user_repository import UserRepository


@dataclass(frozen=True, slots=True)
class EmailChangeDelivery:
    recipient: str
    code: str
    expires_at: datetime


class EmailChangeService:
    def __init__(self, db: AsyncSession, redis: Redis, settings: Settings) -> None:
        self.db = db
        self.redis = redis
        self.settings = settings
        self.users = UserRepository(db)

    @staticmethod
    def _key(user_id: UUID) -> str:
        return f"email-change:{user_id}"

    async def request(
        self, user: User, *, new_email: str, current_password: str
    ) -> EmailChangeDelivery:
        if not verify_password(current_password, user.password_hash):
            raise AppError(400, "invalid_password", "Current password is incorrect.")
        if new_email == user.email:
            raise AppError(400, "email_unchanged", "Enter a different email address.")
        if await self.users.get_by_email(new_email) is not None:
            raise AppError(409, "email_already_registered", "Email is already registered.")

        key = self._key(user.id)
        current = await self.redis.hgetall(key)
        now = utc_now()
        if current and float(current.get("resend_available_at", "0")) > now.timestamp():
            raise AppError(429, "otp_resend_cooldown", "Wait before requesting another code.")

        code = generate_otp_code()
        expires_at = now + timedelta(minutes=self.settings.otp_expiry_minutes)
        await self.redis.hset(
            key,
            mapping={
                "new_email": new_email,
                "otp_hash": keyed_hash(code, self.settings, purpose="email-change-otp"),
                "attempts": "0",
                "resend_available_at": str(
                    (now + timedelta(seconds=self.settings.otp_resend_cooldown_seconds)).timestamp()
                ),
            },
        )
        await self.redis.expire(key, self.settings.otp_expiry_minutes * 60)
        return EmailChangeDelivery(new_email, code, expires_at)

    async def verify(self, user: User, *, new_email: str, code: str) -> User:
        key = self._key(user.id)
        record = await self.redis.hgetall(key)
        supplied_hash = keyed_hash(code, self.settings, purpose="email-change-otp")
        stored_hash = cast(str, record.get("otp_hash", ""))
        valid = bool(
            record
            and record.get("new_email") == new_email
            and int(record.get("attempts", "0")) < self.settings.otp_max_attempts
            and hmac.compare_digest(stored_hash, supplied_hash)
        )
        if not valid:
            if record:
                attempts = await self.redis.hincrby(key, "attempts", 1)
                if attempts >= self.settings.otp_max_attempts:
                    await self.redis.delete(key)
            raise AppError(400, "invalid_otp", "The code is invalid or expired.")

        existing = await self.users.get_by_email(new_email)
        if existing is not None and existing.id != user.id:
            await self.redis.delete(key)
            raise AppError(409, "email_already_registered", "Email is already registered.")
        user.email = new_email
        try:
            await self.db.commit()
            await self.db.refresh(user)
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                409, "email_already_registered", "Email is already registered."
            ) from exc
        await self.redis.delete(key)
        return user
