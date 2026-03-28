"""Mattermost notification client for pipeline status updates.

Supports two modes:
  1. Bot token API — posts to channels with thread support (preferred)
  2. Incoming webhook — simple fire-and-forget (fallback)
"""

import logging
import os

import httpx

logger = logging.getLogger(__name__)


class MattermostNotifier:
    """Posts status updates to Mattermost channels with thread support."""

    def __init__(
        self,
        bot_token: str | None = None,
        base_url: str | None = None,
        channel_id: str | None = None,
        webhook_url: str | None = None,
    ):
        self.bot_token = bot_token or os.environ.get("MM_BOT_TOKEN", "")
        self.base_url = (base_url or os.environ.get("MM_BASE_URL", "http://mattermost:8065")).rstrip("/")
        self.channel_id = channel_id or os.environ.get("MM_CHANNEL_ID", "")
        self.webhook_url = webhook_url or os.environ.get("SEO_MM_WEBHOOK_URL", "")
        self._thread_root_id: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token) or bool(self.webhook_url)

    @property
    def has_thread_support(self) -> bool:
        return bool(self.bot_token)

    async def _api_post(self, path: str, payload: dict) -> dict:
        """Post to Mattermost REST API using bot token."""
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{self.base_url}{path}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.bot_token}"},
                )
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("Mattermost API call failed: %s", exc)
            return {}

    async def _webhook_post(self, text: str) -> None:
        """Post via incoming webhook (no thread support)."""
        if not self.webhook_url:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(self.webhook_url, json={"text": text})
        except httpx.HTTPError as exc:
            logger.warning("Mattermost webhook failed: %s", exc)

    async def _post(self, text: str, thread: bool = True) -> dict:
        """Post a message, optionally as a thread reply.

        If bot token is available, uses the API (supports threads).
        Otherwise falls back to webhook.
        """
        if not self.enabled:
            logger.debug("Mattermost not configured — skipping notification")
            return {}

        if self.has_thread_support and self.channel_id:
            payload: dict = {
                "channel_id": self.channel_id,
                "message": text,
            }
            if thread and self._thread_root_id:
                payload["root_id"] = self._thread_root_id
            result = await self._api_post("/api/v4/posts", payload)
            return result

        if self.has_thread_support and not self.channel_id:
            logger.warning("Bot token set but channel_id is empty — notification dropped: %s", text[:80])

        await self._webhook_post(text)
        return {}

    async def start_thread(self, text: str) -> str | None:
        """Post a message and use it as the thread root for subsequent replies."""
        result = await self._post(text, thread=False)
        post_id = result.get("id")
        if post_id:
            self._thread_root_id = post_id
            logger.info("Thread started: post_id=%s", post_id)
        return post_id

    async def reply(self, text: str) -> None:
        """Reply in the current thread (or post standalone if no thread)."""
        await self._post(text, thread=True)

    # ── Convenience methods for pipeline events ──────────────

    async def notify_started(self, domain: str, task_id: str) -> None:
        await self.start_thread(
            f"#### :mag: SEO Research Started\n"
            f"**Domain:** `{domain}`\n"
            f"**Task:** `{task_id}`\n"
            f"Pipeline: keyword_research → serp_analysis → "
            f"competitor_analysis | content_audit | technical_seo → assessment"
        )

    async def notify_stage_complete(
        self, stage: str, headline: str, task_id: str
    ) -> None:
        await self.reply(
            f":white_check_mark: **{stage}** complete (`{task_id}`)\n"
            f"> {headline}"
        )

    async def notify_stage_failed(
        self, stage: str, error: str, task_id: str
    ) -> None:
        await self.reply(
            f":x: **{stage}** failed (`{task_id}`)\n"
            f"```\n{error[:500]}\n```"
        )

    async def notify_complete(
        self, domain: str, task_id: str, findings_count: int, summary: str
    ) -> None:
        await self.reply(
            f"#### :tada: SEO Research Complete\n"
            f"**Domain:** `{domain}` | **Task:** `{task_id}`\n"
            f"**Findings:** {findings_count} agent reports produced\n\n"
            f"{summary}"
        )

    async def notify_error(self, task_id: str, error: str) -> None:
        await self.reply(
            f"#### :rotating_light: SEO Research Failed\n"
            f"**Task:** `{task_id}`\n"
            f"```\n{error[:1000]}\n```"
        )

    # ── Agent persona & file upload methods ───────────────

    async def notify_agent_deployed(self, stage: str, emoji: str, title: str, description: str) -> None:
        await self.reply(f"{emoji} **Deploying {title}**\n> {description}")

    async def notify_agent_finding(self, stage: str, emoji: str, title: str, finding: dict) -> None:
        headline = finding.get("headline", "Analysis complete")
        metrics = finding.get("metrics", [])
        metric_line = " | ".join(f"{m['name']}: {m['value']}" for m in metrics[:4])
        text = f"{emoji} **{title}** reporting:\n> {headline}"
        if metric_line:
            text += f"\n> {metric_line}"
        await self.reply(text)

    async def notify_dashboard_ready(self, preview_url: str, pdf_url: str | None = None) -> None:
        text = (
            f"#### :bar_chart: Interactive Report Ready\n"
            f"**Dashboard:** {preview_url}\n"
        )
        if pdf_url:
            text += f":page_facing_up: **PDF Report:** {pdf_url}\n"
        await self.reply(text)

    async def upload_file_to_channel(self, file_bytes: bytes, filename: str) -> str | None:
        """Upload file to Mattermost, return file_id for post attachment."""
        if not self.bot_token or not self.channel_id:
            return None
        try:
            import io
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/v4/files",
                    headers={"Authorization": f"Bearer {self.bot_token}"},
                    data={"channel_id": self.channel_id},
                    files={"files": (filename, io.BytesIO(file_bytes), "application/pdf")},
                )
                resp.raise_for_status()
                file_infos = resp.json().get("file_infos", [])
                return file_infos[0]["id"] if file_infos else None
        except Exception as exc:
            logger.warning("File upload failed: %s", exc)
            return None

    async def post_with_file(self, text: str, file_id: str) -> None:
        """Post a message with an attached file."""
        payload: dict = {
            "channel_id": self.channel_id,
            "message": text,
            "file_ids": [file_id],
        }
        if self._thread_root_id:
            payload["root_id"] = self._thread_root_id
        await self._api_post("/api/v4/posts", payload)
