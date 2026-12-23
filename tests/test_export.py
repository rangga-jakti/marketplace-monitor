"""Excel export tests against an isolated SQLite database."""

import pytest
from openpyxl import load_workbook

import exports.excel_export as excel_export
from conftest import make_product


@pytest.fixture
def export_dir(tmp_path, session_factory, monkeypatch):
    factory, _engine = session_factory
    monkeypatch.setattr(excel_export, "SessionLocal", factory)
    monkeypatch.setattr(excel_export, "EXPORT_DIR", tmp_path)
    return tmp_path


def test_export_writes_plain_marketplace_value(export_dir, db_session):
    make_product(db_session, "Widget", prices=[(0, 90_000)])

    filepath = excel_export.export_products_to_excel(days=30)
    assert filepath is not None

    workbook = load_workbook(filepath)
    sheet = workbook["Price History"]
    # Header row, then the single data row. Marketplace is column B.
    assert sheet.cell(row=2, column=1).value == "Widget"
    assert sheet.cell(row=2, column=2).value == "tokopedia"
    assert sheet.cell(row=2, column=5).value == 90_000
    assert "Summary" in workbook.sheetnames
    assert "Analysis" in workbook.sheetnames


def test_export_no_data_returns_none(export_dir):
    assert excel_export.export_products_to_excel(days=30) is None


def test_export_filename_cannot_escape_export_dir(export_dir, db_session):
    make_product(db_session, "Widget", prices=[(0, 90_000)])

    filepath = excel_export.export_products_to_excel(
        days=30, filename="../escape.xlsx"
    )
    assert filepath is not None
    assert str(export_dir) in filepath
    assert (export_dir / "escape.xlsx").exists()
