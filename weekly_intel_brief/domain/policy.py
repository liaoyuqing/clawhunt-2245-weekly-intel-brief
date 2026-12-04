"""Policy taxonomy, section ordering and exclusion reason codes.

Section order is a business rule from the order description: policy sections first
(补贴申报 / 资质认定 / 税收优惠 / then the remaining policy families), followed by
行业动态 and 活动通知.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ItemKind(str, Enum):
    POLICY = "policy"
    INDUSTRY = "industry"
    EVENT = "event"


class PolicyType(str, Enum):
    SUBSIDY = "subsidy"             # 补贴申报
    QUALIFICATION = "qualification"  # 资质认定
    TAX = "tax"                     # 税收优惠
    FINANCE = "finance"             # 融资支持
    IP = "ip"                       # 知识产权
    TALENT = "talent"               # 人才政策
    OTHER = "other"                 # 其他政策


class BriefStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    PUBLISHED = "published"


class Edition(str, Enum):
    STAFF = "staff"
    PUBLIC = "public"


class ExportFormat(str, Enum):
    MD = "md"
    PDF = "pdf"


class ExclusionReason(str, Enum):
    MISSING_SOURCE_URL = "missing_source_url"     # 缺少原文链接
    EXPIRED = "expired"                           # 已过期
    ALREADY_INCLUDED = "already_included"         # 已被往期简报收录
    NOT_APPROVED = "not_approved"                 # 未经审批通过
    OUT_OF_PERIOD = "out_of_period"               # 审批通过时间不在本期区间
    SOFT_DELETED = "soft_deleted"                 # 已软删除


@dataclass(frozen=True)
class Section:
    code: str
    title: str
    order: int


POLICY_SECTION_TITLES: dict[str, str] = {
    PolicyType.SUBSIDY.value: "补贴申报",
    PolicyType.QUALIFICATION.value: "资质认定",
    PolicyType.TAX.value: "税收优惠",
    PolicyType.FINANCE.value: "融资支持",
    PolicyType.IP.value: "知识产权",
    PolicyType.TALENT.value: "人才政策",
    PolicyType.OTHER.value: "其他政策",
}

INDUSTRY_SECTION = Section(code="industry_news", title="行业动态", order=90)
EVENT_SECTION = Section(code="event_notice", title="活动通知", order=95)


def policy_sections() -> list[Section]:
    """Ordered policy sections (subsidy, qualification, tax, finance, ip, talent, other)."""
    return [
        Section(code=code, title=title, order=10 + index)
        for index, (code, title) in enumerate(POLICY_SECTION_TITLES.items())
    ]


def all_sections() -> list[Section]:
    return [*policy_sections(), INDUSTRY_SECTION, EVENT_SECTION]


def section_for(kind: str, policy_type: str | None) -> Section:
    """Map one intel row to its section, preserving the declared section order."""
    if kind == ItemKind.INDUSTRY.value:
        return INDUSTRY_SECTION
    if kind == ItemKind.EVENT.value:
        return EVENT_SECTION
    normalised = (policy_type or "").strip().lower()
    for section in policy_sections():
        if section.code == normalised:
            return section
    return policy_sections()[-1]


def section_rank(kind: str, policy_type: str | None) -> int:
    return section_for(kind, policy_type).order
