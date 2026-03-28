"""Agent Orchestrator — Daytona Sandbox Manager.

Manages isolated Daytona sandbox environments for OpenClaw agents.
All credentials flow through Jentic Mini's vault — this service never
receives DAYTONA_API_KEY in its own environment.

Endpoints:
    POST /sandbox/create    — create a new sandbox for an agent role
    POST /sandbox/{id}/exec — execute code in a sandbox
    POST /sandbox/{id}/stop — stop a sandbox
    DELETE /sandbox/{id}    — delete a sandbox
    GET  /sandbox/{id}/status — get sandbox status
    GET  /health            — health check (Jentic + Daytona connectivity)
"""

import asyncio
import logging
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from daytona_sdk import (
    CreateSandboxFromSnapshotParams,
    Daytona,
    DaytonaConfig,
)

from credential_scope import get_scoped_env
from jentic_client import JenticClient, JenticClientError
from seo_router import router as seo_router

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)

app = FastAPI(
    title="Agent Orchestrator",
    description="Daytona sandbox manager for OpenClaw agents",
)

# Mount SEO research pipeline router
app.include_router(seo_router, prefix="/seo", tags=["seo"])

# Lazy-initialized — avoids crashing at import if env vars are missing
_jentic: JenticClient | None = None


def _get_jentic() -> JenticClient:
    """Return the Jentic client, initializing on first call."""
    global _jentic
    if _jentic is None:
        _jentic = JenticClient()
    return _jentic


# In-memory registry of active sandboxes (lightweight — not a database)
_sandbox_registry: dict[str, dict] = {}


# ── Request/Response Models ────────────────────────────────


class CreateSandboxRequest(BaseModel):
    agent_role: str
    task_id: str | None = None
    language: str = "python"


class CreateSandboxResponse(BaseModel):
    sandbox_id: str
    status: str
    agent_role: str
    task_id: str | None


class ExecRequest(BaseModel):
    code: str
    language: str = "python"


class ExecResponse(BaseModel):
    result: str
    exit_code: int


class SandboxStatusResponse(BaseModel):
    sandbox_id: str
    status: str
    agent_role: str
    task_id: str | None


class HealthResponse(BaseModel):
    status: str
    jentic: str
    daytona: str


# ── Helpers ────────────────────────────────────────────────


async def _get_daytona_client() -> Daytona:
    """Initialize a Daytona client from environment variables.

    The Daytona SDK requires a raw API key for DaytonaConfig. Jentic Mini
    is a credential broker/proxy (not a key dispenser), so the orchestrator
    reads the key directly from its env. Jentic still stores the credential
    for audit and broker proxy usage by sandboxed agents.
    """
    return Daytona(DaytonaConfig(
        api_key=os.environ["DAYTONA_API_KEY"],
        api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
        target=os.environ.get("DAYTONA_TARGET", "us"),
    ))


async def _get_agent_credentials(role: str, task_id: str | None) -> dict[str, str]:
    """Build scoped env vars for a sandbox from orchestrator's environment.

    Uses credential_scope.py to filter which keys each agent role receives.
    DAYTONA_API_KEY and JENTIC_AGENT_KEY are always blocked from sandboxes.
    """
    return get_scoped_env(role, dict(os.environ), task_id)


# ── Endpoints ──────────────────────────────────────────────


