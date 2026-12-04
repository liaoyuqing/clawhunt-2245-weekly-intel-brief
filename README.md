# 每周情报简报编排与 Markdown / PDF 导出

会员空间平台的情报简报子系统：每周一 08:00 自动把上一自然周（周一至周日）审批通过、未过期、未被往期收录的情报条目编排成一份简报，按政策类别分节，生成**员工版**与**对外版**两套内容，并导出 **Markdown** 与 **PDF** 两种格式。

- 技术栈：Python 3.11+、FastAPI、SQLAlchemy 2.0、Alembic、PostgreSQL 16（pgvector 扩展已启用）、Redis（可选，用于任务去重键）
- PDF 由 ReportLab 在本机渲染并内嵌中文字体，**不调用任何境外 SaaS / 第三方渲染服务**
- 所有配置只来自环境变量，仓库内不含任何口令、令牌或客户数据

---

## 1. 依赖与安装

```bash
python -m venv .venv
. .venv/bin/activate           # Windows: .venv\\Scripts\\activate
pip install -r requirements-dev.txt
```

`requirements.txt`：fastapi、uvicorn、SQLAlchemy 2、alembic、psycopg 3、redis、pydantic 2、reportlab、Jinja2。
`requirements-dev.txt`：另加 pytest、pytest-cov、httpx（FastAPI TestClient）、pypdf（PDF 文本断言）。

PDF 需要一个可嵌入的中文 TrueType 字体，按以下顺序解析：`--font` 参数 → `WIB_PDF_FONT` 环境变量 → 常见系统字体路径 → 报错。

## 2. 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `WIB_DATABASE_URL` | 是 | SQLAlchemy PostgreSQL DSN，例如 `postgresql+psycopg://<user>:<password>@<host>:<port>/<db>` |
| `WIB_DB_SCHEMA` | 否 | 表所在 schema；设置后所有表与 `alembic_version` 都落在该 schema |
| `WIB_REDIS_URL` | 否 | Redis 连接串，仅用于任务去重键 |
| `WIB_BRIEF_TIMEZONE` | 否 | 默认 `Asia/Shanghai`，决定“上一自然周”与 08:00 的时区 |
| `WIB_OUTPUT_DIR` | 否 | 导出目录，默认 `./var/exports` |
| `WIB_PDF_FONT` | 建议 | 中文字体绝对路径 |
| `WIB_ORG_ID` / `WIB_SITE_ID` | 是 | 默认租户与站点 UUID |
| `WIB_TEST_DATABASE_URL` | 测试 | 测试库 DSN，缺省时测试直接失败（不会回退到 SQLite 或假实现） |
| `WIB_TEST_SCHEMA` | 测试 | 测试 schema 名，缺省为 `wib_test_t<pid>`，每次运行独立 |

## 3. 建表与启动

```bash
python -m alembic upgrade head
```

迁移会先确保 `WIB_DB_SCHEMA` 指定的 schema 存在（`CREATE SCHEMA IF NOT EXISTS`），再在该 schema 内建 8 张业务表与 `alembic_version`；重复执行是幂等的，第二次输出不含 `Running upgrade`。预期首次输出含 `Running upgrade  -> 0001_weekly_intel_brief, weekly intel brief schema`。未设置 `WIB_DB_SCHEMA` 时表建在当前 search_path 的首个 schema（通常是 `public`）。

```bash
python -m uvicorn weekly_intel_brief.api:create_app --factory --port 8000
```

命令行亦可直接跑一次编排（不经过 HTTP）：

```bash
python -m weekly_intel_brief compose --issue 2026-W44 --output-dir var/exports
python -m weekly_intel_brief schedule
python -m weekly_intel_brief export --brief-id <uuid> --format pdf --edition public
```

## 4. HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | 存活探针 |
| POST | `/api/intel/briefs/compose` | 编排一期简报，返回候选数/收录数/排除数/排除原因分布 |
| GET | `/api/intel/briefs` | 简报列表 |
| GET | `/api/intel/briefs/{id}` | 简报详情（含条目与排除明细） |
| GET | `/api/intel/briefs/{id}/entries` | 条目列表（按编排位次） |
| POST | `/api/intel/briefs/{id}/approve` | 主管审批 |
| POST | `/api/intel/briefs/{id}/publish` | 发布（必须先审批） |
| GET | `/api/intel/briefs/{id}/reviews` | 审批/发布轨迹 |
| GET | `/api/intel/briefs/{id}/export?format=md\|pdf&edition=staff\|public` | 导出，响应头带 `X-Export-Sha256`、`X-Export-Bytes`、`X-Export-Path` |

调用者身份来自 `X-Actor-Id` 请求头（网关填入），本单不实现登录。

## 5. 业务规则（可判定）

1. **周期**：`issue_no` 形如 `2026-W45`，覆盖上一自然周周一 00:00 至周日 24:00（按 `WIB_BRIEF_TIMEZONE`）。调度为每周一 08:00。
2. **候选**：`approved_at` 落在该周内、未被软删除的情报条目。
3. **排除**（原因写入 `intel_brief_exclusions`，一条多缺陷时全部写入 `reason_text`，`reason_code` 取固定优先级 `soft_deleted > expired > missing_source_url > already_included`）：
   - `missing_source_url`：原文链接为空或不以 `http(s)://` 开头
   - `expired`：`deadline_on` 早于评估基准日（基准日 = min(今天, 周期结束次日)，保证历史期号可重现）
   - `already_included`：条目已被其它简报收录
   - `soft_deleted`：条目已软删除
