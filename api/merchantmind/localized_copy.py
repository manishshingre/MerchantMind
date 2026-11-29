import json
import os
from collections.abc import Iterator
from typing import Annotated, Literal, Protocol

from fastapi import APIRouter, Depends, HTTPException
from groq import Groq, GroqError
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from . import models
from .campaign_workflow import campaign_detail
from .demo import Database, require_demo_mode
from .groq_client import DEFAULT_MODEL, complete_structured
from .offers import Candidate
from .profiles import find_merchant

Locale = Literal["en", "hi", "mr"]
CopyKind = Literal["offer", "campaign"]

OFFERS = {
    "en": ("Get {items} for {price} ({discount} off). Limited to {cap} redemptions.",
           "Offer on {items}: pay {price} and save {discount}. Up to {cap} redemptions."),
    "hi": ("{items} {price} में पाएँ ({discount} की छूट)। अधिकतम {cap} बार इस्तेमाल करें।",
           "{items} पर ऑफ़र: {price} चुकाएँ और {discount} बचाएँ। अधिकतम {cap} उपयोग।"),
    "mr": ("{items} {price} मध्ये मिळवा ({discount} सूट). जास्तीत जास्त {cap} वापर.",
           "{items} वर ऑफर: {price} द्या आणि {discount} वाचवा. कमाल {cap} वापर."),
}
ALERTS = {
    "en": {
        "scheduled": "Campaign scheduled. The approved discount budget is {budget}.",
        "running": "The simulated campaign is running.",
        "stopped": "The campaign was stopped.",
        "measured": "Experiment complete. Estimated incremental contribution profit: {profit}.",
        "inconclusive": "Experiment complete. The result is inconclusive.",
        "unavailable": "A measured campaign result is unavailable.",
    },
    "hi": {
        "scheduled": "अभियान तय है। स्वीकृत छूट बजट {budget} है।",
        "running": "सिम्युलेटेड अभियान चल रहा है।",
        "stopped": "अभियान रोक दिया गया।",
        "measured": "प्रयोग पूरा हुआ। अनुमानित अतिरिक्त योगदान लाभ: {profit}।",
        "inconclusive": "प्रयोग पूरा हुआ। नतीजा अनिर्णायक है।",
        "unavailable": "अभियान का मापा गया नतीजा उपलब्ध नहीं है।",
    },
    "mr": {
        "scheduled": "मोहीम नियोजित आहे. मंजूर सवलत बजेट {budget} आहे.",
        "running": "अनुकरणातील मोहीम सुरू आहे.",
        "stopped": "मोहीम थांबवली गेली.",
        "measured": "प्रयोग पूर्ण झाला. अंदाजित अतिरिक्त योगदान नफा: {profit}.",
        "inconclusive": "प्रयोग पूर्ण झाला. निकाल अनिर्णित आहे.",
        "unavailable": "मोहिमेचा मोजलेला निकाल उपलब्ध नाही.",
    },
}

router = APIRouter(prefix="/api/v1/merchants", tags=["localized copy"], dependencies=[Depends(require_demo_mode)])


class CopyRequest(BaseModel):
    locale: Locale
    kind: CopyKind
    reference: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    version: int | None = None


class CopyDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: str


class CopyWriter(Protocol):
    def draft(self, locale: Locale, templates: tuple[str, ...]) -> str: ...


class GroqCopyWriter:
    def __init__(self, client: Groq):
        self.client = client

    def draft(self, locale: Locale, templates: tuple[str, ...]) -> str:
        return complete_structured(
            self.client, DEFAULT_MODEL, CopyDraft,
            instructions="Select and copy one of the supplied templates exactly, keeping all placeholders intact.",
            payload=json.dumps({"locale": locale, "templates": templates}, ensure_ascii=False),
            max_tokens=400, timeout=5.0,
        ).template


def get_copy_writer() -> Iterator[CopyWriter | None]:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        yield None
        return
    with Groq(api_key=key, max_retries=0) as client:
        yield GroqCopyWriter(client)


class LocalizedCopy(BaseModel):
    locale: Locale
    source: Literal["generated", "template"]
    text: str


def render(locale: Locale, templates: tuple[str, ...], values: dict[str, str | int], writer: CopyWriter | None) -> LocalizedCopy:
    if writer is not None:
        try:
            proposed = writer.draft(locale, templates)
            if proposed in templates:
                return LocalizedCopy(locale=locale, source="generated", text=proposed.format_map(values))
        except (GroqError, ValueError):
            pass
    return LocalizedCopy(locale=locale, source="template", text=templates[0].format_map(values))


def rupees(paise: int) -> str:
    units, cents = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}₹{units:,}.{cents:02d}"


@router.post("/{merchant_id}/localized-copy")
def localized_copy(
    merchant_id: str, request: CopyRequest, db: Database, writer: Annotated[CopyWriter | None, Depends(get_copy_writer)],
) -> LocalizedCopy:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        if request.kind == "offer":
            table = models.recommendations
            query = select(table.c.candidate).where(table.c.merchant_id == merchant_id, table.c.id == request.reference)
            if request.version is not None:
                query = query.where(table.c.version == request.version)
            row = connection.scalar(query.order_by(table.c.version.desc()).limit(1))
            if row is None:
                raise HTTPException(404, "Recommendation not found")
            candidate = Candidate.model_validate(row)
            templates = OFFERS[request.locale]
            values = {
                "items": " + ".join(item.name for item in candidate.items),
                "price": rupees(candidate.offer_price), "discount": rupees(candidate.discount_paise),
                "cap": candidate.redemption_cap,
            }
        else:
            table = models.campaigns
            row = connection.execute(select(table).where(
                table.c.merchant_id == merchant_id, table.c.id == request.reference,
            )).mappings().first()
            if row is None:
                raise HTTPException(404, "Campaign not found")
            campaign = campaign_detail(connection, merchant_id, row)
            event = campaign.status
            values = {"budget": rupees(campaign.budget_paise)}
            if event == "completed":
                if campaign.result is None:
                    event = "unavailable"
                elif campaign.result.outcome == "inconclusive" or campaign.result.estimated_total_profit_paise is None:
                    event = "inconclusive"
                else:
                    event = "measured"
                    values["profit"] = rupees(campaign.result.estimated_total_profit_paise)
            templates = (ALERTS[request.locale][event],)
    return render(request.locale, templates, values, writer)
