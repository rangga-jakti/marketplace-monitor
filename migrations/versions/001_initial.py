"""Initial tables: products, price_history, scrape_jobs, price_alerts

Revision ID: 001_initial
Revises: 
Create Date: 2024-03-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = '001_initial'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enum types
    marketplace_enum = sa.Enum('tokopedia', 'shopee', 'amazon', name='marketplaceenum')
    status_enum = sa.Enum('pending', 'running', 'success', 'failed', name='scrapestatusenum')
    marketplace_enum.create(op.get_bind(), checkfirst=True)
    status_enum.create(op.get_bind(), checkfirst=True)

    op.create_table(
        'products',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(500), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('marketplace', sa.Enum('tokopedia', 'shopee', 'amazon', name='marketplaceenum'), nullable=False),
        sa.Column('product_id_external', sa.String(200), nullable=True),
        sa.Column('category', sa.String(200), nullable=True),
        sa.Column('brand', sa.String(200), nullable=True),
        sa.Column('image_url', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, default=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('url'),
    )
    op.create_index('ix_products_id', 'products', ['id'], unique=False)

    op.create_table(
        'price_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('original_price', sa.Float(), nullable=True),
        sa.Column('discount_percentage', sa.Float(), nullable=True),
        sa.Column('stock', sa.Integer(), nullable=True),
        sa.Column('rating', sa.Float(), nullable=True),
        sa.Column('review_count', sa.Integer(), nullable=True),
        sa.Column('sold_count', sa.Integer(), nullable=True),
        sa.Column('seller_name', sa.String(300), nullable=True),
        sa.Column('seller_location', sa.String(200), nullable=True),
        sa.Column('scraped_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_price_history_id', 'price_history', ['id'])
    op.create_index('ix_price_history_scraped_at', 'price_history', ['scraped_at'])

    op.create_table(
        'scrape_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('marketplace', sa.Enum('tokopedia', 'shopee', 'amazon', name='marketplaceenum'), nullable=False),
        sa.Column('status', sa.Enum('pending', 'running', 'success', 'failed', name='scrapestatusenum'), nullable=True),
        sa.Column('products_scraped', sa.Integer(), nullable=True),
        sa.Column('products_failed', sa.Integer(), nullable=True),
        sa.Column('error_log', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('duration_seconds', sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_table(
        'price_alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('alert_type', sa.String(50), nullable=True),
        sa.Column('threshold_value', sa.Float(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True),
        sa.Column('last_triggered', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('price_alerts')
    op.drop_table('scrape_jobs')
    op.drop_table('price_history')
    op.drop_table('products')
    sa.Enum(name='scrapestatusenum').drop(op.get_bind(), checkfirst=True)
    sa.Enum(name='marketplaceenum').drop(op.get_bind(), checkfirst=True)
