from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side
)
from openpyxl.utils import get_column_letter
from loguru import logger

from models.database import SessionLocal, Product, PriceHistory, utcnow_naive

# Anchor exports to this package directory, not the process working
# directory, so reports land in the same place however the app is started.
EXPORT_DIR = Path(__file__).resolve().parent
EXPORT_DIR.mkdir(exist_ok=True)

# Colors
HEADER_COLOR = "1E3A5F"
ACCENT_COLOR = "2980B9"
TOKOPEDIA_COLOR = "00AA5B"
SHOPEE_COLOR = "EE4D2D"
AMAZON_COLOR = "FF9900"
ALT_ROW_COLOR = "F0F4F8"


def _header_style():
    return {
        "font": Font(bold=True, color="FFFFFF", size=11),
        "fill": PatternFill("solid", fgColor=HEADER_COLOR),
        "alignment": Alignment(horizontal="center", vertical="center", wrap_text=True),
    }


def _apply_border(cell, style="thin"):
    s = Side(style=style)
    cell.border = Border(left=s, right=s, top=s, bottom=s)


def export_products_to_excel(
    marketplace: str = None,
    days: int = 30,
    filename: str = None
) -> str:
    """
    Export price history to a styled Excel workbook.
    Returns the filepath of the generated file.
    """
    db = SessionLocal()
    try:
        # Build query
        cutoff = utcnow_naive() - timedelta(days=max(1, days))
        query = db.query(
            Product.name,
            Product.marketplace,
            Product.url,
            Product.brand,
            PriceHistory.price,
            PriceHistory.original_price,
            PriceHistory.discount_percentage,
            PriceHistory.rating,
            PriceHistory.review_count,
            PriceHistory.sold_count,
            PriceHistory.seller_name,
            PriceHistory.seller_location,
            PriceHistory.scraped_at
        ).join(PriceHistory, Product.id == PriceHistory.product_id)\
         .filter(PriceHistory.scraped_at >= cutoff)

        if marketplace:
            query = query.filter(Product.marketplace == marketplace)

        rows = query.order_by(PriceHistory.scraped_at.desc()).all()

        if not rows:
            logger.warning("No data to export")
            return None

        # Marketplace comes back as an enum; store its plain value so the
        # sheet shows "tokopedia" instead of "MarketplaceEnum.TOKOPEDIA".
        rows = [
            (row[0], getattr(row[1], "value", row[1])) + tuple(row[2:])
            for row in rows
        ]
        df = pd.DataFrame(rows, columns=[
            "Product Name", "Marketplace", "URL", "Brand",
            "Price", "Original Price", "Discount %",
            "Rating", "Reviews", "Sold", "Seller", "Location", "Scraped At"
        ])

        # Filename
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        # Basename only: a caller-supplied name must not escape EXPORT_DIR.
        filename = Path(filename).name if filename else f"price_report_{ts}.xlsx"
        filepath = EXPORT_DIR / filename

        wb = Workbook()

        # === Sheet 1: All Data ===
        _write_data_sheet(wb.active, df)
        wb.active.title = "Price History"

        # === Sheet 2: Summary by Marketplace ===
        ws_summary = wb.create_sheet("Summary")
        _write_summary_sheet(ws_summary, df)

        # === Sheet 3: Price Analysis ===
        ws_analysis = wb.create_sheet("Analysis")
        _write_analysis_sheet(ws_analysis, df)

        wb.save(filepath)
        logger.success(f"Excel exported: {filepath}")
        return str(filepath)

    finally:
        db.close()


def _write_data_sheet(ws, df: pd.DataFrame):
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 30

    headers = list(df.columns)
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        for key, val in _header_style().items():
            setattr(cell, key, val)
        _apply_border(cell)
        ws.column_dimensions[get_column_letter(col_idx)].width = 18

    # Wider columns for name and URL
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["C"].width = 50

    for row_idx, row in enumerate(df.itertuples(index=False), 2):
        fill_color = ALT_ROW_COLOR if row_idx % 2 == 0 else "FFFFFF"
        fill = PatternFill("solid", fgColor=fill_color)

        for col_idx, value in enumerate(row, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.fill = fill
            cell.alignment = Alignment(vertical="center")
            _apply_border(cell, "hair")

            # Price formatting
            if col_idx in (5, 6):  # Price columns
                marketplace = str(row[1]).lower()
                if marketplace == "amazon":
                    cell.number_format = '"$"#,##0.00'
                else:
                    cell.number_format = '"Rp"#,##0'

            # Discount % formatting
            if col_idx == 7 and value:
                cell.number_format = '0.0"%"'

            # Marketplace color coding
            if col_idx == 2:
                mkt = str(value).lower()
                colors = {
                    "tokopedia": TOKOPEDIA_COLOR,
                    "shopee": SHOPEE_COLOR,
                    "amazon": AMAZON_COLOR,
                }
                if mkt in colors:
                    cell.font = Font(color=colors[mkt], bold=True)


def _write_summary_sheet(ws, df: pd.DataFrame):
    ws.freeze_panes = "A2"

    # Summary by marketplace
    summary = df.groupby("Marketplace").agg(
        Products=("Product Name", "nunique"),
        Total_Records=("Price", "count"),
        Avg_Price=("Price", "mean"),
        Min_Price=("Price", "min"),
        Max_Price=("Price", "max"),
        Avg_Discount=("Discount %", "mean"),
        Avg_Rating=("Rating", "mean"),
    ).reset_index()

    headers = ["Marketplace", "Products", "Records", "Avg Price", "Min Price", "Max Price", "Avg Discount %", "Avg Rating"]
    ws.row_dimensions[1].height = 30

    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        for key, val in _header_style().items():
            setattr(cell, key, val)
        ws.column_dimensions[get_column_letter(col_idx)].width = 18

    for row_idx, row in enumerate(summary.itertuples(index=False), 2):
        for col_idx, val in enumerate(row, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=round(val, 2) if isinstance(val, float) else val)
            cell.alignment = Alignment(horizontal="center")
            if col_idx in (4, 5, 6):
                cell.number_format = '"Rp"#,##0'
            if col_idx == 7:
                cell.number_format = '0.0"%"'
            if col_idx == 8:
                cell.number_format = '0.00'


def _write_analysis_sheet(ws, df: pd.DataFrame):
    """Top deals - products with highest discounts."""
    ws["A1"] = "Top Deals (Highest Discounts)"
    ws["A1"].font = Font(bold=True, size=14, color=HEADER_COLOR)

    top_deals = df[df["Discount %"] > 0].sort_values("Discount %", ascending=False).head(20)

    headers = ["Product", "Marketplace", "Price", "Original Price", "Discount %", "Rating"]
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=3, column=col_idx, value=h)
        for key, val in _header_style().items():
            setattr(cell, key, val)
        ws.column_dimensions[get_column_letter(col_idx)].width = 22

    ws.column_dimensions["A"].width = 45

    for row_idx, row in enumerate(top_deals.itertuples(index=False), 4):
        data = [row[0], row[1], row[4], row[5], row[6], row[7]]
        for col_idx, val in enumerate(data, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = Alignment(vertical="center")
            if col_idx in (3, 4):
                cell.number_format = '"Rp"#,##0'
            if col_idx == 5:
                cell.number_format = '0.0"%"'
                if val and val > 30:
                    cell.font = Font(color="C0392B", bold=True)


def generate_daily_report() -> str:
    """Generate the daily scheduled report."""
    filename = f"daily_report_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return export_products_to_excel(days=1, filename=filename)
