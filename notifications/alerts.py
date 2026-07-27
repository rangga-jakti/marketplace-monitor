import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

import httpx
from loguru import logger

from config.settings import config
from scheduler.celery_app import celery_app


def _format_price(price: float, marketplace: str) -> str:
    if marketplace == "amazon":
        return f"${price:,.2f}"
    return f"Rp{price:,.0f}"


@celery_app.task
def send_price_alert(
    product_name: str,
    marketplace: str,
    current_price: float,
    threshold: float,
    product_url: str,
    alert_type: str = "price_drop"
):
    """Send price drop alert via Telegram and/or Email."""
    price_str = _format_price(current_price, marketplace)
    threshold_str = _format_price(threshold, marketplace)

    message = (
        f"🔔 *Price Alert — {marketplace.title()}*\n\n"
        f"📦 {product_name[:100]}\n\n"
        f"💰 Current Price: *{price_str}*\n"
        f"🎯 Your Target: {threshold_str}\n\n"
        f"🛒 [View Product]({product_url})\n\n"
        f"_Alert triggered at {datetime.now().strftime('%Y-%m-%d %H:%M')} WIB_"
    )

    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        _send_telegram(message)

    if config.SMTP_USER and config.ALERT_EMAIL:
        _send_email(
            subject=f"[Price Drop] {product_name[:60]} — {price_str}",
            body=message.replace("*", "").replace("_", "")
        )


def _send_telegram(message: str):
    try:
        url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": config.TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
            "disable_web_page_preview": False,
        }
        resp = httpx.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        logger.success(f"Telegram alert sent")
    except Exception as e:
        logger.error(f"Telegram alert failed: {e}")


def _send_email(subject: str, body: str):
    try:
        msg = MIMEMultipart()
        msg["From"] = config.SMTP_USER
        msg["To"] = config.ALERT_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as smtp:
            smtp.starttls()
            smtp.login(config.SMTP_USER, config.SMTP_PASS)
            smtp.sendmail(config.SMTP_USER, config.ALERT_EMAIL, msg.as_string())

        logger.success(f"Email alert sent to {config.ALERT_EMAIL}")
    except Exception as e:
        logger.error(f"Email alert failed: {e}")
