from datetime import datetime
from random import Random

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import models
from .offers import Candidate, Forecast, PLAYBOOK, stable_seed


def offer_arm(candidate: Candidate) -> str:
    features = (candidate.strategy, tuple(sorted(item.id for item in candidate.items)), candidate.discount_bps)
    return str(stable_seed(*features, "switchback") if candidate.switchback_slots else stable_seed(*features))


def explore_offers(
    connection: Connection, merchant_id: str, as_of: datetime, ranked: list[tuple[Candidate, Forecast]],
) -> list[tuple[Candidate, Forecast]]:
    if len(ranked) < 2:
        return ranked
    first = ranked[0][0]
    table = models.offer_posteriors
    state = {
        row.arm: (row.wins, row.losses)
        for row in connection.execute(select(table).where(
            table.c.merchant_id == merchant_id, table.c.category_id == first.category_id,
            table.c.objective == first.objective,
        ))
    }
    rng = Random(stable_seed(merchant_id, first.category_id, first.objective, as_of.isoformat()))
    draws: dict[str, float] = {}
    for candidate, _ in ranked:
        arm = offer_arm(candidate)
        if arm in draws:
            continue
        wins, losses = state.get(arm, (0, 0))
        prior = PLAYBOOK[candidate.strategy][3]
        draws[arm] = rng.betavariate(1 + 4 * prior + wins, 1 + 4 * (1 - prior) + losses)
    selected = max(range(len(ranked)), key=lambda index: draws[offer_arm(ranked[index][0])])
    return [ranked[selected], *ranked[:selected], *ranked[selected + 1:]]


def record_outcome(connection: Connection, merchant_id: str, candidate: Candidate, *, profitable: bool) -> None:
    table = models.offer_posteriors
    write = insert(table).values(
        merchant_id=merchant_id, category_id=candidate.category_id, objective=candidate.objective,
        arm=offer_arm(candidate), wins=int(profitable), losses=int(not profitable),
    )
    connection.execute(write.on_conflict_do_update(
        index_elements=list(table.primary_key.columns),
        set_={"wins": table.c.wins + write.excluded.wins, "losses": table.c.losses + write.excluded.losses},
    ))
