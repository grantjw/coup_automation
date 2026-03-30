"""macOS native notifications via osascript."""
from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)


def send_notification(*, title: str, message: str, subtitle: str = "") -> None:
    """Send a macOS notification using osascript."""
    # Escape double quotes for AppleScript
    title_esc = title.replace('"', '\\"')
    message_esc = message.replace('"', '\\"')
    subtitle_esc = subtitle.replace('"', '\\"')

    script = f'display notification "{message_esc}" with title "{title_esc}"'
    if subtitle_esc:
        script += f' subtitle "{subtitle_esc}"'

    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=10,
        )
        log.info("notification sent: %s — %s", title, message)
    except Exception as e:
        log.error("failed to send notification: %s", e)


def notify_price_change(*, item_name: str, old_price: str, new_price: str) -> None:
    """Send a price change notification."""
    send_notification(
        title="B2B Price Change",
        subtitle=item_name,
        message=f"{old_price} → {new_price}",
    )


def notify_item_missing(*, item_name: str, vendor_name: str, last_price: str) -> None:
    """Send an urgent notification when an item disappears from vendor listing."""
    send_notification(
        title="ALERT: Item Disappeared!",
        subtitle=f"{vendor_name} — {item_name}",
        message=f"Last price: {last_price}. Vendor may delist or reprice!",
    )
