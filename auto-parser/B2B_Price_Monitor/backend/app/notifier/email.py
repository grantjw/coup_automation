"""Email notifications for price changes."""
from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.config import settings

log = logging.getLogger(__name__)


def _is_configured() -> bool:
    return bool(settings.smtp_host and settings.email_to)


def notify_price_change(*, item_name: str, old_price: str, new_price: str) -> None:
    if not _is_configured():
        return

    sender = settings.email_from or settings.smtp_user
    recipients = [addr.strip() for addr in settings.email_to.split(",") if addr.strip()]
    if not recipients:
        return

    subject = f"Price Change: {item_name}"

    html = f"""\
<div style="font-family: -apple-system, sans-serif; max-width: 480px; margin: 0 auto; padding: 20px;">
  <h2 style="color: #1a1a1a; margin-bottom: 4px;">Price Change Detected</h2>
  <p style="color: #666; margin-top: 0;">{item_name}</p>
  <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
    <tr>
      <td style="padding: 8px 12px; background: #fee; color: #c00; border-radius: 4px 4px 0 0;">
        Old: <strong>{old_price}</strong>
      </td>
    </tr>
    <tr>
      <td style="padding: 8px 12px; background: #efe; color: #060; border-radius: 0 0 4px 4px;">
        New: <strong>{new_price}</strong>
      </td>
    </tr>
  </table>
  <p style="color: #999; font-size: 12px;">
    <a href="http://localhost:{settings.server_port}" style="color: #0066cc;">Open Dashboard</a>
  </p>
</div>"""

    plain = f"Price Change: {item_name}\nOld: {old_price}\nNew: {new_price}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(sender, recipients, msg.as_string())
        log.info("email sent to %s: %s", recipients, subject)
    except Exception as e:
        log.error("failed to send email: %s", e)


def notify_item_missing(*, item_name: str, vendor_name: str, last_price: str, detail: str) -> None:
    if not _is_configured():
        return

    sender = settings.email_from or settings.smtp_user
    recipients = [addr.strip() for addr in settings.email_to.split(",") if addr.strip()]
    if not recipients:
        return

    subject = f"ALERT: Item Disappeared — {item_name}"

    html = f"""\
<div style="font-family: -apple-system, sans-serif; max-width: 480px; margin: 0 auto; padding: 20px;">
  <h2 style="color: #cc0000; margin-bottom: 4px;">Item Disappeared from Vendor</h2>
  <p style="color: #666; margin-top: 0;">This item is no longer on the vendor's listing. The vendor may be about to delist or reprice it.</p>
  <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Item:</strong> {item_name}
      </td>
    </tr>
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Vendor:</strong> {vendor_name}
      </td>
    </tr>
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Last Known Price:</strong> {last_price}
      </td>
    </tr>
  </table>
  <details style="margin: 16px 0;">
    <summary style="cursor: pointer; color: #666; font-size: 13px;">Available items from vendor</summary>
    <pre style="background: #f5f5f5; padding: 12px; border-radius: 4px; font-size: 11px; overflow-x: auto; white-space: pre-wrap;">{detail}</pre>
  </details>
  <p style="color: #999; font-size: 12px;">
    <a href="http://localhost:{settings.server_port}" style="color: #cc0000; font-weight: bold;">Open Dashboard</a>
  </p>
</div>"""

    plain = f"ALERT: Item Disappeared\\nItem: {item_name}\\nVendor: {vendor_name}\\nLast Price: {last_price}\\n\\nDetail: {detail}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(sender, recipients, msg.as_string())
        log.info("item-missing email sent to %s: %s", recipients, subject)
    except Exception as e:
        log.error("failed to send item-missing email: %s", e)