4. **分节顺序**：补贴申报 → 资质认定 → 税收优惠 → 融资支持 → 知识产权 → 人才政策 → 其他政策 → 行业动态 → 活动通知。
5. **节内排序**：有截止日期的按截止日期升序；无截止日期的排在其后，按发布日期降序。
6. **条目字段**：标题、发布机构、发布日期、原文链接、摘要（≤150 字，超出以 `…` 截断）、适用对象、关键条件与截止日期、（员工版）可能相关的会员。
7. **两个版本**：员工版含“可能相关的会员”；对外版由字段白名单渲染（`PUBLIC_FIELDS`），**不**从员工版内容里删改，因此会员名称不可能残留。草稿状态的简报不可导出对外版（409）。
8. **审批门禁**：`draft → approved → published`，发布前必须已审批；系统只生成文件，不直接向会员推送。

## 6. 逐条验证命令与预期输出

以下命令均在仓库根目录执行。先准备一个真实 PostgreSQL 16 库并导出 `WIB_TEST_DATABASE_URL`；测试套件不会回退到 SQLite 或 fakeredis。

```bash
export WIB_TEST_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:<port>/<db>'
export WIB_PDF_FONT=/path/to/SourceHanSansCN-Normal.ttf
```

### AC1 12 条已审批条目生成简报，分节与排序符合规则

```bash
python -m pytest tests/test_ac1_composition.py -v
```

预期：10 passed。其中 `test_twelve_approved_items_are_all_included` 断言收录 12 条、候选 19 条；`test_subsidy_section_sorts_by_deadline_ascending` 断言节内截止日期升序；`test_undated_items_come_last_and_sort_by_published_desc` 断言无截止日期条目排在最后并按发布日期降序；`test_sections_follow_declared_order` 断言分节顺序。

### AC2 对外版不出现任何会员企业名称

```bash
python -m pytest tests/test_ac2_public_edition.py -v
python tools/check_redaction.py --samples samples --checks docs/checks
```

预期：7 passed；脚本输出 `0 matches | PASS`（对外版 md/pdf），同时反向对照 `12 matches | PASS`（员工版确实含会员名称，证明检查不是恒真）。

### AC3 已过期或缺少原文链接的条目未被收录

```bash
python -m pytest tests/test_ac3_exclusions.py -v
```

预期：9 passed；`test_every_rejected_fixture_is_excluded_with_its_reason` 断言 7 条被排除且原因分布为 `expired=2, missing_source_url=3, soft_deleted=1, already_included=1`。

### AC4 md 与 pdf 两种格式导出成功（附虚构样例文件）

```bash
python -m pytest tests/test_ac4_export.py -v
python tools/build_samples.py --samples samples --checks docs/checks
```

预期：10 passed（8 个 `def test_`，其中导出用例按员工版/对外版参数化为 2 组）；脚本在 `samples/` 生成 4 个文件（`2026-W44-staff.md`、`2026-W44-staff.pdf`、`2026-W44-public.md`、`2026-W44-public.pdf`），并把大小、行数/页数、sha256 写入 `docs/checks/export-metrics.json`。

### 全量回归 + 卫生门禁

```bash
python tools/run_checks.py --samples samples --checks docs/checks
```

预期：`docs/checks/{pytest,samples,redaction,hygiene}.log` 全部以 `EXIT 0` 结尾，`summary.log` 四行为 passed；其中 `hygiene.log` 打印 `scanned_files=52`、`findings=0`、`RESULT: PASS`（该检查扫描令牌前缀、访问令牌请求头、回环地址、内网地址、未完成标记等 9 类模式）。

## 7. 目录结构

```text
weekly_intel_brief/     业务包：config / db / models / schemas / api / cli
  domain/               周历与期号、政策分类与分节、排除原因
  service/              编排、渲染（md/pdf）、生命周期、导出
  jobs/                 周一 08:00 任务与调度计划
alembic/                迁移脚本（0001 建 8 张业务表）
fixtures/seed.json      全虚构语料：12 条可收录 + 8 条应排除
samples/                导出的虚构样例（员工版/对外版 × md/pdf）
docs/checks/            实测日志与度量（原始命令输出）
tests/                  AC1–AC4 + 调度 + 生命周期 + 接口，共 64 条
tools/                  样例构建、脱敏检查、卫生门禁、一键回归
```

## 8. 已知边界

- 登录鉴权不在本单范围：调用者由网关通过 `X-Actor-Id` 传入。
- 任务调度只提供规则函数与 `schedule` 计划输出，生产环境需由平台的调度器（cron / APScheduler）触发；仓库不含常驻调度进程。
- Redis 仅作为可选去重键，未使用时不影响编排正确性。
- 对外版与员工版的差异目前只有“可能相关的会员”一项；白名单机制可继续增加内部字段而不影响对外版。
