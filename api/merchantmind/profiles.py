from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, RowMapping

from . import config, models
from .classification import Category, CategoryClassifier, CategoryUnavailable, get_classifier
from .demo import Database, require_demo_mode
from .profile_schemas import (
    BusinessProfile,
    CategoryConfirmation,
    CategorySuggestion,
    OfferLimits,
    ProfileEdit,
    SuggestionRequest,
    Taxonomy,
)


router = APIRouter(prefix="/api/v1", tags=["business profiles"], dependencies=[Depends(require_demo_mode)])
Classifier = Annotated[CategoryClassifier | None, Depends(get_classifier)]
STALE_PROFILE = {409: {"description": "Profile version is no longer current"}}


def taxonomy_for(connection: Connection) -> Taxonomy:
    categories = models.taxonomy_categories
    query = (
        select(categories)
        .where(categories.c.taxonomy_version == config.TAXONOMY_VERSION)
        .order_by(categories.c.name)
    )
    return Taxonomy(
        version=config.TAXONOMY_VERSION,
        categories=[Category.model_validate(row) for row in connection.execute(query).mappings()],
    )


def find_merchant(connection: Connection, merchant_id: str, *, write: bool = False) -> RowMapping:
    merchants, clocks = models.merchants, models.demo_clocks
    query = (
        select(merchants)
        .join(clocks, merchants.c.id == clocks.c.merchant_id)
        .where(merchants.c.id == merchant_id)
        .with_for_update(of=merchants, read=not write)
    )
    row = connection.execute(query).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Merchant not found")
    return row


def load_profile(connection: Connection, merchant: RowMapping) -> BusinessProfile:
    merchant_id = merchant["id"]
    profiles, limits = models.profile_versions, models.guardrail_versions
    query = (
        select(profiles, limits)
        .join(limits, (limits.c.merchant_id == profiles.c.merchant_id) & (limits.c.version == profiles.c.version))
        .where(profiles.c.merchant_id == merchant_id)
        .order_by(profiles.c.version.desc())
        .limit(1)
    )
    row = connection.execute(query).mappings().one_or_none()
    merchant_fields = dict(merchant_id=merchant_id, name=merchant["name"], timezone=merchant["timezone"])
    if row is not None:
        profile_fields = {column.name: row[column] for column in profiles.c if column.name != "merchant_id"}
        guardrails = {column.name: row[column] for column in limits.c}
        return BusinessProfile(**merchant_fields, **profile_fields, guardrails=guardrails)

    hours, items = models.operating_hours, models.catalogue_items
    return BusinessProfile(
        **merchant_fields,
        version=0,
        description="",
        objective="slow_hours",
        operating_hours=connection.execute(
            select(hours).where(hours.c.merchant_id == merchant_id).order_by(hours.c.weekday)
        ).mappings().all(),
        catalogue=connection.execute(
            select(items).where(items.c.merchant_id == merchant_id).order_by(items.c.name)
        ).mappings().all(),
        guardrails=OfferLimits(),
        taxonomy_version=None,
        category_id=None,
    )


def require_current_version(profile: BusinessProfile, version: int) -> None:
    if profile.version != version:
        raise HTTPException(status_code=409, detail="The profile changed. Reload it before continuing.")


def record_profile(connection: Connection, profile: BusinessProfile) -> None:
    body = profile.model_dump(mode="json", exclude={"name", "timezone", "guardrails"})
    connection.execute(insert(models.profile_versions), body)
    connection.execute(
        insert(models.guardrail_versions),
        dict(merchant_id=profile.merchant_id, version=profile.version, **profile.guardrails.model_dump()),
    )


@router.get("/taxonomy")
def read_taxonomy(db: Database) -> Taxonomy:
    with db.connect() as connection:
        return taxonomy_for(connection)


@router.get("/merchants/{merchant_id}/profile")
def read_profile(merchant_id: str, db: Database) -> BusinessProfile:
    with db.connect() as connection:
        return load_profile(connection, find_merchant(connection, merchant_id))


