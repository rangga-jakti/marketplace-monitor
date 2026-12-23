"""API tests against an isolated SQLite database. No network calls."""

from types import SimpleNamespace

import pytest

import dashboard.app as dashboard_app
from models.database import MarketplaceEnum
from scrapers.base import ProductData
from conftest import make_product


class TestDashboardAndStats:
    def test_dashboard_loads(self, client):
        assert client.get("/").status_code == 200

    def test_stats_empty(self, client):
        response = client.get("/api/stats")
        assert response.status_code == 200
        data = response.get_json()
        assert data["total_products"] == 0
        assert data["total_records"] == 0
        assert data["by_marketplace"] == {}
        assert data["biggest_drops"] == []

    def test_stats_counts_and_biggest_drop(self, client, db_session):
        make_product(db_session, "Dropper", prices=[(2, 100_000), (0, 80_000)])
        make_product(
            db_session,
            "Riser",
            marketplace=MarketplaceEnum.SHOPEE,
            url="https://shopee.co.id/riser",
            prices=[(2, 50_000), (0, 60_000)],
        )
        make_product(db_session, "Inactive", is_active=False, prices=[(0, 10_000)])

        data = client.get("/api/stats").get_json()
        assert data["total_products"] == 2
        assert data["total_records"] == 5
        assert data["by_marketplace"] == {"tokopedia": 1, "shopee": 1}
        assert len(data["biggest_drops"]) == 1
        drop = data["biggest_drops"][0]
        assert drop["name"] == "Dropper"
        assert drop["old_price"] == 100_000
        assert drop["new_price"] == 80_000
        assert drop["drop_pct"] == 20.0


class TestListProducts:
    def test_empty_list(self, client):
        response = client.get("/api/products")
        assert response.status_code == 200
        assert response.get_json() == []

    def test_latest_price_and_inactive_excluded(self, client, db_session):
        make_product(db_session, "Widget", prices=[(5, 120_000), (1, 100_000), (0, 90_000)])
        make_product(db_session, "Hidden", is_active=False, prices=[(0, 1_000)])
        make_product(db_session, "No History")

        data = client.get("/api/products").get_json()
        by_name = {row["name"]: row for row in data}
        assert set(by_name) == {"Widget", "No History"}
        assert by_name["Widget"]["current_price"] == 90_000
        assert by_name["Widget"]["marketplace"] == "tokopedia"
        assert by_name["No History"]["current_price"] is None

    def test_filter_by_marketplace(self, client, db_session):
        make_product(db_session, "Toko Item")
        make_product(
            db_session,
            "Shopee Item",
            marketplace=MarketplaceEnum.SHOPEE,
            url="https://shopee.co.id/item",
        )
        data = client.get("/api/products?marketplace=shopee").get_json()
        assert [row["name"] for row in data] == ["Shopee Item"]

    def test_unknown_marketplace_is_400(self, client):
        assert client.get("/api/products?marketplace=bogus").status_code == 400

    def test_limit_and_offset(self, client, db_session):
        for index in range(3):
            make_product(db_session, f"Item {index}")
        data = client.get("/api/products?limit=2&offset=1").get_json()
        assert len(data) == 2

    @pytest.mark.parametrize("query", ["limit=0", "limit=501", "limit=abc", "offset=-1"])
    def test_invalid_pagination_is_400(self, client, query):
        assert client.get(f"/api/products?{query}").status_code == 400

    def test_list_is_one_query_not_n_plus_one(self, client, db_session, query_counter):
        for index in range(6):
            make_product(
                db_session, f"Bulk {index}", prices=[(2, 100 + index), (0, 90 + index)]
            )
        query_counter["selects"] = 0
        response = client.get("/api/products")
        assert response.status_code == 200
        assert len(response.get_json()) == 6
        assert query_counter["selects"] == 1

    def test_stats_query_count_stays_flat(self, client, db_session, query_counter):
        for index in range(6):
            make_product(
                db_session, f"Bulk {index}", prices=[(2, 100 + index), (0, 90 + index)]
            )
        query_counter["selects"] = 0
        assert client.get("/api/stats").status_code == 200
        assert query_counter["selects"] <= 4


