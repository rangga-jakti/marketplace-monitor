"""Index price_history by product and scrape time.

Latest-price queries filter by product_id and order by scraped_at.
This composite index serves both, so dashboard queries do not scan
the whole history table as it grows.

Revision ID: 002_price_history_index
Revises: 001_initial
"""

from alembic import op

revision = "002_price_history_index"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_price_history_product_scraped",
        "price_history",
        ["product_id", "scraped_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_price_history_product_scraped", table_name="price_history")
