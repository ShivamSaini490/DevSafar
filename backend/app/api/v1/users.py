from typing import Annotated, cast

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import (
    AuthContext,
    get_auth_context,
    get_db_session,
    get_redis_client,
    get_request_settings,
    require_csrf,
)
from app.schemas.user import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    EmailChangeRequest,
    EmailChangeVerifyRequest,
    MessageResponse,
    UserResponse,
    UserUpdateRequest,
    VerifyPasswordRequest,
)
from app.services.email_change_service import EmailChangeService
from app.services.email_service import (
    EmailSender,
    build_email_sender,
    send_email_change_otp_safely,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
async def me(context: Annotated[AuthContext, Depends(get_auth_context)]) -> UserResponse:
    return UserResponse.model_validate(context.user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    payload: UserUpdateRequest,
    context: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> UserResponse:
    user = await UserService(db).update(context.user, name=payload.name)
    return UserResponse.model_validate(user)


def _email_sender(request: Request, settings: Settings) -> EmailSender:
    configured = getattr(request.app.state, "email_sender", None)
    return cast(EmailSender, configured) if configured is not None else build_email_sender(settings)


@router.post("/me/email-change/request", response_model=MessageResponse)
async def request_email_change(
    payload: EmailChangeRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_redis_client)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> MessageResponse:
    delivery = await EmailChangeService(db, redis, settings).request(
        context.user,
        new_email=payload.new_email,
        current_password=payload.current_password,
    )
    background_tasks.add_task(
        send_email_change_otp_safely,
        _email_sender(request, settings),
        recipient=delivery.recipient,
        code=delivery.code,
        expires_at=delivery.expires_at,
        request_id=getattr(request.state, "request_id", "unavailable"),
        settings=settings,
    )
    return MessageResponse(message="Verification code sent to the new email address.")


@router.post("/me/email-change/verify", response_model=UserResponse)
async def verify_email_change(
    payload: EmailChangeVerifyRequest,
    context: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[Redis, Depends(get_redis_client)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> UserResponse:
    user = await EmailChangeService(db, redis, settings).verify(
        context.user, new_email=payload.new_email, code=payload.code
    )
    return UserResponse.model_validate(user)


@router.post("/me/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    context: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> MessageResponse:
    await UserService(db).change_password(
        context.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    response.delete_cookie(settings.access_token_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return MessageResponse(message="Password changed. Please log in again.")


@router.post("/me/verify-password", response_model=MessageResponse)
async def verify_password(
    payload: VerifyPasswordRequest,
    context: Annotated[AuthContext, Depends(require_csrf)],
) -> MessageResponse:
    UserService.verify_current_password(
        context.user, current_password=payload.current_password
    )
    return MessageResponse(message="Current password verified.")


@router.delete("/me", response_model=MessageResponse)
async def delete_me(
    payload: DeleteAccountRequest,
    response: Response,
    context: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> MessageResponse:
    await UserService(db).delete_account(context.user, password=payload.password)
    response.delete_cookie(settings.access_token_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return MessageResponse(message="Account deleted.")
