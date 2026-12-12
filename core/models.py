
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class SourceType(StrEnum):
    OFFICIAL = "official"
    MEDIA = "media"
    COMMUNITY = "community"
    CODE_HOST = "code_host"
    PREPRINT = "preprint"


class ContentType(StrEnum):
    NEWS = "news"
    REPOSITORY = "repository"
    DISCUSSION = "discussion"
    PAPER = "paper"


TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "ref",
}


def normalize_url(url: str) -> str:
    """规范化 URL，移除片段和常见跟踪参数。"""
    parts = urlsplit(url.strip())

    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError("URL 必须使用 HTTP 或 HTTPS")

    if not parts.netloc:
        raise ValueError("URL 缺少域名")

    query_items = [
        (key, value)
        for key, value in parse_qsl(
            parts.query, keep_blank_values=True
        )
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_PARAMS
    ]

    return urlunsplit((
        parts.scheme.lower(),
        parts.netloc.lower(),
        parts.path or "/",
        urlencode(query_items),
        "",
    ))


@dataclass
class NewsItem:
    title: str
    url: str
    source: str
    source_type: SourceType
    content_type: ContentType

    published_at: datetime | None = None
    collected_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    summary: str = ""
    language: str = ""

    def __post_init__(self):
        self.title = self.title.strip()
        self.url = normalize_url(self.url)
        self.source = self.source.strip()

        if not self.title:
            raise ValueError("title 不能为空")

        if not self.source:
            raise ValueError("source 不能为空")

        if self.published_at is not None:
            if self.published_at.tzinfo is None:
                raise ValueError("published_at 必须包含时区")

        if self.collected_at.tzinfo is None:
            raise ValueError("collected_at 必须包含时区")

    @property
    def dedup_key(self) -> str:
        """基于规范化 URL 生成稳定去重标识。"""
        return sha256(self.url.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        """转换为适合后续 JSON / SQLite 入库的字典。"""
        data = asdict(self)

        data["source_type"] = self.source_type.value
        data["content_type"] = self.content_type.value

        data["published_at"] = (
            self.published_at.isoformat()
            if self.published_at else None
        )
        data["collected_at"] = self.collected_at.isoformat()
        data["dedup_key"] = self.dedup_key

        return data
