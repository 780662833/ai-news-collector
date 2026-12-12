
from __future__ import annotations

import json
import httpx
import feedparser

from urllib.parse import quote


BASE_HEADERS = {
    "User-Agent": "AI-News-Collector/0.1 (local research project)",
    "Accept": "application/json, application/rss+xml, application/xml, text/xml",
}

TIMEOUT = 25


def show_item(source: str, title: str, url: str, published: str = ""):
    print(f"\n  [{source}] {title[:110]}")
    print(f"  发布时间: {published or '未提供'}")
    print(f"  原文链接: {url or '未提供'}")



def test_gdelt(client: httpx.Client):
    print("\n========== 1. GDELT 全球新闻 ==========")

    params = {
        "query": '("artificial intelligence" OR "AI agent")',
        "mode": "ArtList",
        "format": "json",
        "timespan": "1d",
        "maxrecords": 5,
        "sort": "DateDesc",
    }

    response = client.get(
        "https://api.gdeltproject.org/api/v2/doc/doc",
        params=params,
    )

    print("HTTP 状态码:", response.status_code)
    print("Content-Type:", response.headers.get("content-type"))
    print("响应前500字符:")
    print(response.text[:500])

    response.raise_for_status()

    content_type = response.headers.get("content-type", "").lower()

    if "json" not in content_type:
        raise RuntimeError(
            f"GDELT 返回非 JSON 内容: {response.text[:500]}"
        )

    data = response.json()
    articles = data.get("articles", [])

    print(f"获取文章数量: {len(articles)}")

    for article in articles[:3]:
        show_item(
            "GDELT",
            article.get("title", ""),
            article.get("url", ""),
            article.get("seendate", ""),
        )

    return len(articles)



def test_rss(client: httpx.Client, name: str, url: str):
    print(f"\n========== RSS: {name} ==========")

    response = client.get(url)
    response.raise_for_status()

    feed = feedparser.parse(response.content)

    if not feed.entries:
        raise RuntimeError(
            f"RSS 没有解析出文章，bozo={feed.bozo}"
        )

    print(f"获取文章数量: {len(feed.entries)}")

    for entry in feed.entries[:3]:
        show_item(
            name,
            entry.get("title", ""),
            entry.get("link", ""),
            entry.get("published", entry.get("updated", "")),
        )

    return len(feed.entries)


def test_github(client: httpx.Client):
    print("\n========== GitHub 开源项目 ==========")

    response = client.get(
        "https://api.github.com/search/repositories",
        params={
            "q": "AI Agent",
            "sort": "updated",
            "order": "desc",
            "per_page": 5,
        },
        headers={"Accept": "application/vnd.github+json"},
    )
    response.raise_for_status()

    data = response.json()
    repositories = data.get("items", [])

    print(f"获取项目数量: {len(repositories)}")

    for repo in repositories[:3]:
        show_item(
            "GitHub",
            repo.get("full_name", ""),
            repo.get("html_url", ""),
            repo.get("updated_at", ""),
        )
        print(f"  Stars: {repo.get('stargazers_count', 0)}")
        print(f"  描述: {repo.get('description') or '无'}")

    print(
        "GitHub 搜索剩余额度:",
        response.headers.get("X-RateLimit-Remaining", "未提供"),
    )

    return len(repositories)


def test_hackernews(client: httpx.Client):
    print("\n========== Hacker News ==========")

    response = client.get(
        "https://hacker-news.firebaseio.com/v0/topstories.json"
    )
    response.raise_for_status()

    story_ids = response.json()[:5]
    count = 0

    for story_id in story_ids:
        item_response = client.get(
            f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
        )
        item_response.raise_for_status()

        item = item_response.json()

        if not item or item.get("type") != "story":
            continue

        show_item(
            "Hacker News",
            item.get("title", ""),
            item.get("url", ""),
            str(item.get("time", "")),
        )
        print(f"  Points: {item.get('score', 0)}")
        print(f"  评论: {item.get('descendants', 0)}")
        count += 1

    print(f"获取有效故事数量: {count}")
    return count


def test_all():
    results = {}

    with httpx.Client(
        timeout=TIMEOUT,
        headers=BASE_HEADERS,
        follow_redirects=True,
    ) as client:

        tests = [
            (
                "GDELT",
                lambda: test_gdelt(client),
            ),
            (
                "Google News RSS",
                lambda: test_rss(
                    client,
                    "Google News",
                    "https://news.google.com/rss/search?q="
                    + quote('"artificial intelligence" OR "AI agent"')
                    + "&hl=en-US&gl=US&ceid=US:en",
                ),
            ),
            (
                "OpenAI 官方 RSS",
                lambda: test_rss(
                    client,
                    "OpenAI Official",
                    "https://openai.com/news/rss.xml",
                ),
            ),
            (
                "Google DeepMind 官方 RSS",
                lambda: test_rss(
                    client,
                    "Google DeepMind Official",
                    "https://deepmind.google/blog/rss.xml",
                ),
            ),
            (
                "GitHub",
                lambda: test_github(client),
            ),
            (
                "Hacker News",
                lambda: test_hackernews(client),
            ),
            (
                "arXiv",
                lambda: test_rss(
                    client,
                    "arXiv",
                    "https://rss.arxiv.org/rss/cs.AI+cs.LG+cs.CL+cs.SE",
                ),
            ),
        ]

        for name, func in tests:
            try:
                count = func()
                results[name] = {
                    "status": "SUCCESS",
                    "count": count,
                }
            except Exception as exc:
                results[name] = {
                    "status": "FAILED",
                    "error": str(exc),
                }
                print(f"\n[失败] {name}: {type(exc).__name__}: {exc}")

    print("\n\n========== 验证汇总 ==========")
    print(json.dumps(results, ensure_ascii=False, indent=2))

    success = sum(
        1 for result in results.values()
        if result["status"] == "SUCCESS"
    )

    print(f"\n成功: {success}/{len(results)}")

    return results


if __name__ == "__main__":
    test_all()
