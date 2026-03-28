"""YouTube Channel Analysis Agent — generates mock YouTube channel data for a domain.

Input (input.json):
    domain: str — target domain

Output: AgentFinding JSON to stdout
"""

import hashlib
import random

from common import build_finding, load_input, output_finding


def _seed_from_domain(domain: str) -> int:
    """Generate a deterministic seed from a domain name."""
    return int(hashlib.sha256(domain.encode()).hexdigest(), 16) % (2**32)


def _generate_channel_metrics(rng: random.Random, domain: str) -> dict:
    """Generate realistic mock YouTube channel metrics."""
    subscriber_count = rng.randint(800, 250_000)
    video_count = rng.randint(15, 500)
    avg_views = rng.randint(200, max(201, subscriber_count // 3))
    engagement_rate = round(rng.uniform(0.5, 8.5), 2)

    return {
        "channel_name": f"{domain.replace('www.', '').split('.')[0].title()} Official",
        "subscriber_count": subscriber_count,
        "video_count": video_count,
        "avg_views_per_video": avg_views,
        "engagement_rate_pct": engagement_rate,
        "estimated_monthly_views": avg_views * rng.randint(4, 12),
    }


def _generate_top_videos(rng: random.Random, domain: str, count: int = 5) -> list[dict]:
    """Generate mock top-performing video data."""
    domain_name = domain.replace("www.", "").split(".")[0]
    topics = [
        f"How {domain_name.title()} Works — Complete Guide",
        f"{domain_name.title()} vs Competitors: Honest Review",
        f"Top 10 Tips for Using {domain_name.title()}",
        f"{domain_name.title()} Tutorial for Beginners",
        f"Why We Built {domain_name.title()} — Founder Story",
        f"{domain_name.title()} Product Demo 2025",
        f"Customer Success Story: {domain_name.title()}",
        f"Behind the Scenes at {domain_name.title()}",
    ]

    rng.shuffle(topics)
    videos = []
    for i in range(min(count, len(topics))):
        views = rng.randint(500, 150_000)
        likes = int(views * rng.uniform(0.02, 0.08))
        comments = int(views * rng.uniform(0.002, 0.015))
        videos.append({
            "title": topics[i],
            "views": views,
            "likes": likes,
            "comments": comments,
            "published_days_ago": rng.randint(7, 365),
        })

    # Sort by views descending
    videos.sort(key=lambda v: v["views"], reverse=True)
    return videos


def main():
    config = load_input()
    domain = config["domain"]

    seed = _seed_from_domain(domain)
    rng = random.Random(seed)

    channel = _generate_channel_metrics(rng, domain)
    videos = _generate_top_videos(rng, domain, count=5)

    # Build recommendations
    recommendations = []

    if channel["engagement_rate_pct"] < 3.0:
        recommendations.append({
            "title": "Improve video engagement rate",
            "rationale": f"Current engagement rate is {channel['engagement_rate_pct']}%, "
                        f"below the 3% benchmark for niche channels. Consider adding CTAs, "
                        f"community posts, and responding to comments.",
            "impact_estimate": "high",
            "effort": "low",
            "priority": 85,
        })

    if channel["video_count"] < 50:
        recommendations.append({
            "title": "Increase upload frequency",
            "rationale": f"Only {channel['video_count']} videos published. Consistent uploads "
                        f"(2-4/month) build subscriber momentum and improve algorithmic reach.",
            "impact_estimate": "high",
            "effort": "high",
            "priority": 80,
        })

    if channel["avg_views_per_video"] < channel["subscriber_count"] * 0.1:
        recommendations.append({
            "title": "Optimize thumbnails and titles for CTR",
            "rationale": f"Average views ({channel['avg_views_per_video']:,}) are low relative "
                        f"to subscriber count ({channel['subscriber_count']:,}). "
                        f"A/B test thumbnails and use curiosity-driven titles.",
            "impact_estimate": "high",
            "effort": "medium",
            "priority": 75,
        })

    recommendations.append({
        "title": "Create a YouTube Shorts strategy",
        "rationale": "Shorts drive discovery and subscriber growth at low production cost. "
                    "Repurpose top-performing long-form content into 30-60s clips.",
        "impact_estimate": "medium",
        "effort": "low",
        "priority": 70,
    })

    recommendations.append({
        "title": "Add end screens and cards to all videos",
        "rationale": "Internal linking via end screens increases session duration and "
                    "channel authority. Link to related videos and playlists.",
        "impact_estimate": "medium",
        "effort": "low",
        "priority": 60,
    })

    # Build evidence
    top_video = videos[0] if videos else None
    evidence = [
        f"Mock data generated for domain: {domain} (deterministic seed)",
        f"Channel: {channel['channel_name']} — {channel['subscriber_count']:,} subscribers",
        f"Total videos: {channel['video_count']}, avg views: {channel['avg_views_per_video']:,}",
    ]
    if top_video:
        evidence.append(
            f"Top video: \"{top_video['title']}\" — {top_video['views']:,} views, "
            f"{top_video['likes']:,} likes"
        )

    # Build raw notes
    raw_lines = [f"Channel: {channel['channel_name']}", ""]
    raw_lines.append("Top Videos:")
    for v in videos:
        raw_lines.append(
            f"  - {v['title']}: {v['views']:,} views, {v['likes']:,} likes, "
            f"{v['comments']:,} comments ({v['published_days_ago']}d ago)"
        )

    finding = build_finding(
        source_role="youtube_analysis",
        headline=(
            f"YouTube channel for {domain}: {channel['subscriber_count']:,} subscribers, "
            f"{channel['engagement_rate_pct']}% engagement"
        ),
        metrics=[
            {"name": "Subscribers", "value": channel["subscriber_count"]},
            {"name": "Total videos", "value": channel["video_count"]},
            {"name": "Avg views per video", "value": channel["avg_views_per_video"]},
            {"name": "Engagement rate", "value": channel["engagement_rate_pct"], "unit": "%"},
            {"name": "Est. monthly views", "value": channel["estimated_monthly_views"]},
        ],
        recommendations=recommendations,
        evidence=evidence,
        confidence=0.6,
        raw_notes="\n".join(raw_lines),
        extra={"_videos": videos},
    )

    output_finding(finding)


if __name__ == "__main__":
    main()
