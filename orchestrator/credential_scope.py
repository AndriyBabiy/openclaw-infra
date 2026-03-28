"""Per-role credential scoping for Daytona sandboxes.

Defines which credentials each agent role receives in its sandbox.
DAYTONA_API_KEY and JENTIC_AGENT_KEY are NEVER included in any scope —
those stay with the orchestrator and Jentic Mini respectively.
"""

from typing import Any

# Keys that must never be passed to any sandbox
_BLOCKED_KEYS = frozenset({
    "DAYTONA_API_KEY",
    "DAYTONA_API_URL",
    "DAYTONA_TARGET",
    "JENTIC_AGENT_KEY",
    "MM_DB_PASS",
})

CREDENTIAL_SCOPES: dict[str, dict[str, Any]] = {
    "dev": {
        # Dev agent: LLM access for code generation
        "include": ["OPENROUTER_API_KEY"],
        "static": {
            "NODE_ENV": "development",
            "AGENT_ROLE": "dev",
        },
    },
    "qa": {
        # QA agent: LLM access for test analysis
        "include": ["OPENROUTER_API_KEY"],
        "static": {
            "NODE_ENV": "test",
            "AGENT_ROLE": "qa",
        },
    },
    "ops": {
        # Ops agent: LLM access for operational tasks
        "include": ["OPENROUTER_API_KEY"],
        "static": {
            "AGENT_ROLE": "ops",
        },
    },
    "pm": {
        # PM agent: LLM access for planning
        "include": ["OPENROUTER_API_KEY"],
        "static": {
            "AGENT_ROLE": "pm",
        },
    },
    "seo": {
        # SEO agent: web scraping only, no API keys needed
        "include": [],
        "static": {
            "AGENT_ROLE": "seo",
        },
    },
    "marketing": {
        # Marketing agent: mock data, no API keys needed
        "include": [],
        "static": {
            "AGENT_ROLE": "marketing",
        },
    },
}


def get_scoped_env(
    role: str,
    credentials: dict[str, str],
    task_id: str | None = None,
) -> dict[str, str]:
    """Build the environment variables for a sandbox based on agent role.

    Args:
        role: Agent role (dev, qa, ops, pm).
        credentials: Full credential dict fetched from Jentic Mini.
        task_id: Optional task/ticket ID for traceability.

    Returns:
        Filtered env vars dict safe to inject into a Daytona sandbox.

    Raises:
        ValueError: If the role is not recognized.
    """
    scope = CREDENTIAL_SCOPES.get(role)
    if scope is None:
        raise ValueError(
            f"Unknown agent role: '{role}'. "
            f"Valid roles: {list(CREDENTIAL_SCOPES.keys())}"
        )

    env: dict[str, str] = {}

    # Add requested credentials (filtered through blocklist)
    for key in scope["include"]:
        if key in _BLOCKED_KEYS:
            continue
        value = credentials.get(key)
        if value:
            env[key] = value

    # Add static per-role values
    env.update(scope["static"])

    # Add task context if provided
    if task_id:
        env["TASK_ID"] = task_id

    return env
