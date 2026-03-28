"""Dashboard sandbox runner for the SEO report dashboard.

Manages a Daytona sandbox that serves the report dashboard from
t0asty/daytona-market-research. The sandbox clones the repo, builds
the frontend, uploads finding files, and serves the web UI.
"""

import asyncio
import logging
import os
from pathlib import Path

from daytona_sdk import (
    CreateSandboxFromSnapshotParams,
    Daytona,
    DaytonaConfig,
    FileUpload,
)

logger = logging.getLogger(__name__)

# Module-level state tracking the running dashboard sandbox
_dashboard_state: dict = {"sandbox": None, "sandbox_id": None, "preview_url": None}


def _get_daytona() -> Daytona:
    """Create a Daytona client from environment variables."""
    return Daytona(DaytonaConfig(
        api_key=os.environ["DAYTONA_API_KEY"],
        api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
        target=os.environ.get("DAYTONA_TARGET", "us"),
    ))


async def start_dashboard(findings_dir: Path) -> dict:
    """Create a Daytona sandbox, deploy the dashboard, and upload findings.

    Returns {"sandbox_id": ..., "preview_url": ..., "status": "running"}.
    """
    if _dashboard_state["sandbox"] is not None:
        logger.warning("Dashboard already running (sandbox=%s)", _dashboard_state["sandbox_id"])
        return {
            "sandbox_id": _dashboard_state["sandbox_id"],
            "preview_url": _dashboard_state["preview_url"],
            "status": "running",
        }

    daytona = _get_daytona()

    # 1. Create sandbox
    sandbox = await asyncio.to_thread(
        daytona.create,
        CreateSandboxFromSnapshotParams(
            snapshot=os.environ.get("DASHBOARD_SNAPSHOT", "dashboard-v2"),
            language="python",
            env_vars={"FINDINGS_FIXTURES_DIR": "/app/findings"},
            labels={"service": "report-dashboard", "platform": "openclaw"},
            auto_stop_interval=0,
        ),
        timeout=180,
    )
    logger.info("Dashboard sandbox %s created", sandbox.id)

    try:
        # 2. Clone repo (feat branch)
        await asyncio.to_thread(
            sandbox.process.exec,
            "git clone -b feat/daytona-seo-pipeline https://github.com/t0asty/daytona-market-research /app/repo",
            timeout=120,
        )

        # 3. Install Python deps
        await asyncio.to_thread(
            sandbox.process.exec,
            "cd /app/repo && pip install -e '.[web]'",
            cwd="/app/repo",
            timeout=180,
        )

        # 4. Build frontend
        await asyncio.to_thread(
            sandbox.process.exec,
            "cd /app/repo/frontend && npm install && npm run build",
            cwd="/app/repo/frontend",
            timeout=180,
        )

        # 5. Create findings dir and upload findings
        await asyncio.to_thread(sandbox.process.exec, "mkdir -p /app/findings")
        files = [
            FileUpload(source=f.read_bytes(), destination=f"/app/findings/{f.name}")
            for f in findings_dir.glob("*.finding.json")
        ]
        if files:
            await asyncio.to_thread(sandbox.fs.upload_files, files)
            logger.info("Uploaded %d finding files", len(files))

        # 6. Start server in background
        await asyncio.to_thread(
            sandbox.process.exec,
            "cd /app/repo && nohup python -m report_gen.web --host 0.0.0.0 --port 8000 > /tmp/server.log 2>&1 &",
            timeout=10,
        )

        # 7. Wait for server to be ready
        for _ in range(15):
            try:
                result = await asyncio.to_thread(
                    sandbox.process.exec,
                    "curl -sf http://localhost:8000/api/health",
                    timeout=5,
                )
                if result.exit_code == 0:
                    break
            except Exception:
                pass
            await asyncio.sleep(2)

        # 8. Get preview URL
        preview = await asyncio.to_thread(sandbox.get_preview_link, 8000)
        preview_url = str(preview.url) if hasattr(preview, "url") else str(preview)

        _dashboard_state["sandbox"] = sandbox
        _dashboard_state["sandbox_id"] = sandbox.id
        _dashboard_state["preview_url"] = preview_url

        logger.info("Dashboard live at %s (sandbox=%s)", preview_url, sandbox.id)
        return {
            "sandbox_id": sandbox.id,
            "preview_url": preview_url,
            "status": "running",
        }

    except Exception:
        # Clean up sandbox on setup failure
        logger.exception("Dashboard setup failed, removing sandbox %s", sandbox.id)
        try:
            await asyncio.to_thread(daytona.delete, sandbox)
        except Exception:
            pass
        raise


