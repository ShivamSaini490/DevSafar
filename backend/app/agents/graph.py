import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import datetime
from time import perf_counter
from typing import Any, Literal, Protocol, cast
from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph

from app.agents.edges import after_intent, after_validation
from app.agents.llm import (
    GroqIntentModel,
    IntentBudgetExhausted,
    IntentModel,
    IntentModelFailure,
)
from app.agents.nodes.intent_node import build_intent_node
from app.agents.nodes.lookup_node import build_lookup_node
from app.agents.nodes.planning_node import build_planning_node
from app.agents.nodes.research_node import build_research_node
from app.agents.nodes.response_node import build_response_node
from app.agents.nodes.validation_node import validation_node
from app.agents.state import TravelState
from app.core.config import Settings
from app.core.rate_limiter import ExternalCallBudget
from app.core.security import utc_now
from app.core.tracing import ChatMode, graph_tracing_context
from app.i18n.messages import detect_language, message
from app.integrations.base import ProviderBundle
from app.rag.retriever import DestinationKnowledgeRetriever
from app.schemas.trip import FocusedLookup, TripResponse
from app.services.price_engine import PriceEngine
from app.utils.datetime_utils import india_now

logger = logging.getLogger(__name__)

ProgressStage = Literal["intent", "research", "planning", "validation", "response"]
ProgressStatus = Literal["started", "completed", "degraded"]
ProgressCallback = Callable[[ProgressStage, ProgressStatus], Awaitable[None]]
_PROGRESS_CALLBACK: ContextVar[ProgressCallback | None] = ContextVar(
    "planning_progress_callback",
    default=None,
)


