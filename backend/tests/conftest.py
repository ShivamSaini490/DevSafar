import os
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command

os.environ["ENVIRONMENT"] = "test"

from app.core.config import Settings, get_settings  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402
from app.schemas.trip import TripRequirements, TripResponse  # noqa: E402
from app.utils.datetime_utils import INDIA_TIME_ZONE  # noqa: E402

SETTINGS_ENVIRONMENT_VARIABLES = frozenset(
    field_name.upper() for field_name in Settings.model_fields
)
LIVE_INTEGRATION_ENVIRONMENT_VARIABLES = frozenset(
    {
        "GROQ_API_KEY",
        "GOOGLE_SERP_API_KEY",
        "QDRANT_API_KEY",
        "QDRANT_URL",
        "TAVILY_API_KEY",
        "RAIL_RADAR_API_KEY",
        "APIFY_API_KEY",
        "WEATHER_API_KEY",
    }
)


def clear_settings_environment(
    monkeypatch: pytest.MonkeyPatch,
    *,
    preserve: frozenset[str] = frozenset(),
) -> None:
    """Remove Settings inputs while leaving pytest control variables untouched."""
    for variable in SETTINGS_ENVIRONMENT_VARIABLES - preserve:
        monkeypatch.delenv(variable, raising=False)


@pytest.fixture(autouse=True)
def isolate_settings_environment(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    preserve = (
        LIVE_INTEGRATION_ENVIRONMENT_VARIABLES
        if request.node.get_closest_marker("live") is not None
        else frozenset()
    )
    clear_settings_environment(monkeypatch, preserve=preserve)
    database_url = make_url(_test_database_url())
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("POSTGRES_HOST", database_url.host or "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", str(database_url.port or 5432))
    monkeypatch.setenv("POSTGRES_DB", database_url.database or "devsafar_test")
    monkeypatch.setenv("POSTGRES_USER", database_url.username or "devsafar")
    monkeypatch.setenv("POSTGRES_PASSWORD", database_url.password or "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeIntentModel:
    def __init__(self) -> None:
        self.calls: list[tuple[str, TripResponse | None]] = []

    async def extract_requirements(
        self, *, user_prompt: str, previous_trip: TripResponse | None
    ) -> TripRequirements:
        self.calls.append((user_prompt, previous_trip))
        lowered = user_prompt.casefold()
        if "missing critical" in lowered:
            return TripRequirements(
                origin=None,
                destinations=[],
                start_date=None,
                end_date=None,
                ambiguities=["Origin, destinations, and dates are missing."],
            )
        if previous_trip is not None and "budget kam" in lowered:
            return previous_trip.requirements.model_copy(
                deep=True, update={"budget": Decimal("5000")}
            )
        requirements = TripRequirements(
            origin="Hyderabad",
            destinations=["Pondicherry", "Rameshwaram", "Hyderabad"],
            start_date=date(2026, 10, 30),
            end_date=date(2026, 11, 1),
            travelers=1,
            budget=Decimal("15000"),
            return_deadline=datetime(
                2026, 11, 2, 10, 0, tzinfo=INDIA_TIME_ZONE
            ),
            preferences=[],
            ambiguities=[],
        )
        if "deadline miss" in lowered:
            requirements.return_deadline = datetime(
                2026, 10, 30, 6, 30, tzinfo=INDIA_TIME_ZONE
            )
        if "impossible budget" in lowered:
            requirements.budget = Decimal("100")
        return requirements


class FakeEmailSender:
    def __init__(self) -> None:
        self.welcome_messages: list[tuple[str, str, datetime]] = []
        self.messages: list[tuple[str, str, datetime]] = []
        self.email_change_messages: list[tuple[str, str, datetime]] = []

    async def send_welcome_email(self, *, recipient: str, name: str, created_at: datetime) -> None:
        self.welcome_messages.append((recipient, name, created_at))

    async def send_password_reset_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        self.messages.append((recipient, code, expires_at))

    async def send_email_change_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        self.email_change_messages.append((recipient, code, expires_at))

    def latest_code(self, recipient: str) -> str:
        return next(code for email, code, _ in reversed(self.messages) if email == recipient)

    def latest_email_change_code(self, recipient: str) -> str:
        return next(
            code
            for email, code, _ in reversed(self.email_change_messages)
            if email == recipient
        )


def _test_database_url() -> str:
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        raise pytest.UsageError(
            "TEST_DATABASE_URL must be exported and must target the devsafar_test database."
        )
    url = make_url(value)
    if url.database != "devsafar_test":
        raise pytest.UsageError("TEST_DATABASE_URL must target the devsafar_test database.")
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
    if url.drivername != "postgresql+asyncpg":
        raise pytest.UsageError("TEST_DATABASE_URL must use PostgreSQL with asyncpg.")
    return url.render_as_string(hide_password=False)


def _settings() -> Settings:
    url = make_url(_test_database_url())
    return Settings(
        _env_file=None,
        _env_prefix="DEVSAFAR_PYTEST_ISOLATED_",
        environment="test",
        debug=False,
        log_level="WARNING",
        secret_key="test-only-secret-key-that-is-long-enough",
        postgres_host=url.host or "127.0.0.1",
        postgres_port=url.port or 5432,
        postgres_db=url.database or "devsafar_test",
        postgres_user=url.username or "devsafar",
        postgres_password=url.password or "",
        redis_url=os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15"),
        login_rate_limit_per_ip=20,
        login_rate_limit_per_email=20,
        otp_request_rate_limit_per_ip=20,
        otp_request_rate_limit_per_email=20,
        otp_verify_rate_limit_per_ip=30,
        otp_verify_rate_limit_per_email=30,
        temporary_chat_rate_limit_per_ip=100,
        temporary_chat_rate_limit_per_session=100,
        cleanup_enabled=False,
    )


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    settings = _settings()
    os.environ.update(
        {
            "ENVIRONMENT": "test",
            "POSTGRES_HOST": settings.postgres_host,
            "POSTGRES_PORT": str(settings.postgres_port),
            "POSTGRES_DB": settings.postgres_db,
            "POSTGRES_USER": settings.postgres_user,
            "POSTGRES_PASSWORD": settings.postgres_password.get_secret_value(),
        }
    )
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    yield


@pytest.fixture
def settings() -> Settings:
    return _settings()


@pytest.fixture
def fake_intent_model() -> FakeIntentModel:
    return FakeIntentModel()


@pytest.fixture
def app(settings: Settings, fake_intent_model: FakeIntentModel) -> FastAPI:
    from app.agents.graph import LangGraphTripPlanner
    from app.main import create_app

    application = create_app(settings)
    application.state.trip_planner = LangGraphTripPlanner(
        settings,
        intent_model=fake_intent_model,
        now_provider=lambda: datetime(2026, 10, 30, 5, 0, tzinfo=INDIA_TIME_ZONE),
    )
    return application


@pytest_asyncio.fixture(autouse=True)
async def clean_dependencies(settings: Settings) -> AsyncIterator[None]:
    engine = create_db_engine(settings)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE price_history, users CASCADE"))
    from app.db.session import create_redis_client

    redis = create_redis_client(settings)
    await redis.flushdb()
    yield
    await redis.flushdb()
    await redis.aclose()
    await engine.dispose()


@pytest.fixture
def fake_email_sender() -> FakeEmailSender:
    return FakeEmailSender()


@pytest_asyncio.fixture
async def client(app: FastAPI, fake_email_sender: FakeEmailSender) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="https://testserver") as test_client,
    ):
        app.state.email_sender = fake_email_sender
        yield test_client


@pytest_asyncio.fixture
async def db_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    engine = create_db_engine(settings)
    factory = create_session_factory(engine)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def valid_signup() -> dict[str, str]:
    return {
        "name": "Dev Safar",
        "email": "traveler@example.com",
        "password": "A-strong-password-42",
        "confirm_password": "A-strong-password-42",
    }
