"""Publish taxonomy version 2

Revision ID: 0006
Revises: 0005
"""

from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


categories = sa.table(
    "taxonomy_categories",
    sa.column("taxonomy_version", sa.String()),
    sa.column("id", sa.String()),
    sa.column("name", sa.String()),
    sa.column("parent_id", sa.String()),
    sa.column("selectable", sa.Boolean()),
)


def upgrade() -> None:
    op.execute(categories.insert().from_select(
        ["taxonomy_version", "id", "name", "parent_id", "selectable"],
        sa.select(sa.literal("2"), categories.c.id, categories.c.name, categories.c.parent_id, categories.c.selectable)
        .where(categories.c.taxonomy_version == "1"),
    ))
    op.bulk_insert(categories, [
        dict(taxonomy_version="2", id="retail", name="Retail", parent_id=None, selectable=False),
        dict(taxonomy_version="2", id="cafe", name="Café", parent_id="food-and-beverage", selectable=True),
        dict(taxonomy_version="2", id="restaurant", name="Restaurant", parent_id="food-and-beverage", selectable=True),
        dict(taxonomy_version="2", id="dairy", name="Dairy", parent_id="food-and-beverage", selectable=True),
        dict(taxonomy_version="2", id="kirana", name="Kirana", parent_id="retail", selectable=True),
        dict(taxonomy_version="2", id="apparel", name="Apparel", parent_id="retail", selectable=True),
    ])


def downgrade() -> None:
    # Foreign keys prevent removal while profiles or research still reference version 2.
    op.execute(categories.delete().where(categories.c.taxonomy_version == "2"))
