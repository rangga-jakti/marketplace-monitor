"""
API integration tests — use a SQLite in-memory DB to avoid needing PostgreSQL.
Run: pytest tests/ -v
"""
import pytest
import sys
import os

# Patch DATABASE_URL before importing app
os.environ["DATABASE_URL"] = "sqlite:///./test_temp.db"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["FLASK_SECRET_KEY"] = "test-secret"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.database import Base
from dashboard.app import app as flask_app


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine("sqlite:///./test_temp.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()
    if os.path.exists("./test_temp.db"):
        os.remove("./test_temp.db")


@pytest.fixture
def client(test_engine):
    flask_app.config["TESTING"] = True
    flask_app.config["DATABASE_URL"] = "sqlite:///./test_temp.db"
    with flask_app.test_client() as c:
        yield c


class TestHealthEndpoints:
    def test_dashboard_loads(self, client):
        r = client.get("/")
        assert r.status_code == 200

    def test_stats_endpoint(self, client):
        r = client.get("/api/stats")
        assert r.status_code == 200
        data = r.get_json()
        assert "total_products" in data
        assert "total_records" in data
        assert "by_marketplace" in data

    def test_products_list_empty(self, client):
        r = client.get("/api/products")
        assert r.status_code == 200
        assert isinstance(r.get_json(), list)


class TestProductAPI:
    def test_add_product_missing_url(self, client):
        r = client.post("/api/products", json={})
        assert r.status_code == 400
        assert "error" in r.get_json()

    def test_add_product_unknown_marketplace(self, client):
        r = client.post("/api/products", json={"url": "https://lazada.co.id/product/123"})
        assert r.status_code == 400

    def test_filter_products_by_marketplace(self, client):
        r = client.get("/api/products?marketplace=tokopedia")
        assert r.status_code == 200
        assert isinstance(r.get_json(), list)

    def test_price_history_not_found(self, client):
        r = client.get("/api/products/99999/history")
        # Should return empty list, not 500
        assert r.status_code in (200, 404)

    def test_compare_endpoint(self, client):
        r = client.get("/api/compare?ids=1&ids=2")
        assert r.status_code == 200

    def test_export_excel_no_data(self, client):
        r = client.get("/api/export/excel")
        # No data → 404
        assert r.status_code in (200, 404)


class TestDetectMarketplaceIntegration:
    """Test marketplace detection via POST /api/products (without actual scraping)."""

    def test_tokopedia_url_detected(self, client):
        # Will fail at scraping stage (no real network), but detection should pass
        r = client.post(
            "/api/products",
            json={"url": "https://www.tokopedia.com/product/test-12345"}
        )
        # Either 201 (scraped successfully) or 500 (no network) — not 400 (detection error)
        assert r.status_code != 400

    def test_amazon_url_detected(self, client):
        r = client.post(
            "/api/products",
            json={"url": "https://www.amazon.com/dp/B08N5WRWNW"}
        )
        assert r.status_code != 400