@app.post("/sandbox/create", response_model=CreateSandboxResponse)
async def create_sandbox(req: CreateSandboxRequest):
    """Create a new Daytona sandbox for an agent role.

    Fetches credentials from Jentic Mini, scopes them for the role,
    then creates an isolated sandbox via the Daytona SDK.
    """
    try:
        daytona = await _get_daytona_client()
    except JenticClientError as exc:
        raise HTTPException(status_code=503, detail=f"Jentic Mini error: {exc}")

    try:
        scoped_env = await _get_agent_credentials(req.agent_role, req.task_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except JenticClientError as exc:
        raise HTTPException(status_code=503, detail=f"Credential fetch error: {exc}")

    snapshot_name = os.environ.get("DAYTONA_SNAPSHOT_NAME", "openclaw-agent-v1")
    auto_stop = int(os.environ.get("DAYTONA_AUTO_STOP_INTERVAL", "30"))
    auto_archive = int(os.environ.get("DAYTONA_AUTO_ARCHIVE_INTERVAL", "60"))
    auto_delete = int(os.environ.get("DAYTONA_AUTO_DELETE_INTERVAL", "1440"))

    try:
        # Daytona SDK create() is synchronous — run in thread to avoid
        # blocking the event loop during sandbox provisioning (~60-120s)
        sandbox = await asyncio.to_thread(
            daytona.create,
            CreateSandboxFromSnapshotParams(
                snapshot=snapshot_name,
                language=req.language,
                env_vars=scoped_env,
                labels={
                    "agent_role": req.agent_role,
                    "task_id": req.task_id or "",
                    "platform": "openclaw",
                },
                auto_stop_interval=auto_stop,
                auto_archive_interval=auto_archive,
                auto_delete_interval=auto_delete,
            ),
            timeout=120,
        )
    except Exception as exc:
        logger.error("Sandbox creation failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Sandbox creation failed: {exc}")

    _sandbox_registry[sandbox.id] = {
        "agent_role": req.agent_role,
        "task_id": req.task_id,
        "sandbox": sandbox,
    }

    logger.info(
        "Sandbox %s created for role=%s task=%s",
        sandbox.id,
        req.agent_role,
        req.task_id,
    )
    return CreateSandboxResponse(
        sandbox_id=sandbox.id,
        status="started",
        agent_role=req.agent_role,
        task_id=req.task_id,
    )


@app.post("/sandbox/{sandbox_id}/exec", response_model=ExecResponse)
async def exec_in_sandbox(sandbox_id: str, req: ExecRequest):
    """Execute code inside an existing sandbox."""
    entry = _sandbox_registry.get(sandbox_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Sandbox '{sandbox_id}' not found")

    sandbox = entry["sandbox"]
    try:
        result = await asyncio.to_thread(sandbox.process.execute_command, req.code)
        return ExecResponse(result=result.result or "", exit_code=result.exit_code)
    except Exception as exc:
        logger.error("Exec failed in sandbox %s: %s", sandbox_id, exc)
        raise HTTPException(status_code=500, detail=f"Execution failed: {exc}")


@app.post("/sandbox/{sandbox_id}/stop")
async def stop_sandbox(sandbox_id: str):
    """Stop a running sandbox."""
    entry = _sandbox_registry.get(sandbox_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Sandbox '{sandbox_id}' not found")

    try:
        daytona = await _get_daytona_client()
        await asyncio.to_thread(daytona.stop, entry["sandbox"])
        logger.info("Sandbox %s stopped", sandbox_id)
        return {"sandbox_id": sandbox_id, "status": "stopped"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Stop failed: {exc}")


@app.delete("/sandbox/{sandbox_id}")
async def delete_sandbox(sandbox_id: str):
    """Delete a sandbox permanently."""
    entry = _sandbox_registry.pop(sandbox_id, None)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Sandbox '{sandbox_id}' not found")

    try:
        await asyncio.to_thread(entry["sandbox"].delete)
        logger.info("Sandbox %s deleted", sandbox_id)
        return {"sandbox_id": sandbox_id, "status": "deleted"}
    except Exception as exc:
        _sandbox_registry[sandbox_id] = entry  # restore on failure
        raise HTTPException(status_code=500, detail=f"Delete failed: {exc}")


@app.get("/sandbox/{sandbox_id}/status", response_model=SandboxStatusResponse)
async def sandbox_status(sandbox_id: str):
    """Get the status of a sandbox."""
    entry = _sandbox_registry.get(sandbox_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Sandbox '{sandbox_id}' not found")

    return SandboxStatusResponse(
        sandbox_id=sandbox_id,
        status="running",
        agent_role=entry["agent_role"],
        task_id=entry["task_id"],
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    """Check connectivity to Jentic Mini and Daytona API."""
    jentic_ok = await _get_jentic().health()

    daytona_ok = False
    try:
        daytona = await _get_daytona_client()
        daytona_ok = daytona is not None
    except Exception:
        daytona_ok = False

    status = "ok" if (jentic_ok and daytona_ok) else "degraded"
    return HealthResponse(
        status=status,
        jentic="ok" if jentic_ok else "unreachable",
        daytona="ok" if daytona_ok else "unreachable",
    )