class TripPlanningFailure(Exception):
    """A user-safe planning boundary failure."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "trip_planning_unavailable",
        public_message: str = "Trip planning is temporarily unavailable. Please try again.",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.public_message = public_message


class TripPlanner(Protocol):
    async def run(
        self,
        *,
        conversation_id: UUID | None,
        user_prompt: str,
        previous_trip: TripResponse | None,
        chat_mode: ChatMode,
        trip_id: UUID | None = None,
        progress_callback: ProgressCallback | None = None,
        pending_lookup: FocusedLookup | None = None,
    ) -> TripResponse: ...


def _progress_node(stage: ProgressStage, node: Callable[[TravelState], Any]) -> Any:
    async def wrapped(state: TravelState) -> dict[str, Any]:
        started_at = perf_counter()
        callback = _PROGRESS_CALLBACK.get()
        if callback is not None:
            await callback(stage, "started")
        try:
            result = cast(dict[str, Any], await node(state))
        finally:
            logger.info(
                "Trip planning stage finished",
                extra={
                    "stage": stage,
                    "elapsed_ms": round((perf_counter() - started_at) * 1000, 2),
                },
            )
        status: ProgressStatus = "completed"
        if any(
            source.status == "degraded" and (
                stage == "research" and source.name == "osrm"
                or stage == "planning" and source.reason == "timeout"
            ) for source in result.get("provider_sources", [])
        ):
            status = "degraded"
        if callback is not None:
            await callback(stage, status)
        return result

    return wrapped


class LangGraphTripPlanner:
    def __init__(
        self,
        settings: Settings,
        *,
        intent_model: IntentModel | None = None,
        provider_factory: Callable[[datetime], ProviderBundle] = ProviderBundle.stubs,
        now_provider: Callable[[], datetime] = india_now,
        call_budget: ExternalCallBudget | None = None,
        rag_retriever: DestinationKnowledgeRetriever | None = None,
        price_engine: PriceEngine | None = None,
    ) -> None:
        self.settings = settings
        workflow = StateGraph(TravelState)
        workflow.add_node(
            "intent",
            _progress_node(
                "intent",
                build_intent_node(
                    intent_model or GroqIntentModel(settings, call_budget=call_budget),
                    now_provider=now_provider,
                ),
            ),
        )
        workflow.add_node(
            "research",
            _progress_node(
                "research",
                build_research_node(
                    provider_factory,
                    settings=settings,
                    rag_retriever=rag_retriever,
                ),
            ),
        )
        workflow.add_node(
            "planning",
            _progress_node(
                "planning",
                build_planning_node(
                    settings,
                    now_provider=now_provider,
                    price_engine=price_engine,
                ),
            ),
        )
        workflow.add_node(
            "lookup",
            _progress_node("research", build_lookup_node(
                provider_factory, settings=settings, price_engine=price_engine,
            )),
        )
        workflow.add_node("validation", _progress_node("validation", validation_node))
        workflow.add_node(
            "response",
            _progress_node("response", build_response_node(settings, price_engine=price_engine)),
        )
        workflow.add_edge(START, "intent")
        workflow.add_conditional_edges(
            "intent", after_intent, {"research": "research", "lookup": "lookup", "end": END},
        )
        workflow.add_edge("lookup", END)
        workflow.add_edge("research", "planning")
        workflow.add_edge("planning", "validation")
        workflow.add_conditional_edges(
            "validation",
            after_validation,
            {"planning": "planning", "response": "response"},
        )
        workflow.add_edge("response", END)
        self.compiled = workflow.compile(name="devsafar-trip-planner")

    async def run(
        self,
        *,
        conversation_id: UUID | None,
        user_prompt: str,
        previous_trip: TripResponse | None,
        chat_mode: ChatMode,
        trip_id: UUID | None = None,
        progress_callback: ProgressCallback | None = None,
        pending_lookup: FocusedLookup | None = None,
    ) -> TripResponse:
        fetched_at = utc_now()
        initial: TravelState = {
            "trip_id": trip_id or uuid4(),
            "chat_mode": chat_mode,
            "conversation_id": conversation_id,
            "user_prompt": user_prompt,
            "requirements": None,
            "previous_trip": previous_trip,
            "pending_lookup": pending_lookup,
            "route_options": [],
            "transport_options": [],
            "hotels": [],
            "attractions": [],
            "destination_knowledge": [],
            "external_call_counts": {},
            "itinerary": [],
            "budget_breakdown": None,
            "validation_errors": [],
            "feasible": None,
            "warnings": [],
            "notices": [],
            "assumptions": [],
            "suggested_followups": [],
            "mode_comparison": [],
            "retry_count": 0,
            "status": "completed",
            "provider_sources": [],
            "weather": [],
            "fetched_at": fetched_at,
            "final_response": None,
        }
        progress_token = _PROGRESS_CALLBACK.set(progress_callback)
        request_language = detect_language(
            user_prompt,
            previous=previous_trip.language if previous_trip is not None else None,
        )
        try:
            with graph_tracing_context(
                self.settings,
                chat_mode=chat_mode,
                conversation_id=conversation_id,
            ):
                async with asyncio.timeout(self.settings.graph_timeout_seconds):
                    output = cast(
                        TravelState,
                        await self.compiled.ainvoke(initial),
                    )
        except TimeoutError as exc:
            raise TripPlanningFailure(
                "Trip planning timed out",
                code="planning_timeout",
                public_message=message("failure.planning_timeout", request_language),
            ) from exc
        except IntentBudgetExhausted as exc:
            raise TripPlanningFailure(
                "Groq intent budget exhausted",
                code="planning_intent_budget_exhausted",
                public_message=message("failure.planning_capacity", request_language),
            ) from exc
        except IntentModelFailure as exc:
            raise TripPlanningFailure(
                "Trip intent extraction failed",
                public_message=message("failure.planning_unavailable", request_language),
            ) from exc
        except Exception as exc:
            raise TripPlanningFailure(
                "Trip planning failed",
                public_message=message("failure.planning_unavailable", request_language),
            ) from exc
        finally:
            _PROGRESS_CALLBACK.reset(progress_token)
        response = output["final_response"]
        if response is None:
            raise TripPlanningFailure("Trip planning returned no response")
        return response