class TestAddProduct:
    def _mock_scraper(self, monkeypatch, product_data=None, error=None):
        class FakeScraper:
            def scrape(self, url):
                if error is not None:
                    raise error
                return product_data

        monkeypatch.setattr(
            dashboard_app, "get_scraper", lambda marketplace: FakeScraper()
        )

    def test_add_product_success(self, client, monkeypatch):
        self._mock_scraper(
            monkeypatch,
            ProductData(
                url="https://www.tokopedia.com/shop/widget",
                name="Widget",
                marketplace="tokopedia",
                price=75_000,
            ),
        )
        response = client.post(
            "/api/products", json={"url": "https://www.tokopedia.com/shop/widget"}
        )
        assert response.status_code == 201
        assert response.get_json()["marketplace"] == "tokopedia"
        listed = client.get("/api/products").get_json()
        assert listed[0]["current_price"] == 75_000

    def test_add_duplicate_is_409(self, client, db_session, monkeypatch):
        make_product(db_session, "Widget")
        self._mock_scraper(monkeypatch, SimpleNamespace())
        response = client.post(
            "/api/products", json={"url": "https://www.tokopedia.com/shop/widget"}
        )
        assert response.status_code == 409

    def test_missing_url_is_400(self, client):
        assert client.post("/api/products", json={}).status_code == 400

    def test_non_string_url_is_400(self, client):
        assert client.post("/api/products", json={"url": 123}).status_code == 400

    def test_malformed_json_is_400(self, client):
        response = client.post(
            "/api/products", data="not json", content_type="application/json"
        )
        assert response.status_code == 400

    def test_unknown_marketplace_is_400(self, client):
        response = client.post(
            "/api/products", json={"url": "https://lazada.co.id/product/123"}
        )
        assert response.status_code == 400

    def test_lookalike_host_is_400(self, client):
        response = client.post(
            "/api/products",
            json={"url": "https://tokopedia.com.evil.example/product/123"},
        )
        assert response.status_code == 400

    def test_scraper_failure_is_502(self, client, monkeypatch):
        self._mock_scraper(monkeypatch, error=RuntimeError("boom"))
        response = client.post(
            "/api/products", json={"url": "https://www.amazon.com/dp/B08N5WRWNW"}
        )
        assert response.status_code == 502


class TestDeleteAndHistory:
    def test_delete_deactivates(self, client, db_session):
        product = make_product(db_session, "Widget", prices=[(0, 10_000)])
        assert client.delete(f"/api/products/{product.id}").status_code == 200
        assert client.get("/api/products").get_json() == []

    def test_delete_missing_is_404(self, client):
        assert client.delete("/api/products/99999").status_code == 404

    def test_history_window(self, client, db_session):
        product = make_product(
            db_session, "Widget", prices=[(40, 100), (10, 90), (0, 80)]
        )
        data = client.get(f"/api/products/{product.id}/history?days=30").get_json()
        assert [row["price"] for row in data] == [90, 80]

    def test_history_missing_product_is_404(self, client):
        assert client.get("/api/products/99999/history").status_code == 404

    @pytest.mark.parametrize("days", ["abc", "0", "-5", "366"])
    def test_history_invalid_days_is_400(self, client, db_session, days):
        product = make_product(db_session, "Widget")
        response = client.get(f"/api/products/{product.id}/history?days={days}")
        assert response.status_code == 400


class TestCompare:
    def test_compare_comma_separated_ids(self, client, db_session):
        first = make_product(db_session, "First", prices=[(0, 100)])
        second = make_product(db_session, "Second", prices=[(0, 200)])
        response = client.get(f"/api/compare?ids={second.id},{first.id}")
        assert response.status_code == 200
        data = response.get_json()
        assert [row["id"] for row in data] == [second.id, first.id]
        assert [row["price"] for row in data] == [200, 100]

    def test_compare_repeated_ids_deduplicated(self, client, db_session):
        product = make_product(db_session, "Only", prices=[(0, 100)])
        data = client.get(
            f"/api/compare?ids={product.id}&ids={product.id}"
        ).get_json()
        assert len(data) == 1

    def test_compare_missing_product_skipped(self, client, db_session):
        product = make_product(db_session, "Only", prices=[(0, 100)])
        data = client.get(f"/api/compare?ids={product.id},99999").get_json()
        assert [row["id"] for row in data] == [product.id]

    def test_compare_without_ids_is_400(self, client):
        assert client.get("/api/compare").status_code == 400

    def test_compare_non_integer_id_is_400(self, client):
        assert client.get("/api/compare?ids=1,abc").status_code == 400

    def test_compare_too_many_ids_is_400(self, client):
        ids = ",".join(str(index) for index in range(1, 22))
        assert client.get(f"/api/compare?ids={ids}").status_code == 400


class TestExportValidation:
    def test_export_invalid_days_is_400(self, client):
        assert client.get("/api/export/excel?days=abc").status_code == 400

    def test_export_unknown_marketplace_is_400(self, client):
        assert client.get("/api/export/excel?marketplace=bogus").status_code == 400
