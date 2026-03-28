"""Daytona snapshot creation helper.

Creates pre-built agent snapshots with common dev tools installed.
Called during VPS setup (scripts/setup.sh) to prepare fast sandbox creation.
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


async def create_default_snapshot(
    snapshot_name: str = "openclaw-agent-v1",
) -> None:
    """Create the default agent snapshot in Daytona Cloud.

    Reads Daytona credentials from environment variables, then creates
    a snapshot with Python, Node.js, and common dev tools pre-installed.

    Args:
        snapshot_name: Name for the snapshot (must be unique per org).
    """
    daytona = Daytona(DaytonaConfig(
        api_key=os.environ["DAYTONA_API_KEY"],
        api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
        target=os.environ.get("DAYTONA_TARGET", "us"),
    ))

    image = (
        Image.debian_slim("3.12")
        .run_commands(
            "apt-get update && apt-get install -y --no-install-recommends "
            "nodejs npm git curl jq",
            "npm install -g typescript tsx",
        )
        .pip_install(["pytest", "ruff", "httpx"])
        .workdir("/home/daytona")
    )

    logger.info("Creating snapshot '%s'...", snapshot_name)
    daytona.snapshot.create(
        CreateSnapshotParams(
            name=snapshot_name,
            image=image,
            resources=Resources(cpu=2, memory=4, disk=10),
        ),
        on_logs=lambda chunk: logger.info("  %s", chunk.rstrip()),
    )
    logger.info("Snapshot '%s' created successfully.", snapshot_name)


if __name__ == "__main__":
    import asyncio

    logging.basicConfig(level=logging.INFO)
    asyncio.run(create_default_snapshot())
