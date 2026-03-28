"""Jentic Mini credential vault client.

Retrieves credentials from Jentic Mini's direct credential endpoint.
The orchestrator authenticates with JENTIC_AGENT_KEY and requests
service-specific credentials that Jentic has vaulted from its environment.
"""

import os
import time
from typing import Any

import httpx

# In-process cache — only safe with a single uvicorn worker.
# If scaling to multiple workers, replace with shared cache or reduce TTL.
_CACHE: dict[str, tuple[dict[str, Any], float]] = {}
_CACHE_TTL_SECONDS = 300  # 5 minutes


class JenticClientError(Exception):
    """Raised when Jentic Mini credential retrieval fails."""


class JenticClient:
    def __init__(
        self,
        endpoint: str | None = None,
        agent_key: str | None = None,
    ):
        self.endpoint = (endpoint or os.environ.get("JENTIC_ENDPOINT", "")).rstrip("/")
        self.agent_key = agent_key or os.environ.get("JENTIC_AGENT_KEY", "")

        if not self.endpoint:
            raise JenticClientError(
                "JENTIC_ENDPOINT is not set. "
                "Configure it in docker-compose.yml environment."
            )
        if not self.agent_key:
            raise JenticClientError(
                "JENTIC_AGENT_KEY is empty. "
                "Set it in .env and ensure it reaches the orchestrator container."
            )

    async def get_credentials(self, service: str) -> dict[str, Any]:
        """Fetch credentials for a service from Jentic Mini's vault.

        Args:
            service: Service name (e.g. "daytona", "openrouter").

        Returns:
            Dict of credential key-value pairs for the requested service.

        Raises:
            JenticClientError: If Jentic Mini is unreachable or returns an error.
        """
        now = time.monotonic()
        cached = _CACHE.get(service)
        if cached and (now - cached[1]) < _CACHE_TTL_SECONDS:
            return cached[0]

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{self.endpoint}/credentials/{service}",
                    headers={"Authorization": f"Bearer {self.agent_key}"},
                )
                resp.raise_for_status()
                creds = resp.json()
                _CACHE[service] = (creds, now)
                return creds
        except httpx.ConnectError as exc:
            raise JenticClientError(
                f"Cannot reach Jentic Mini at {self.endpoint}: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise JenticClientError(
                f"Jentic Mini returned {exc.response.status_code} for "
                f"service '{service}': {exc.response.text}"
            ) from exc

    async def health(self) -> bool:
        """Check if Jentic Mini is reachable."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.endpoint}/health")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def clear_cache(self) -> None:
        """Clear the credential cache."""
        _CACHE.clear()
