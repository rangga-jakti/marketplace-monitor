"""Shared test fixtures.

Tests run against an isolated in-memory SQLite database and never touch
the network, PostgreSQL, or Redis. The environment is pinned before any
project module is imported so model engine creation cannot pick up a
real DATABASE_URL from the developer machine or CI.
"""

import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["FLASK_SECRET_KEY"] = "test-secret-placeholder"

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import dashboard.app as dashboard_app
from models.database import Base, MarketplaceEnum, PriceHistory, Product, utcnow_naive


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    yield factory, engine
    engine.dispose()


@pytest.fixture
def db_session(session_factory):
    factory, _engine = session_factory
    session = factory()
    yield session
    session.close()


@pytest.fixture
def client(session_factory, monkeypatch):
    factory, _engine = session_factory
    monkeypatch.setattr(dashboard_app, "SessionLocal", factory)
    dashboard_app.app.config["TESTING"] = True
    with dashboard_app.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def query_counter(session_factory):
    """Count SELECT statements executed on the test engine."""
    _factory, engine = session_factory
    counter = {"selects": 0}

    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    event.listen(engine, "before_cursor_execute", count)
    yield counter
    event.remove(engine, "before_cursor_execute", count)


def make_product(session, name="Widget", marketplace=MarketplaceEnum.TOKOPEDIA,
                 url=None, is_active=True, prices=()):
    """Insert a product; prices are (days_ago, price) oldest semantics free."""
    product = Product(
        name=name,
        url=url or f"https://www.tokopedia.com/shop/{name.lower().replace(' ', '-')}",
        marketplace=marketplace,
        is_active=is_active,
    )
    session.add(product)
    session.flush()
    now = utcnow_naive()
    for days_ago, price in prices:
        session.add(
            PriceHistory(
                product_id=product.id,
                price=price,
                rating=4.8,
                sold_count=120,
                scraped_at=now - timedelta(days=days_ago),
            )
        )
    session.commit()
    return product
