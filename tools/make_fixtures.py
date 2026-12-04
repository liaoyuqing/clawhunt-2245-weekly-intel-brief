"""Generate fixtures/seed.json: 12 approved items plus 8 rejected candidates.

Everything here is fabricated for the demo: company names, publishers and links are
invented and the links point at the reserved documentation domain.

Run: python tools/make_fixtures.py
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "seed.json"

ORG_ID = "6f1c2d84-3d1e-4a70-9c58-2b1f0a4c9e11"
SITE_ID = "0b7a53c1-9e42-4f6d-8a3b-5c2e71d9402f"
ACTOR_ID = "9d3f6a1b-2c4e-4f58-b7a9-1e0d3c5b7f42"
REVIEWER_ID = "b4c8e2f0-6d17-4a93-8e5b-3f2a9d7c1e60"

WINDOW_MONDAY = date(2026, 10, 26)
WINDOW_SUNDAY = WINDOW_MONDAY + timedelta(days=6)
RUN_AT = datetime(2026, 11, 2, 8, 0, tzinfo=timezone(timedelta(hours=8)))
PRIOR_ISSUE = "2026-W43"


def utc(day: date, hour: int = 3) -> str:
    return datetime(day.year, day.month, day.day, hour, 30, tzinfo=timezone.utc).isoformat()


def uid(n: int) -> str:
    return str(uuid.UUID(int=0x22450000000000000000000000000000 + n))


MEMBERS = [
    ("珩玥智造科技有限公司", "珩玥智造", "装备制造", "C32", "规上"),
    ("澜枢数字技术有限公司", "澜枢数字", "软件信息", "C32", "成长型"),
    ("砚川新材料有限公司", "砚川新材", "新材料", "C32", "规上"),
    ("屿薪供应链管理有限公司", "屿薪供应链", "现代物流", "C32", "中型"),
    ("麓燧能源科技有限公司", "麓燧能源", "新能源", "C32", "成长型"),
    ("泓玳生物医药有限公司", "泓玳生物", "生物医药", "C32", "初创"),
    ("玦衡检测认证有限公司", "玦衡检测", "检验检测", "C32", "小型"),
    ("珉棹纺织科技有限公司", "珉棹纺织", "纺织服装", "C32", "规上"),
    ("琮璟智能装备有限公司", "琮璟装备", "装备制造", "C32", "成长型"),
    ("澍梵环保工程有限公司", "澍梵环保", "节能环保", "C32", "中型"),
    ("怿榕食品科技有限公司", "怿榕食品", "食品加工", "C32", "小型"),
    ("骐翊汽车零部件有限公司", "骐翊汽配", "汽车零部件", "C32", "规上"),
]

# (kind, policy_type, title, publisher, published_on, deadline_on, approx_summary_len, matched_member_indexes)
APPROVED = [
    ("policy", "subsidy", "制造业数字化转型专项资金申报指南", "市经济和信息化局",
     date(2026, 10, 27), date(2026, 11, 18), 132, [0, 2, 8]),
    ("policy", "subsidy", "中小企业技术改造补贴（第二批）申报通知", "区经济发展局",
     date(2026, 10, 29), date(2026, 11, 12), 96, [1, 4, 7]),
    ("policy", "subsidy", "绿色工厂创建奖励申报", "市发展改革委",
     date(2026, 10, 28), None, 118, [9]),
    ("policy", "qualification", "高新技术企业认定（2026 年度第二批）", "省科学技术厅",
     date(2026, 10, 26), date(2026, 12, 15), 140, [0, 3, 5, 8]),
    ("policy", "qualification", "专精特新中小企业复核工作通知", "市工业和信息化局",
     date(2026, 10, 30), None, 88, [2, 6, 10]),
    ("policy", "tax", "研发费用加计扣除政策要点提示", "市税务局",
     date(2026, 10, 26), date(2026, 12, 31), 150, [0, 1, 2, 8, 11]),
    ("policy", "tax", "小微企业增值税减免延续公告", "省税务局",
     date(2026, 10, 31), None, 74, [6, 10]),
    ("policy", "finance", "科技型企业信用贷款贴息申报", "市金融工作局",
     date(2026, 10, 27), date(2026, 11, 25), 128, [1, 4, 5]),
    ("policy", "ip", "发明专利授权资助受理通知", "市市场监督管理局",
     date(2026, 10, 29), date(2026, 12, 5), 104, [0, 8, 11]),
    ("industry", None, "区域装备制造产业链配套需求发布（十月）", "市产业促进中心",
     date(2026, 10, 30), None, 96, [0, 8]),
    ("industry", None, "工业软件国产化替代趋势观察", "省软件行业协会",
     date(2026, 10, 28), None, 90, None),
    ("event", None, "十一月中旬产业链供需对接会报名", "市中小企业服务中心",
     date(2026, 10, 31), date(2026, 11, 10), 82, [2, 3, 7, 10]),
]

SUMMARY_BANK = (
    "为支持会员企业提升供给能力，相关部门发布本期申报通知，明确支持范围、"
    "补助标准、申报材料清单与受理流程，符合条件的单位可按要求准备材料并提交。"
    "通知同时说明评审方式、资金拨付节点与咨询渠道，并对重复申报作出限制。"
    "本次受理采取线上填报与纸质材料并行，逾期不再受理。"
)


def make_summary(target_len: int) -> str:
    text = SUMMARY_BANK
    while len(text) < target_len:
        text += "补充说明：具体口径以正式文件为准。"
    return text[:target_len]


def build() -> dict:
    members = [
        {
            "id": uid(100 + index),
            "name": name,
            "short_name": short,
            "industry_tag": industry,
            "region_code": region,
            "scale_tag": scale,
        }
        for index, (name, short, industry, region, scale) in enumerate(MEMBERS)
    ]

    items: list[dict] = []
    for index, (kind, policy_type, title, publisher, published, deadline, summary_len, matched) in enumerate(APPROVED):
        items.append(
            {
                "id": uid(index),
                "item_kind": kind,
                "policy_type": policy_type or "other",
                "title": title,
                "publisher": publisher,
                "source_url": f"https://example.com/notices/2026-{index + 101:03d}",
                "published_on": published.isoformat(),
                "summary": make_summary(summary_len),
                "applies_to": "在本市登记注册、依法纳税的相关行业企业",
                "key_conditions": "近两年无重大安全与环保处罚；财务制度健全；按要求提交佐证材料",
                "deadline_on": deadline.isoformat() if deadline else None,
                "matched_org_ids": [members[i]["id"] for i in (matched or [])],
                "approved_at": utc(published + timedelta(days=1)),
                "approved_by": ACTOR_ID,
                "corpus": "approved",
            }
        )

    rejected = [
        {
            "id": uid(200),
            "item_kind": "policy",
            "policy_type": "subsidy",
            "title": "上一批次技改补贴申报（已截止）",
            "publisher": "区经济发展局",
            "source_url": "https://example.com/notices/2026-201",
            "published_on": "2026-10-26",
            "summary": make_summary(80),
            "applies_to": "制造业企业",
            "key_conditions": "设备投资额不低于 300 万元",
            "deadline_on": "2026-10-31",
            "matched_org_ids": [members[0]["id"]],
            "approved_at": utc(date(2026, 10, 27)),
            "approved_by": ACTOR_ID,
            "expected_reason": "expired",
            "corpus": "rejected",
        },
        {
            "id": uid(201),
            "item_kind": "policy",
            "policy_type": "qualification",
            "title": "服务型制造示范企业申报（缺原文链接）",
            "publisher": "市工业和信息化局",
            "source_url": None,
            "published_on": "2026-10-28",
            "summary": make_summary(70),
            "applies_to": "制造业企业",
            "key_conditions": "上年度主营业务收入不低于 2000 万元",
            "deadline_on": "2026-12-01",
            "matched_org_ids": [members[2]["id"]],
            "approved_at": utc(date(2026, 10, 29)),
            "approved_by": ACTOR_ID,
            "expected_reason": "missing_source_url",
            "corpus": "rejected",
        },
        {
            "id": uid(202),
            "item_kind": "policy",
            "policy_type": "tax",
            "title": "空链接的税收政策解读（原文链接为空串）",
            "publisher": "市税务局",
            "source_url": "",
            "published_on": "2026-10-29",
            "summary": make_summary(60),
            "applies_to": "全部会员企业",
            "key_conditions": "以正式公告为准",
            "deadline_on": "2026-12-20",
            "matched_org_ids": [],
            "approved_at": utc(date(2026, 10, 30)),
            "approved_by": ACTOR_ID,
            "expected_reason": "missing_source_url",
            "corpus": "rejected",
        },
        {
            "id": uid(203),
            "item_kind": "industry",
            "policy_type": "other",
            "title": "无协议头的行业链接（不可用原文链接）",
            "publisher": "省行业协会",
            "source_url": "example.com/news/2026-203",
            "published_on": "2026-10-27",
            "summary": make_summary(60),
            "applies_to": "相关行业企业",
            "key_conditions": "无",
            "deadline_on": None,
            "matched_org_ids": [],
            "approved_at": utc(date(2026, 10, 28)),
            "approved_by": ACTOR_ID,
            "expected_reason": "missing_source_url",
            "corpus": "rejected",
        },
        {
            "id": uid(204),
            "item_kind": "policy",
            "policy_type": "subsidy",
            "title": "已被上期简报收录的展会补贴通知",
            "publisher": "市商务局",
            "source_url": "https://example.com/notices/2026-204",
            "published_on": "2026-10-26",
            "summary": make_summary(75),
            "applies_to": "外贸类企业",
            "key_conditions": "参展合同与付款凭证齐全",
            "deadline_on": "2026-12-10",
            "matched_org_ids": [members[7]["id"]],
            "approved_at": utc(date(2026, 10, 27)),
            "approved_by": ACTOR_ID,
            "expected_reason": "already_included",
            "corpus": "rejected",
        },
        {
            "id": uid(205),
            "item_kind": "policy",
            "policy_type": "finance",
            "title": "同时过期且缺少链接的融资担保通知",
            "publisher": "市金融工作局",
            "source_url": "  ",
            "published_on": "2026-10-26",
            "summary": make_summary(65),
            "applies_to": "小微企业",
            "key_conditions": "单户担保额度不超过 500 万元",
            "deadline_on": "2026-10-30",
            "matched_org_ids": [members[6]["id"]],
            "approved_at": utc(date(2026, 10, 28)),
            "approved_by": ACTOR_ID,
            "expected_reason": "expired",
            "expected_secondary": "missing_source_url",
            "corpus": "rejected",
        },
        {
            "id": uid(206),
            "item_kind": "event",
            "policy_type": "other",
            "title": "已撤销的对接会通知（软删除）",
            "publisher": "市中小企业服务中心",
            "source_url": "https://example.com/notices/2026-206",
            "published_on": "2026-10-30",
            "summary": make_summary(55),
            "applies_to": "全体会员",
            "key_conditions": "线上报名",
            "deadline_on": "2026-11-20",
            "matched_org_ids": [members[3]["id"]],
            "approved_at": utc(date(2026, 10, 31)),
            "approved_by": ACTOR_ID,
            "deleted_at": "2026-11-01T02:00:00+00:00",
            "expected_reason": "soft_deleted",
            "corpus": "rejected",
        },
        {
            "id": uid(207),
            "item_kind": "policy",
            "policy_type": "ip",
            "title": "尚未审批通过的外观设计资助通知",
            "publisher": "市市场监督管理局",
            "source_url": "https://example.com/notices/2026-207",
            "published_on": "2026-10-31",
            "summary": make_summary(60),
            "applies_to": "拥有授权专利的企业",
            "key_conditions": "专利权人为本市登记主体",
            "deadline_on": "2026-12-18",
            "matched_org_ids": [],
            "approved_at": None,
            "approved_by": None,
            "expected_reason": "not_a_candidate",
            "corpus": "rejected",
        },
    ]
    items.extend(rejected)

    # An ad-hoc October supplement already carried one of this week's approved rows,
    # which is why that row must be skipped as "already included".
    prior_brief = {
        "issue_no": "2026-S10",
        "title": "情报简报 十月增刊",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
        "status": "published",
        "item_ids": [uid(204)],
    }

    return {
        "generated_by": "tools/make_fixtures.py",
        "note": "全部为虚构演示数据：企业名称、发布机构与原文链接均为编造，链接指向 RFC 2606 保留的示例域名。",
        "org_id": ORG_ID,
        "site_id": SITE_ID,
        "actor_id": ACTOR_ID,
        "reviewer_id": REVIEWER_ID,
        "window": {"monday": WINDOW_MONDAY.isoformat(), "sunday": WINDOW_SUNDAY.isoformat()},
        "run_at": RUN_AT.isoformat(),
        "prior_brief": prior_brief,
        "members": members,
        "items": items,
        "counts": {"approved": len(APPROVED), "rejected": len(rejected), "total": len(items)},
    }


def main() -> int:
    payload = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
    print(json.dumps(payload["counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
