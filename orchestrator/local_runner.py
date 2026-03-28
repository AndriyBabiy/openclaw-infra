"""Local Docker container runner for SEO agent stages.

Runs agent scripts in local Docker containers on the VPS instead of
Daytona Cloud sandboxes. Provides full internet access for web scraping
while maintaining container isolation.

Strategy: The orchestrator creates sibling containers via Docker socket.
Scripts are mounted from the host's seo-agents directory. Input data is
written to a host-accessible temp dir via a tiny Alpine helper container.
"""

import asyncio
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SEO_IMAGE = os.environ.get("SEO_LOCAL_IMAGE", "seo-agent-local")
HOST_SCRIPTS_DIR = os.environ.get("HOST_SCRIPTS_DIR", "/opt/openclaw-infra/seo-agents")
HOST_MARKETING_SCRIPTS_DIR = os.environ.get("HOST_MARKETING_SCRIPTS_DIR", "/opt/openclaw-infra/marketing-agents")
HOST_WORK_BASE = "/tmp/seo-work"


async def _write_input_to_host(client, host_dir: str, input_data: dict) -> None:
    """Write input.json to a host path using a helper container with base64."""
    import base64

    input_json = json.dumps(input_data)
    b64 = base64.b64encode(input_json.encode()).decode()
    await asyncio.to_thread(
        client.containers.run,
        "alpine:3.19",
        command=["sh", "-c", f"mkdir -p {host_dir} && echo '{b64}' | base64 -d > {host_dir}/input.json"],
        volumes={"/tmp": {"bind": "/tmp", "mode": "rw"}},
        remove=True,
    )


async def run_local_stage(
    stage_name: str,
    script_dir: Path,
    input_data: dict[str, Any],
    findings_dir: Path,
    host_scripts_dir: str | None = None,
) -> dict[str, Any] | None:
    """Run a single agent stage in a local Docker container.

    Args:
        stage_name: Name of the stage (matches Python script filename).
        script_dir: Container-side path to the scripts directory.
        input_data: Input configuration to write as input.json.
        findings_dir: Where to write the output finding JSON.
        host_scripts_dir: Host-side path to mount as /scripts. Defaults to HOST_SCRIPTS_DIR.

    Returns the AgentFinding dict on success, None on failure.
    """
    import docker

    script_path = script_dir / f"{stage_name}.py"
    if not script_path.exists():
        logger.error("Script not found: %s", script_path)
        return None

    resolved_host_dir = host_scripts_dir or HOST_SCRIPTS_DIR
    agent_role = "marketing" if host_scripts_dir == HOST_MARKETING_SCRIPTS_DIR else "seo"

    client = docker.from_env()
    run_id = uuid.uuid4().hex[:8]
    host_work = f"{HOST_WORK_BASE}/{stage_name}-{run_id}"

    container = None
    try:
        # Write input.json to host-accessible path and verify
        await _write_input_to_host(client, host_work, input_data)

        # Verify the file was written correctly
        verify = await asyncio.to_thread(
            client.containers.run,
            "alpine:3.19",
            command=["cat", f"{host_work}/input.json"],
            volumes={"/tmp": {"bind": "/tmp", "mode": "ro"}},
            remove=True,
        )
        logger.debug("input.json content: %s", verify.decode()[:100])

        # Run the agent script with scripts mounted read-only from host
        container = await asyncio.to_thread(
            client.containers.run,
            SEO_IMAGE,
            command=f"python /scripts/{stage_name}.py",
            volumes={
                resolved_host_dir: {"bind": "/scripts", "mode": "ro"},
                host_work: {"bind": "/work", "mode": "rw"},
            },
            environment={
                "AGENT_ROLE": agent_role,
                "STAGE": stage_name,
                "PYTHONPATH": "/scripts",
            },
            working_dir="/work",
            detach=True,
            network_mode="bridge",
            mem_limit="512m",
            cpu_period=100000,
            cpu_quota=100000,
        )

        logger.info("Container %s started for stage '%s'", container.short_id, stage_name)

        result = await asyncio.to_thread(container.wait, timeout=300)
        exit_code = result.get("StatusCode", -1)
        raw = await asyncio.to_thread(container.logs, stdout=True, stderr=False)
        # Docker multiplexed logs have 8-byte headers per chunk.
        # Strip non-printable chars to get clean text.
        output = raw.decode("utf-8", errors="replace")
        # Remove any Docker stream header bytes (non-printable chars before JSON)
        lines = []
        for line in output.split("\n"):
            cleaned = line.lstrip("\x00\x01\x02\x03\x04\x05\x06\x07\x08")
            if cleaned:
                lines.append(cleaned)
        output = "\n".join(lines)

        if exit_code != 0:
            raise RuntimeError(f"Script exited with code {exit_code}: {output[:500]}")

        # Parse AgentFinding JSON from stdout.
        # The script outputs a single top-level JSON object.
        # Find the first '{' and parse from there to the end.
        output = output.strip()
        json_start = output.find("{")
        if json_start == -1:
            raise RuntimeError(f"No JSON found in output: {output[:200]}")

        # Parse the JSON object starting from the first '{'
        decoder = json.JSONDecoder()
        finding, _ = decoder.raw_decode(output, json_start)

        # Write finding to findings dir
        findings_dir.mkdir(parents=True, exist_ok=True)
        (findings_dir / f"{stage_name}.finding.json").write_text(json.dumps(finding, indent=2))

        logger.info("Stage '%s' completed: %s", stage_name, finding.get("headline", ""))
        return finding

    except Exception as exc:
        logger.error("Stage '%s' failed: %s", stage_name, exc)
        return None

    finally:
        if container:
            try:
                await asyncio.to_thread(container.remove, force=True)
            except Exception:
                pass
        # Clean up host work dir
        try:
            await asyncio.to_thread(
                client.containers.run,
                "alpine:3.19",
                command=["rm", "-rf", host_work],
                volumes={"/tmp": {"bind": "/tmp", "mode": "rw"}},
                remove=True,
            )
        except Exception:
            pass
