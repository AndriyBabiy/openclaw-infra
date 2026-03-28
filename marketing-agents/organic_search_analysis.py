"""Organic Search Analysis Agent — generates mock Search Console-style data for a domain.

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


def _generate_search_metrics(rng: random.Random) -> dict:
    """Generate realistic mock organic search metrics."""
    total_impressions = rng.randint(5_000, 500_000)
    ctr = round(rng.uniform(1.5, 8.0), 2)
    total_clicks = int(total_impressions * ctr / 100)
    avg_position = round(rng.uniform(8.0, 45.0), 1)

    return {
        "total_impressions": total_impressions,
        "total_clicks": total_clicks,
        "ctr_pct": ctr,
        "avg_position": avg_position,
        "indexed_pages": rng.randint(20, 2000),
    }


def _generate_top_pages(rng: random.Random, domain: str, count: int = 8) -> list[dict]:
    """Generate mock top-performing pages with traffic data."""
    domain_name = domain.replace("www.", "").split(".")[0]
    page_templates = [
        ("/", "Homepage"),
        ("/pricing", "Pricing"),
        ("/features", "Features"),
        (f"/blog/what-is-{domain_name}", f"What is {domain_name.title()}?"),
        (f"/blog/{domain_name}-guide", f"Complete {domain_name.title()} Guide"),
        (f"/blog/{domain_name}-vs-alternatives", f"{domain_name.title()} vs Alternatives"),
        ("/about", "About Us"),
        ("/docs/getting-started", "Getting Started Docs"),
        (f"/blog/best-{domain_name}-tips", f"Best {domain_name.title()} Tips"),
        ("/integrations", "Integrations"),
        ("/case-studies", "Case Studies"),
        (f"/blog/{domain_name}-tutorial", f"{domain_name.title()} Tutorial"),
    ]

    rng.shuffle(page_templates)
    pages = []
    for i in range(min(count, len(page_templates))):
        path, title = page_templates[i]
        impressions = rng.randint(100, 50_000)
        page_ctr = round(rng.uniform(1.0, 12.0), 2)
        clicks = int(impressions * page_ctr / 100)
        position = round(rng.uniform(3.0, 55.0), 1)
        pages.append({
            "path": path,
            "title": title,
            "impressions": impressions,
            "clicks": clicks,
            "ctr_pct": page_ctr,
            "avg_position": position,
        })

    # Sort by clicks descending
    pages.sort(key=lambda p: p["clicks"], reverse=True)
    return pages


def _generate_content_gaps(rng: random.Random, domain: str, count: int = 6) -> list[dict]:
    """Generate content gap analysis with suggested topics."""
    domain_name = domain.replace("www.", "").split(".")[0]
    gap_topics = [
        {
            "topic": f"How to migrate to {domain_name.title()}",
            "search_volume": rng.randint(200, 5000),
            "difficulty": rng.randint(15, 60),
            "opportunity": "high",
        },
        {
            "topic": f"{domain_name.title()} pricing comparison {rng.choice(['2025', '2026'])}",
            "search_volume": rng.randint(500, 8000),
            "difficulty": rng.randint(20, 55),
            "opportunity": "high",
        },
        {
            "topic": f"{domain_name.title()} API documentation",
            "search_volume": rng.randint(100, 3000),
            "difficulty": rng.randint(10, 40),
            "opportunity": "medium",
        },
        {
            "topic": f"{domain_name.title()} for small business",
            "search_volume": rng.randint(300, 6000),
            "difficulty": rng.randint(25, 65),
            "opportunity": "high",
        },
        {
            "topic": f"Is {domain_name.title()} worth it? Review",
            "search_volume": rng.randint(400, 7000),
            "difficulty": rng.randint(30, 50),
            "opportunity": "medium",
        },
        {
            "topic": f"{domain_name.title()} integrations list",
            "search_volume": rng.randint(150, 4000),
            "difficulty": rng.randint(15, 45),
            "opportunity": "medium",
        },
        {
            "topic": f"{domain_name.title()} onboarding checklist",
            "search_volume": rng.randint(100, 2000),
            "difficulty": rng.randint(10, 35),
            "opportunity": "low",
        },
        {
            "topic": f"{domain_name.title()} security and compliance",
            "search_volume": rng.randint(200, 3500),
            "difficulty": rng.randint(20, 50),
            "opportunity": "medium",
        },
    ]

    rng.shuffle(gap_topics)
    return gap_topics[:count]


def main():
    config = load_input()
    domain = config["domain"]

    seed = _seed_from_domain(domain)
    rng = random.Random(seed)

    search_metrics = _generate_search_metrics(rng)
    top_pages = _generate_top_pages(rng, domain)
    content_gaps = _generate_content_gaps(rng, domain)

    # Build recommendations
    recommendations = []

    if search_metrics["avg_position"] > 20.0:
        recommendations.append({
            "title": "Improve overall search ranking position",
            "rationale": f"Average position is {search_metrics['avg_position']} — most clicks "
                        f"go to positions 1-10. Focus on on-page SEO, content depth, and "
                        f"backlink acquisition for top pages.",
            "impact_estimate": "high",
            "effort": "high",
            "priority": 90,
        })

    if search_metrics["ctr_pct"] < 4.0:
        recommendations.append({
            "title": "Optimize title tags and meta descriptions for CTR",
            "rationale": f"Site-wide CTR is {search_metrics['ctr_pct']}%, below the 4% benchmark. "
                        f"Rewrite titles with action verbs and add compelling meta descriptions "
                        f"with clear value propositions.",
            "impact_estimate": "high",
            "effort": "low",
            "priority": 85,
        })

    high_opportunity_gaps = [g for g in content_gaps if g["opportunity"] == "high"]
    if high_opportunity_gaps:
        gap_list = ", ".join(f"\"{g['topic']}\"" for g in high_opportunity_gaps[:3])
        recommendations.append({
            "title": f"Create content for {len(high_opportunity_gaps)} high-opportunity topics",
            "rationale": f"Content gaps identified with high search volume and manageable "
                        f"difficulty: {gap_list}. Publishing comprehensive guides for these "
                        f"topics can capture untapped organic traffic.",
            "impact_estimate": "high",
            "effort": "medium",
            "priority": 80,
        })

    # Find pages with high impressions but low CTR
    low_ctr_pages = [p for p in top_pages if p["impressions"] > 1000 and p["ctr_pct"] < 3.0]
    if low_ctr_pages:
        page_names = ", ".join(p["title"] for p in low_ctr_pages[:3])
        recommendations.append({
            "title": "Fix high-impression, low-CTR pages",
            "rationale": f"Pages with strong impressions but poor CTR: {page_names}. "
                        f"These rank well but fail to attract clicks. Rewrite their "
                        f"title tags and meta descriptions.",
            "impact_estimate": "medium",
            "effort": "low",
            "priority": 75,
        })

    recommendations.append({
        "title": "Build internal linking between top pages",
        "rationale": "Cross-link related content to distribute page authority and improve "
                    "crawlability. Ensure every top page links to at least 3 other "
                    "relevant pages.",
        "impact_estimate": "medium",
        "effort": "low",
        "priority": 65,
    })

    # Build evidence
    evidence = [
        f"Mock Search Console data generated for domain: {domain} (deterministic seed)",
        f"Organic metrics: {search_metrics['total_impressions']:,} impressions, "
        f"{search_metrics['total_clicks']:,} clicks, {search_metrics['ctr_pct']}% CTR",
        f"Indexed pages: {search_metrics['indexed_pages']}",
        f"Top page by clicks: \"{top_pages[0]['title']}\" ({top_pages[0]['clicks']:,} clicks)" if top_pages else "No page data",
        f"Content gaps identified: {len(content_gaps)} topics, "
        f"{len(high_opportunity_gaps)} high-opportunity",
    ]

    # Build raw notes
    raw_lines = ["Organic Search Overview:", ""]
    raw_lines.append("Top Pages by Clicks:")
    for p in top_pages:
        raw_lines.append(
            f"  - {p['path']} ({p['title']}): {p['clicks']:,} clicks, "
            f"{p['impressions']:,} impressions, {p['ctr_pct']}% CTR, pos {p['avg_position']}"
        )
    raw_lines.append("")
    raw_lines.append("Content Gap Opportunities:")
    for g in content_gaps:
        raw_lines.append(
            f"  - {g['topic']}: ~{g['search_volume']:,} monthly searches, "
            f"difficulty {g['difficulty']}/100, opportunity: {g['opportunity']}"
        )

    finding = build_finding(
        source_role="organic_search_analysis",
        headline=(
            f"Organic search for {domain}: {search_metrics['total_clicks']:,} clicks, "
            f"{search_metrics['ctr_pct']}% CTR, avg position {search_metrics['avg_position']}"
        ),
        metrics=[
            {"name": "Total impressions", "value": search_metrics["total_impressions"]},
            {"name": "Total clicks", "value": search_metrics["total_clicks"]},
            {"name": "Click-through rate", "value": search_metrics["ctr_pct"], "unit": "%"},
            {"name": "Avg position", "value": search_metrics["avg_position"]},
            {"name": "Indexed pages", "value": search_metrics["indexed_pages"]},
            {"name": "Content gaps found", "value": len(content_gaps)},
        ],
        recommendations=recommendations,
        evidence=evidence,
        confidence=0.6,
        raw_notes="\n".join(raw_lines),
    )

    output_finding(finding)


if __name__ == "__main__":
    main()
