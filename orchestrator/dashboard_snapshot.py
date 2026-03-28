"""Dashboard Daytona snapshot creation.

Creates a snapshot pre-loaded with Node.js, Python, Playwright, and Chromium
for the report dashboard. This makes start_dashboard() faster by avoiding
runtime installation of dependencies.

Usage:
    python dashboard_snapshot.py
"""

import logging
import os

from daytona_sdk import (
    CreateSnapshotParams,
    Daytona,
    DaytonaConfig,
    Image,
    Resources,
)

logger = logging.getLogger(__name__)


async def create_dashboard_snapshot(
    snapshot_name: str | None = None,
) -> None:
    """Create the dashboard snapshot in Daytona Cloud.

    Pre-installs Node.js, npm, Python web deps, Playwright, and Chromium
    so dashboard sandbox creation is fast.
    """
    snapshot_name = snapshot_name or os.environ.get("DASHBOARD_SNAPSHOT", "dashboard-v2")

    daytona = Daytona(DaytonaConfig(
        api_key=os.environ["DAYTONA_API_KEY"],
        api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
        target=os.environ.get("DAYTONA_TARGET", "us"),
    ))

    image = (
        Image.debian_slim("3.12")
        .run_commands(
            "apt-get update && apt-get install -y --no-install-recommends "
            "nodejs npm git curl chromium",
            "pip install pydantic markdown playwright",
            "playwright install chromium",
        )
        .workdir("/app")
    )

    logger.info("Creating dashboard snapshot '%s'...", snapshot_name)
    daytona.snapshot.create(
        CreateSnapshotParams(
            name=snapshot_name,
            image=image,
            resources=Resources(cpu=2, memory=4, disk=10),
        ),
        on_logs=lambda chunk: logger.info("  %s", chunk.rstrip()),
    )
    logger.info("Dashboard snapshot '%s' created successfully.", snapshot_name)


if __name__ == "__main__":
    import asyncio

    logging.basicConfig(level=logging.INFO)
    asyncio.run(create_dashboard_snapshot())
