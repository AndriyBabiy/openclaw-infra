"""SEO Research API router.

Endpoints for triggering and monitoring SEO research pipelines.
"""

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from seo_pipeline import FINDINGS_DIR, get_task, list_tasks, run_seo_pipeline

logger = logging.getLogger(__name__)

router = APIRouter()


# ── Request/Response Models ────────────────────────────────


class SEOResearchRequest(BaseModel):
    domain: str
    seed_keywords: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    locale: str = "en-US"
    max_keywords: int = 50
    max_pages_crawl: int = 20
    channel_id: str | None = None  # Mattermost channel for threaded updates


class SEOResearchResponse(BaseModel):
    task_id: str
    status: str
    domain: str


class SEOTaskStatus(BaseModel):
    task_id: str
    domain: str
    status: str
    created_at: str
    completed_at: str | None = None
    stages: dict
    error: str | None = None
    dashboard_url: str | None = None


class SEOTaskListResponse(BaseModel):
    tasks: list[dict]


# ── Endpoints ──────────────────────────────────────────────


@router.post("/research", response_model=SEOResearchResponse)
async def start_research(req: SEOResearchRequest):
    """Kick off a full SEO research pipeline.

    Creates Daytona sandboxes for each research stage,
    executes agent scripts, and collects AgentFinding JSONs.
    """
    config = req.model_dump(exclude={"channel_id"})
    channel_id = req.channel_id

    # Run pipeline in background so the endpoint returns immediately
    task_ref: dict = {}

    async def _run():
        task = await run_seo_pipeline(config, channel_id=channel_id)
        task_ref["task"] = task

    background_task = asyncio.create_task(_run())

    # Wait briefly for task creation so we can return the task_id
    await asyncio.sleep(0.5)

    # Find the most recently created task for this domain
    all_tasks = list_tasks()
    matching = [t for t in all_tasks if t["domain"] == req.domain and t["status"] == "running"]
    if matching:
        latest = matching[-1]
        return SEOResearchResponse(
            task_id=latest["task_id"],
            status="running",
            domain=req.domain,
        )

    # If task hasn't been created yet, wait a bit more
    await asyncio.sleep(1.0)
    all_tasks = list_tasks()
    matching = [t for t in all_tasks if t["domain"] == req.domain]
    if matching:
        latest = matching[-1]
        return SEOResearchResponse(
            task_id=latest["task_id"],
            status=latest["status"],
            domain=req.domain,
        )

    raise HTTPException(status_code=500, detail="Pipeline failed to initialize")


@router.get("/research/{task_id}", response_model=SEOTaskStatus)
async def get_research_status(task_id: str):
    """Get status of an SEO research pipeline."""
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    data = task.to_dict()
    return SEOTaskStatus(**data)


@router.post("/research/{task_id}/cancel")
async def cancel_research(task_id: str):
    """Cancel a running SEO research pipeline."""
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    if task.status != "running":
        raise HTTPException(status_code=400, detail=f"Task is '{task.status}', not running")

    task.cancel()
    return {"task_id": task_id, "status": "cancelling"}


# ── Dashboard Management ─────────────────────────────────

class DashboardResponse(BaseModel):
    sandbox_id: str | None
    preview_url: str | None
    status: str

@router.post("/dashboard/start", response_model=DashboardResponse)
async def start_dashboard():
    """Start the report dashboard in a Daytona sandbox."""
    from dashboard_runner import start_dashboard as _start
    try:
        result = await _start(FINDINGS_DIR)
        return DashboardResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Dashboard start failed: {exc}")

@router.post("/dashboard/sync")
async def sync_dashboard():
    """Sync latest findings to the running dashboard sandbox."""
    from dashboard_runner import sync_findings
    ok = await sync_findings(FINDINGS_DIR)
    if not ok:
        raise HTTPException(status_code=503, detail="Dashboard not running or sync failed")
    return {"status": "synced"}

@router.get("/dashboard/status", response_model=DashboardResponse)
async def dashboard_status():
    """Get the current dashboard sandbox status and preview URL."""
    from dashboard_runner import get_dashboard_status
    result = await get_dashboard_status()
    return DashboardResponse(**result)


@router.get("/tasks", response_model=SEOTaskListResponse)
async def get_all_tasks():
    """List all SEO research tasks."""
    return SEOTaskListResponse(tasks=list_tasks())
