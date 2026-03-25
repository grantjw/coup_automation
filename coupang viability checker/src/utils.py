"""Shared utilities: delays, user agents, logging, browser context creation."""

import random
import asyncio
import logging
import os
from datetime import datetime

from src.config import VIEWPORT, LOCALE, TIMEZONE, LOG_DIR


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
]


async def random_delay(min_s: float, max_s: float):
    """Sleep for a random duration to mimic human behavior."""
    delay = random.uniform(min_s, max_s)
    await asyncio.sleep(delay)


def get_random_user_agent() -> str:
    """Return a random realistic desktop Chrome user agent string."""
    return random.choice(USER_AGENTS)


def setup_logging(name: str = "viability_checker") -> logging.Logger:
    """Configure file + console logging with timestamps."""
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # Console handler (INFO level)
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"
    ))
    logger.addHandler(console)

    # File handler (DEBUG level)
    log_file = os.path.join(
        LOG_DIR, f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    )
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    ))
    logger.addHandler(file_handler)

    return logger


async def create_incognito_context(browser):
    """Create a fresh browser context with no cookies, no cache,
    realistic viewport, and a random user agent."""
    context = await browser.new_context(
        viewport=VIEWPORT,
        user_agent=get_random_user_agent(),
        locale=LOCALE,
        timezone_id=TIMEZONE,
        java_script_enabled=True,
    )
    return context


def now_iso() -> str:
    """Return current time as ISO 8601 string."""
    return datetime.now().isoformat()