async def sync_findings(findings_dir: Path) -> bool:
    """Upload latest *.finding.json files to the running dashboard sandbox.

    Returns True if files were synced, False if no dashboard is running.
    """
    sandbox = _dashboard_state["sandbox"]
    if sandbox is None:
        logger.warning("sync_findings called but no dashboard is running")
        return False

    files = [
        FileUpload(source=f.read_bytes(), destination=f"/app/findings/{f.name}")
        for f in findings_dir.glob("*.finding.json")
    ]
    if files:
        await asyncio.to_thread(sandbox.fs.upload_files, files)
        logger.info("Synced %d finding files to dashboard", len(files))
    return True


async def get_dashboard_status() -> dict:
    """Return current dashboard state."""
    if _dashboard_state["sandbox"] is None:
        return {"sandbox_id": None, "preview_url": None, "status": "stopped"}
    return {
        "sandbox_id": _dashboard_state["sandbox_id"],
        "preview_url": _dashboard_state["preview_url"],
        "status": "running",
    }


async def get_pdf_report() -> bytes | None:
    """Trigger report merge and download PDF from dashboard sandbox.

    Calls the dashboard's SSE run endpoint to merge findings and render
    the report, waits for completion, then downloads the PDF.
    """
    sandbox = _dashboard_state["sandbox"]
    if sandbox is None:
        logger.warning("get_pdf_report called but no dashboard is running")
        return None

    # Trigger the run (SSE endpoint merges findings + renders markdown)
    await asyncio.to_thread(
        sandbox.process.exec,
        "curl -sf http://localhost:8000/api/run/stream > /dev/null 2>&1",
        timeout=120,
    )

    # Wait for report to finish (poll for up to 60s)
    for _ in range(30):
        check = await asyncio.to_thread(
            sandbox.process.exec,
            "curl -sf http://localhost:8000/api/report",
            timeout=5,
        )
        if check.exit_code == 0 and '"ready": true' in (check.result or ""):
            break
        await asyncio.sleep(2)

    # Download PDF
    result = await asyncio.to_thread(
        sandbox.process.exec,
        "curl -sf http://localhost:8000/api/report.pdf -o /tmp/report.pdf",
        timeout=60,
    )
    if result.exit_code != 0:
        logger.warning("PDF download failed: %s", result.result)
        return None

    # Read PDF bytes from sandbox filesystem
    try:
        pdf_content = await asyncio.to_thread(sandbox.fs.download_file, "/tmp/report.pdf")
        logger.info("PDF report downloaded (%d bytes)", len(pdf_content))
        return pdf_content
    except Exception as exc:
        logger.warning("PDF file read failed: %s", exc)
        return None


async def stop_dashboard() -> None:
    """Stop and delete the dashboard sandbox."""
    sandbox = _dashboard_state["sandbox"]
    if sandbox is None:
        logger.info("stop_dashboard called but no dashboard is running")
        return

    daytona = _get_daytona()
    try:
        await asyncio.to_thread(daytona.delete, sandbox)
        logger.info("Dashboard sandbox %s deleted", _dashboard_state["sandbox_id"])
    finally:
        _dashboard_state["sandbox"] = None
        _dashboard_state["sandbox_id"] = None
        _dashboard_state["preview_url"] = None
