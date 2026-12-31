# 知识资产库

用 SCNet GLM-5.3-Flash 免费额度批量生成的「AI 自动化 + 前端」结构化知识条目库：每条包含问题、答案、代码/模板、练习、难度、标签和质量标记。既是学习材料，也是个人站栏目与接单能力证明。

策划细节（分类分配、Token 预算、质检与时间线）见 [PLAN.md](PLAN.md)。

## 仓库结构

| 路径 | 说明 |
|---|---|
| `PLAN.md` | 策划：分类与条数、生成/质检流程、预算、时间线、风险保险 |
| `generate.py` | 生成器：纯标准库 Python，调用 OpenAI 兼容接口，输出 JSONL |
| `quality_check.py` | 质检：查重、字段完整性、代码块存在率、随机抽 10 条 |
| `.github/workflows/generate.yml` | 手动触发的云端生成工作流，跑完把 `data/` 提交回仓库 |
| `data/entries.jsonl` | 生成的条目数据（一行一条 JSON） |

## hjj 需要做的一步

在 GitHub 新建仓库并推送本目录代码后，只需再做一件事：

1. 打开仓库 **Settings → Secrets and variables → Actions**；
2. 点 **New repository secret**；
3. Name 填 `SCNET_API_KEY`，Secret 填你在 SCNet 控制台创建的 API Key；
4. 保存。

Key 只放 Secrets，不要写进代码、数据文件或聊天。SCNet 账户请保持「仅使用免费额度」开启，不充值、不开自动续费。

## 云端运行（推荐）

仓库 **Actions → Generate knowledge entries → Run workflow**，填写：

- `limit`：本批最多生成条数。第一次试跑填 `100`。
- `token_budget`：本批 Token 上限。试跑填 `250000`（100 条预计约 20 万 Token，留一点余量）。

工作流会断点续跑（跳过已有问题）、达到 Token 上限自动停、跑完质检并把 `data/` 提交回仓库。试跑 100 条后先看抽查质量，确认可用再分批放大（建议每批 1,000–5,000 条）。

## 本地试跑

零第三方依赖，Python 3.10+ 即可：

```bash
# 只看选题计划，不调用接口、不花 Token
python3 generate.py --limit 20 --dry-run

# 试跑 100 条（Key 临时注入环境变量，不要写进文件）
SCNET_API_KEY="你的Key" python3 generate.py --limit 100 --token-budget 250000 --resume

# 质检：查重 + 完整性 + 随机抽 10 条
python3 quality_check.py data/entries.jsonl --sample 10
```

常用参数：`--concurrency` 默认 1（串行最稳，确认接口稳定后可设 2–3）；`--interval` 请求间隔秒数；`--max-retries` 单条失败重试上限；`--output` 输出路径。

## 条目字段

`category`（前端基础 / JavaScript / API接入 / 自动化工作流 / AI工具实操 / 接单实务）、`question`、`answer`、`code`、`exercise`、`difficulty`（beginner / intermediate / advanced）、`tags`、`created_at`、`quality`（`AI生成` 为默认，人工逐条核验并复现成功后才可改 `已验证`）。

## 网站栏目需求（寒假个人站第 5 周上线）

- **定位一句话**：能查、能练、能复制代码的 AI 自动化 + 前端知识库。
- **检索**：关键词搜索 + 分类筛选 + 难度筛选，可组合使用；结果分页或懒加载，不一次渲染全部条目。
- **条目页**：问题、答案、代码块一键复制、练习、标签、质量标记（`AI生成` / `已验证` 必须明示）、更新日期（`created_at`）。
- **收藏**：本地收藏与已读标记，方便按学习进度回看。
- **手机优先**：单列阅读、代码块横向滚动、筛选器在手机上可折叠；深色模式对比度达标。
- **诚实标注**：AI 生成内容不冒充人工核验；价格、政策、API 等易变信息提示以官方为准。

## 预算与停手线

免费额度约 1.1 亿 Token（2027-01-30 到期）：Horizon 日报预留 1,500 万，接单文案库 + AI 工具参数数据集预留 500 万，本库约 9,000 万、约 45,000 条封顶。质量优先，实际可少于封顶；**2027-01-28 停手**，不为用完额度生成低质条目。
