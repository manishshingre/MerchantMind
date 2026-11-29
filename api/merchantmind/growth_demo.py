"""Add reproducible synthetic salon visits for a positive-growth demo."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import func, insert, select
from . import models
from .database import engine
from .demo import get_clock


def main():
    merchant = "salon"
    zone = ZoneInfo("Asia/Kolkata")
    added = 0
    with engine.begin() as connection:
        clock = get_clock(connection, merchant, lock=True)
        end = clock.as_of.astimezone(zone)
        customers = connection.scalars(select(models.customers.c.id).where(models.customers.c.merchant_id == merchant).order_by(models.customers.c.id)).all()
        if not customers:
            raise RuntimeError("The salon demo has no customers.")
        hours = {row.weekday: row for row in connection.execute(select(models.operating_hours).where(models.operating_hours.c.merchant_id == merchant))}
        item = connection.execute(select(models.catalogue_items).where(models.catalogue_items.c.merchant_id == merchant, models.catalogue_items.c.id == "haircut")).mappings().one()
        if item["cost_paise"] is None:
            raise RuntimeError("The haircut needs a known cost.")
        for day_offset in range(1, 28):
            day = (end - timedelta(days=day_offset)).date()
            schedule = hours.get(day.weekday())
            if not schedule:
                continue
            for index, hour in enumerate((11, 12, 15, 16)):
                slot = end.replace(year=day.year, month=day.month, day=day.day, hour=hour, minute=17, second=0, microsecond=0)
                if not schedule.opens_at <= slot.time() < schedule.closes_at:
                    continue
                txid = 1_300_000_000 + day.toordinal() * 4 + index
                if connection.scalar(select(models.transactions.c.id).where(models.transactions.c.merchant_id == merchant, models.transactions.c.id == txid)) is not None:
                    continue
                count = connection.scalar(select(func.count()).select_from(models.transactions).where(models.transactions.c.merchant_id == merchant, models.transactions.c.occurred_at >= slot.replace(minute=0), models.transactions.c.occurred_at < slot.replace(minute=0) + timedelta(hours=1)))
                if count >= schedule.capacity_per_hour:
                    continue
                connection.execute(insert(models.transactions).values(merchant_id=merchant, id=txid, customer_id=customers[(day_offset * 7 + index * 11) % len(customers)], occurred_at=slot))
                connection.execute(insert(models.transaction_items).values(merchant_id=merchant, transaction_id=txid, line_number=1, item_id="haircut", quantity=1, unit_price_paise=item["price_paise"], unit_cost_paise=item["cost_paise"]))
                added += 1
        from .campaign_workflow import refresh_observed_results
        refresh_observed_results(connection, merchant)
    print(f"Added {added} synthetic salon visits.")


if __name__ == "__main__":
    main()
