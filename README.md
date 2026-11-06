# 域鉴 · 最小闭环（v0.1，2026-11-05）

**状态**：候选池导入 → 域名特征打分 → 按档位取证 → 证据链 → 独立验证 → 结论 → 审计日志，端到端跑通。45 个测试全绿。

**全部离线**：这一版不发任何网络请求，页面文本读自 `fixtures/pages/`，所以每条结论都带 `"run_mode": "offline_fixture"`。这是刻意的——先让"证据链 + 验证器"成立，再去接真实抓取。

## 跑起来

```powershell
python scripts/run_minimal_loop.py          # 端到端跑一遍
python -m unittest discover -s tests -t .   # 自动发现全部测试
```

## 前后端分离演示

前端静态资源位于 `frontend/`，后端 API 位于 `backend/`。服务使用 Python 标准库，同时托管页面和同源 JSON API，不需要安装第三方依赖。

```powershell
python -m backend.app                 # http://127.0.0.1:8000
python -m unittest discover -s tests -t .
```

`POST /api/scans` 接收 `{ "official_domain": "example.com", "brand_label": "example", "candidates": ["examp1e.com"] }`，返回评分、结论、证据索引和审计事件。每次运行分别保存到 `data/scans/<scan_id>/`。当前 API 只支持离线 fixture 模式，不会访问真实网站；`GET /api/health` 可检查服务状态。

零第三方依赖（不用 jsonschema / pytest），Python 3.11+，本机 3.14.3 验证通过。
理由：白皮书附录 B 要求"干净机器按说明装一次不报错"，少一个 pip 依赖就少一处翻车。

## 目录

| 路径 | 内容 |
|---|---|
| `config/brand.json` | 演示品牌（**当前是占位 example，等队友定**） |
| `schema/*.schema.json` | 五份协议 schema：team_plan / exec_plan / evidence / verdict / hypothesis |
| `domain/features.py` | 编辑距离、同形字、TLD、词根 → `screen_score` 与档位 |
| `core/pipeline.py` | 编排主循环（组队/计划是模型的位置，这一版留空走规则） |
| `core/evidence.py` | 证据落盘 + SHA-256 索引 |
| `core/verifier.py` | 独立验证器，`verified` 只由它写 |
| `core/decide.py` | 护栏 + 结论生成，模型不可介入 |
| `core/audit.py` | `audit.jsonl` 逐行追加 |
| `core/schema_lite.py` | 80 行 schema 子集校验器（零依赖） |
| `fixtures/` | 6 个占位域名 + 3 个假页面，**不对应任何真实站点** |
| `tests/` | 45 个用例，含篡改证据必须 failed 的回归测试 |
| `out/` | 运行产物：`candidates_scored.csv` / `verdicts.json` / `audit.jsonl` / `evidence/` |
| `backend/` | 标准库 HTTP API 与本地服务入口 |
| `frontend/` | 独立静态前端资源 |

## 跑出来的结果（fixtures 上）

```
examp1e.com              screen= 55 depth=2 score= 93 complete    suspect
example-download.com     screen= 45 depth=2 score= 83 complete    suspect
example-shop.cn          screen= 40 depth=2 score= 40 complete    undetermined
example-soft.com         screen= 45 depth=2 score= 45 incomplete  undetermined
unrelated-news.org       screen=  0 depth=1 score=  0 incomplete  not_triggered
example.com              screen=  0 depth=1 score=  0 incomplete  not_triggered
```

四行覆盖了四种不同处置：高分给标签、边界分数判不了、抓取失败不许补判、低分不触发。
`example-shop.cn` 就是白皮书 §3 要的那个"模棱两可"案例的雏形（分数够，证据不够）。

## 这一版实现了什么（对应白皮书）

| 白皮书条目 | 落点 | 可检查的证据 |
|---|---|---|
| §2.4 三级调度 | `features.level_from_score` + pipeline 的 `if level >= 2` | `requests_used == 4`（6 个候选里只有 4 个够格发请求） |
| §2.4 三条护栏 | `core/decide.py: check()` | `test_guards.py` 7 个用例，越界直接抛异常 |
| §2.4.1 四分数分离 | `screen_score` / `depth` / `evidence_status` / `conclusion` 各自独立字段 | `test_end_to_end.py::test_expected_conclusions` |
| §2.7.1 证据链结构 | `build_chain()` | 产物过 `verdict` schema 校验 |
| §2.7.1 引用规则 | 文本证据带字符偏移，图像证据（接口已留）带哈希 | `raw_value` 里的 `offset` / `length` |
| §2.7.2 独立验证器 | `core/verifier.py` | 改坏一个字节 → `conflicting` + 分归零 |
| §2.7.3 审计日志 | `core/audit.py` + `out/audit.jsonl` | 四类事件齐全 |
| §2.8 降级路径 | 全程 `decision_mode=degraded`（本版无 LLM） | `test_fixture_mode_is_marked` |

**没做的**（按倒排，11-12 前不碰）：模型组队/计划/Self-Loop、真实 HTTP 抓取、知识库 RAG、截图、前端、第 3 节指标。

## 与白皮书 §2.7.1 示例的三处差异（加字段，不改主张）

1. **`verdict` 增 `depth`**：白皮书把 `depth` 列为四个分数之一，示例 JSON 里漏了，schema 补上。
2. **`verdict` 增 `run_mode`**：区分 `live` / `offline_fixture`。不写这个字段，离线跑出来的结论会被误当成真实判定。
3. **`page_keyword.raw_value` 用 `{"word","offset","length"}` 而不是裸字符串数组**：白皮书 §2.7.1 要求"文本证据存字符偏移"，裸字符串无法被验证器复核位置。另加 `verify_note`（验证器写入的通过/失败理由）。

## 怎么自己验"可复核"这一条

```powershell
# 改坏证据文件里的一个字符，再跑验证器
python scripts/run_minimal_loop.py        # 先生成 out/
# 手工编辑 out/evidence/objects/ev_001.txt（随便改一个字母）
python -c "import json;from pathlib import Path;from core.evidence import EvidenceStore;from core.verifier import verify_chain;d=json.load(open('out/verdicts.json',encoding='utf-8'));s=EvidenceStore(Path('out/evidence'));c=[v for v in d['verdicts'] if v['target']=='examp1e.com'][0];verify_chain(c,s,depth=2);print(c['evidence_status'],c['heuristic_score'],[x['verify_note'] for x in c['signals']])"
```

预期：`conflicting 38 [...]`——域名侧信号全被剔除，只剩没被动过的页面证据分。

## 已知限制（写出来防止被追问时塌）

- 权重表是**人工设定**，没有用数据拟合。这不是缺陷披露，是能力边界：本版不声称经过校准。
- 同形字表只覆盖单字符替换；`rn↔m` 这类多字符替换只在长度相同时逐位比对，跨长度尚未处理。
- 只取域名最后一段作 TLD，不处理 `co.uk` 这类公共后缀。
- 页面文本是纯文本直读，没有 HTML 解析、没有 robots.txt（接真实抓取时必须补，见白皮书 §8 合规红线）。
