from datetime import UTC, datetime, timedelta
from logging import getLogger
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import models
from .curated_research import curated_strategies
from .demo import Database, require_demo_mode
from .profile_schemas import Objective
from .profiles import find_merchant, load_profile
from .research_provider import ResearchContext, ResearchProvider, ResearchUnavailable, Strategy, get_research_provider


CACHE_TTL = timedelta(days=7)
logger = getLogger(__name__)
router = APIRouter(prefix="/api/v1/merchants", tags=["category research"], dependencies=[Depends(require_demo_mode)])
Provider = Annotated[ResearchProvider | None, Depends(get_research_provider)]


class CachedResearch(BaseModel):
    provider: str
    retrieved_at: datetime
    strategies: list[Strategy]


class ResearchResult(BaseModel):
    status: Literal["category_required", "not_searched", "ready", "expired", "provider_unavailable"]
    provenance: Literal["live", "cached", "curated"] | None = None
    category_id: str | None = None
    category_name: str | None = None
    objective: Objective | None = None
    provider: str | None = None
    retrieved_at: datetime | None = None
    strategies: list[Strategy] = Field(default_factory=list)


class ResearchRefresh(BaseModel):
    force: bool = False


def load_context(connection: Connection, merchant_id: str) -> ResearchContext | None:
    profile = load_profile(connection, find_merchant(connection, merchant_id))
    if profile.category_id is None or profile.taxonomy_version is None:
        return None
    categories = models.taxonomy_categories
    name = connection.execute(select(categories.c.name).where(
        categories.c.taxonomy_version == profile.taxonomy_version,
        categories.c.id == profile.category_id,
    )).scalar_one()
    return ResearchContext(profile.taxonomy_version, profile.category_id, name, profile.objective)


def read_cached(connection: Connection, context: ResearchContext) -> CachedResearch | None:
    cache = models.research_cache
    row = connection.execute(select(cache).where(
        cache.c.taxonomy_version == context.taxonomy_version,
        cache.c.category_id == context.category_id,
        cache.c.objective == context.objective,
    )).mappings().one_or_none()
    return CachedResearch.model_validate(row) if row is not None else None


def view(
    context: ResearchContext,
    status: Literal["not_searched", "ready", "expired", "provider_unavailable"],
    cache: CachedResearch | None,
    *,
    live: bool = False,
) -> ResearchResult:
    if cache is None:
        provenance = "curated"
        strategies = curated_strategies(context)
    else:
        provenance = "live" if live else "cached"
        strategies = cache.strategies
    return ResearchResult(
        status=status, provenance=provenance, category_id=context.category_id,
        category_name=context.category_name, objective=context.objective,
        provider=cache.provider if cache else None, retrieved_at=cache.retrieved_at if cache else None,
        strategies=strategies,
    )


def fresh(cache: CachedResearch) -> bool:
    return datetime.now(UTC) - cache.retrieved_at < CACHE_TTL


@router.get("/{merchant_id}/research")
def read_research(merchant_id: str, db: Database) -> ResearchResult:
    with db.connect() as connection:
        context = load_context(connection, merchant_id)
        if context is None:
            return ResearchResult(status="category_required")
        cache = read_cached(connection, context)
    if cache is None:
        return view(context, "not_searched", None)
    return view(context, "ready" if fresh(cache) else "expired", cache)


@router.post("/{merchant_id}/research/refresh")
def refresh_research(merchant_id: str, request: ResearchRefresh, db: Database, provider: Provider) -> ResearchResult:
    with db.connect() as connection:
        context = load_context(connection, merchant_id)
        if context is None:
            return ResearchResult(status="category_required")
        cache = read_cached(connection, context)
    if cache and fresh(cache) and not request.force:
        return view(context, "ready", cache)

    try:
        if provider is None:
            raise ResearchUnavailable
        strategies = provider.search(context)
        if not strategies or any(strategy.source_url is None for strategy in strategies):
            raise ResearchUnavailable
    except ResearchUnavailable as error:
        if provider is not None:
            reason = type(error.__cause__).__name__ if error.__cause__ else str(error)
            logger.warning("Research provider unavailable for %s (%s).", context.category_id, reason or "no sourced strategies")
        with db.connect() as connection:
            return view(context, "provider_unavailable", read_cached(connection, context))

    result = CachedResearch(provider=provider.name, retrieved_at=datetime.now(UTC), strategies=strategies)
    table = models.research_cache
    statement = insert(table).values(
        taxonomy_version=context.taxonomy_version,
        category_id=context.category_id,
        objective=context.objective,
        **result.model_dump(mode="json", exclude={"retrieved_at"}),
        retrieved_at=result.retrieved_at,
    )
    with db.begin() as connection:
        connection.execute(statement.on_conflict_do_update(
            index_elements=list(table.primary_key.columns),
            set_={name: statement.excluded[name] for name in ("provider", "retrieved_at", "strategies")},
            where=table.c.retrieved_at <= statement.excluded.retrieved_at,
        ))
    return view(context, "ready", result, live=True)