@router.get("/merchants/{merchant_id}/guardrails")
def read_guardrails(merchant_id: str, db: Database) -> OfferLimits:
    return read_profile(merchant_id, db).guardrails


@router.put("/merchants/{merchant_id}/profile", responses=STALE_PROFILE)
def save_profile(merchant_id: str, edit: ProfileEdit, db: Database) -> BusinessProfile:
    with db.begin() as connection:
        merchant = find_merchant(connection, merchant_id, write=True)
        current = load_profile(connection, merchant)
        require_current_version(current, edit.version)
        if not {item.id for item in current.catalogue} <= {item.id for item in edit.catalogue}:
            raise HTTPException(status_code=422, detail="Keep existing items that may appear in purchase history.")

        category_unchanged = current.description == edit.description
        profile = BusinessProfile(
            merchant_id=merchant_id,
            name=current.name,
            timezone=current.timezone,
            **edit.model_dump(exclude={"version"}),
            version=current.version + 1,
            taxonomy_version=current.taxonomy_version if category_unchanged else None,
            category_id=current.category_id if category_unchanged else None,
        )
        hours, items = models.operating_hours, models.catalogue_items
        connection.execute(delete(hours).where(hours.c.merchant_id == merchant_id))
        connection.execute(
            insert(hours), [dict(merchant_id=merchant_id, **row.model_dump()) for row in profile.operating_hours]
        )
        create_item = pg_insert(items)
        connection.execute(
            create_item.on_conflict_do_update(
                index_elements=[items.c.merchant_id, items.c.id],
                set_={field: create_item.excluded[field] for field in ("name", "kind", "price_paise", "cost_paise")},
            ),
            [dict(merchant_id=merchant_id, **item.model_dump()) for item in profile.catalogue],
        )
        record_profile(connection, profile)
        return profile


@router.post(
    "/merchants/{merchant_id}/profile/category-suggestion",
    responses={**STALE_PROFILE, 503: {"description": "Category provider unavailable"}},
)
def suggest_category(
    merchant_id: str, request: SuggestionRequest, db: Database, classifier: Classifier
) -> CategorySuggestion:
    with db.connect() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id))
        require_current_version(profile, request.version)
        taxonomy = taxonomy_for(connection)

    selectable = {category.id for category in taxonomy.categories if category.selectable}
    try:
        if classifier is None:
            raise CategoryUnavailable
        category_id = classifier.suggest(profile.description, taxonomy.categories)
        if category_id is not None and category_id not in selectable:
            raise CategoryUnavailable
    except CategoryUnavailable as error:
        raise HTTPException(
            status_code=503, detail="Category suggestions are unavailable. You can select a category manually."
        ) from error
    return CategorySuggestion(
        profile_version=profile.version, taxonomy_version=taxonomy.version, category_id=category_id
    )


@router.post("/merchants/{merchant_id}/profile/category-confirmation", responses=STALE_PROFILE)
def confirm_category(merchant_id: str, request: CategoryConfirmation, db: Database) -> BusinessProfile:
    with db.begin() as connection:
        merchant = find_merchant(connection, merchant_id, write=True)
        current = load_profile(connection, merchant)
        require_current_version(current, request.version)
        taxonomy = taxonomy_for(connection)
        if request.taxonomy_version != taxonomy.version:
            raise HTTPException(status_code=409, detail="The category list changed. Reload it before continuing.")
        if request.category_id not in {category.id for category in taxonomy.categories if category.selectable}:
            raise HTTPException(status_code=422, detail="Select a valid business category.")
        if (current.taxonomy_version, current.category_id) == (taxonomy.version, request.category_id):
            return current
        profile = current.model_copy(update={
            "version": current.version + 1,
            "taxonomy_version": taxonomy.version,
            "category_id": request.category_id,
        })
        record_profile(connection, profile)
        return profile
