#!/usr/bin/env python3
"""批量生成「AI 自动化 + 前端」结构化知识条目。

纯 Python 标准库实现：urllib 调用 OpenAI 兼容接口，零第三方依赖，
可直接在 GitHub Actions 里运行。

示例：
    # 试跑 100 条（预计约 20 万 Token）
    SCNET_API_KEY=... python3 generate.py --limit 100 --token-budget 250000

    # 断点续跑（跳过 data/entries.jsonl 里已有的问题）
    SCNET_API_KEY=... python3 generate.py --limit 1000 --token-budget 2200000 --resume

    # 只看选题计划、不调用接口
    python3 generate.py --limit 20 --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "https://api.scnet.cn/api/llm/v1"
DEFAULT_MODEL = "GLM-5.3-Flash"
DEFAULT_OUTPUT = "data/entries.jsonl"

# 分类轮转权重：与 PLAN.md 的条数上限占比一致（20/20/15/15/15/15）。
CATEGORY_WEIGHTS = [
    ("前端基础", 4),
    ("JavaScript", 4),
    ("API接入", 3),
    ("自动化工作流", 3),
    ("AI工具实操", 3),
    ("接单实务", 3),
]

# 难度节奏：beginner 40% / intermediate 40% / advanced 20%。
DIFFICULTY_PATTERN = (
    ["beginner"] * 4 + ["intermediate"] * 4 + ["advanced"] * 2
)

# 每类数十个种子主题；再与场景、角度、约束组合，避免问法重复。
SEEDS = {
    "前端基础": [
        "语义化 HTML 标签", "CSS 盒模型", "Flex 布局", "Grid 布局", "响应式断点",
        "移动端优先设计", "CSS 变量", "层叠与特异性", "定位与层叠上下文", "表单控件与校验提示",
        "按钮状态设计", "卡片列表排版", "导航栏与吸顶", "图片自适应与裁切", "字体与行高排版",
        "间距刻度系统", "配色与对比度", "深色模式", "无障碍焦点与键盘导航", "加载骨架屏",
        "空状态与错误状态", "表格在手机上的展示", "弹窗与抽屉", "标签页与手风琴", "面包屑与分页",
        "CSS 过渡与动画", "滚动吸附", "粘性侧边栏", "打印样式", "浏览器兼容与渐进增强",
        "页面性能与图片压缩", "首屏渲染优化", "SEO 基础标签", "Open Graph 分享卡片", "favicon 与 PWA 清单",
        "设计稿还原流程", "组件化拆分思路", "BEM 命名", "工具类 CSS 的取舍", "页面自查清单",
    ],
    "JavaScript": [
        "变量与数据类型", "数组方法 map/filter/reduce", "对象与解构", "模板字符串", "箭头函数与 this",
        "作用域与闭包", "事件监听与事件委托", "DOM 查询与修改", "表单取值与校验", "防抖与节流",
        "定时器与动画帧", "Promise 基础", "async/await", "fetch 请求", "JSON 解析与容错",
        "localStorage 持久化", "URL 参数解析", "日期与时间格式化", "数字格式化与千分位", "字符串处理与正则",
        "排序与筛选", "分页逻辑", "搜索高亮", "复制到剪贴板", "文件读取与下载",
        "拖拽排序", "图表数据准备", "状态管理思路", "模块化 import/export", "错误处理 try/catch",
        "调试与断点", "性能瓶颈定位", "内存泄漏排查", "类型判断与空值处理", "深拷贝与引用陷阱",
        "迭代器与生成器入门", "类与原型", "事件循环", "Web Worker 入门", "代码重构小步快跑",
    ],
    "API接入": [
        "HTTP 方法与状态码", "REST 资源设计", "请求头与鉴权", "API Key 安全存放", "Bearer Token",
        "OAuth 授权流程概念", "OpenAI 兼容接口调用", "流式响应处理", "超时与重试", "指数退避",
        "限流与配额管理", "错误码映射与用户提示", "分页与游标", "Webhook 接收与验签", "文件上传接口",
        "图片生成接口接入", "语音转文字接口", "向量检索接口概念", "第三方登录", "跨域 CORS",
        "接口文档阅读方法", "Mock 数据联调", "请求日志与脱敏", "幂等性设计", "缓存策略",
        "并发请求控制", "批量请求与断点续跑", "Token 用量统计", "成本预算与熔断", "环境变量管理",
        "多供应商切换", "接口版本兼容", "数据格式校验", "敏感信息不入日志", "接口测试清单",
        "SDK 与裸 HTTP 的取舍", "长任务轮询", "回调与通知", "签名算法入门", "接口故障排查顺序",
    ],
    "自动化工作流": [
        "GitHub Actions 基础", "定时任务 cron", "手动触发 workflow_dispatch", "Secrets 管理", "Actions 缓存",
        "自动提交数据回仓库", "并发组防重跑", "失败通知", "RSS 抓取与去重", "网页内容提取",
        "日报简报流水线", "多源信息聚合", "评分与过滤规则", "CSV/Excel 数据整理", "文件批量重命名",
        "图片批量压缩", "PDF 文本提取", "邮件自动发送", "消息推送机器人", "数据备份策略",
        "静态站点自动部署", "HTTPS 与域名绑定", "日志轮转", "任务幂等与断点续跑", "队列与批处理",
        "本地脚本定时运行", "云端与本地分工", "自动化成本核算", "人工确认节点设计", "异常告警分级",
        "数据质量检查", "去重算法选择", "增量同步", "版本化数据文件", "工作流可观测性",
        "低代码自动化工具取舍", "n8n 工作流概念", "脚本参数化", "自动化验收清单", "从手动到自动的迁移路径",
    ],
    "AI工具实操": [
        "提示词结构设计", "角色与约束写法", "少样本示例", "结构化输出 JSON", "提示词迭代方法",
        "AI 编程协作流程", "让 AI 先出计划再写代码", "代码审查提示词", "报错定位提示词", "重构提示词",
        "文档总结与提炼", "会议纪要整理", "日报生成", "选题与标题生成", "文案改写与润色",
        "图片生成提示词", "图片编辑与扩图", "语音合成与克隆边界", "语音转文字整理", "视频脚本生成",
        "知识库问答搭建", "智能体工具调用概念", "多模型分工", "免费额度管理", "模型选型方法",
        "AI 输出事实核查", "引用与溯源", "幻觉识别", "敏感数据不喂模型", "提示词模板库管理",
        "批量生成质量控制", "人工抽查流程", "AI 辅助学习法", "错题与复习卡片生成", "翻译与术语表",
        "数据清洗提示词", "表格公式生成", "正则表达式生成与验证", "AI 工具成本对比", "自动化与人工的边界",
    ],
    "接单实务": [
        "小单需求澄清", "报价拆分方法", "工时估算", "定金与尾款", "合同要点清单",
        "交付物定义", "修改次数约定", "客户沟通话术", "需求变更处理", "验收标准写法",
        "作品集页面结构", "案例展示写法", "服务页文案", "落地页接单拆解", "工具页接单拆解",
        "企业官网小单拆解", "数据整理小单拆解", "自动简报小单拆解", "报价过低的识别", "拒绝不合适订单",
        "平台接单规则意识", "私域获客基础", "转介绍维护", "售后与维护收费", "源码与部署交接",
        "域名与服务器责任划分", "客户素材收集清单", "演示与汇报", "催款沟通", "纠纷预防",
        "时间管理与排期", "多单并行管理", "外包协作边界", "版权与素材授权", "隐私与数据责任",
        "复盘与案例沉淀", "涨价时机判断", "长期客户维护", "接单风险清单", "从练习作品到收费作品",
    ],
}

SCENARIOS = [
    "个人作品集网站", "机械计算工具页", "传感器参数查询页", "每日简报系统", "接单服务落地页",
    "客户数据整理脚本", "手机端 H5 页面", "GitHub Actions 定时任务", "本地文件批处理工具",
    "API 数据看板", "表单收集页面", "课程作业展示页", "电商商品展示页", "后台管理小页面",
    "文件上传与下载功能", "搜索与筛选列表页", "内容收藏与已读管理", "价格计算器页面",
]

CONSTRAINTS = [
    "不用前端框架", "只用原生 JavaScript", "手机优先", "需要完整的错误处理", "需要加载与空状态",
    "预算有限优先免费方案", "需要可直接复制的模板", "注重页面性能", "注重无障碍", "需要日志便于排查",
    "需要失败重试", "注意密钥与隐私安全", "需要断点续跑", "需要人工确认节点", "代码要便于以后维护",
]

ANGLES = [
    "在{scenario}里，{topic}应该怎么做（约束：{constraint}）？请给出可直接套用的步骤和示例。",
    "{scenario}遇到{topic}问题时，排查顺序是什么（约束：{constraint}）？",
    "如何用{topic}提升{scenario}的体验或效率（约束：{constraint}）？请给出方案和取舍。",
    "新手做{scenario}时，{topic}最容易踩哪些坑（约束：{constraint}）？应该怎么避开？",
    "请为{scenario}设计一套{topic}方案（约束：{constraint}），并说明验收方法。",
    "{topic}在{scenario}中有哪些关键概念必须先搞懂（约束：{constraint}）？请举一个最小例子。",
    "如果{scenario}的{topic}已经做了一半发现不好用，应该如何重构（约束：{constraint}）？",
    "怎样验证{scenario}里的{topic}做对了（约束：{constraint}）？请给出自查清单。",
    "在{scenario}中，{topic}的低成本做法和高配做法分别是什么（约束：{constraint}）？",
    "请把{topic}拆成适合{scenario}的最小可用版本（约束：{constraint}），并给出后续迭代顺序。",
    "{scenario}需要接入或使用{topic}时，数据流和状态应该如何设计（约束：{constraint}）？",
    "面对{scenario}的真实用户反馈，{topic}应该优先改什么（约束：{constraint}）？请排序并说明理由。",
]

DIFFICULTY_GUIDANCE = {
    "beginner": "面向新手：先解释术语，只讲一个核心做法，步骤细到能照着做，不假设框架经验。",
    "intermediate": "面向有基础者：组合多个知识点，处理异常和状态，说明关键取舍。",
    "advanced": "面向进阶者：讲清架构取舍、边界条件、失败处理、性能或安全问题，不能只是把基础答案写长。",
}

SYSTEM_PROMPT = (
    "你是一名严谨的中文技术作者，为「AI自动化+前端」知识库写结构化条目。"
    "按【答案】【代码】【练习】【标签】四个小节输出，不要输出 JSON，不要在小节之外写解释。"
    "不编造不存在的 API、价格、政策或工具功能；不确定处写明以官方文档/控制台为准及核验方法。"
    "不生成代写代考、刷量、绕过平台规则、抓取他人隐私数据等违规内容。"
)


def normalize_question(text: str) -> str:
    """归一化问题文本，用于去重：去空白、标点、大小写与全半角差异。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)
    return text


def question_hash(text: str) -> str:
    return hashlib.sha256(normalize_question(text).encode("utf-8")).hexdigest()


def load_existing_hashes(path: Path) -> set[str]:
    hashes: set[str] = set()
    if not path.exists():
        return hashes
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("seed_hash"):
                hashes.add(str(entry["seed_hash"]))
            if entry.get("question"):
                hashes.add(question_hash(str(entry["question"])))
    return hashes


def category_sequence():
    """按权重平滑轮转分类，保证小批量试跑也能覆盖全部六类。"""
    total = sum(weight for _, weight in CATEGORY_WEIGHTS)
    current = {name: 0 for name, _ in CATEGORY_WEIGHTS}
    while True:
        for name, weight in CATEGORY_WEIGHTS:
            current[name] += weight
        chosen = max(CATEGORY_WEIGHTS, key=lambda item: current[item[0]])[0]
        current[chosen] -= total
        yield chosen


def candidate_stream(rng: random.Random):
    """无限生成候选选题：分类轮转 + 难度节奏 + 种子/场景/角度/约束组合。"""
    categories = category_sequence()
    difficulty_block: list[str] = []
    while True:
        if not difficulty_block:
            difficulty_block = DIFFICULTY_PATTERN[:]
            rng.shuffle(difficulty_block)
        category = next(categories)
        difficulty = difficulty_block.pop()
        topic = rng.choice(SEEDS[category])
        scenario = rng.choice(SCENARIOS)
        constraint = rng.choice(CONSTRAINTS)
        angle = rng.choice(ANGLES)
        question = angle.format(topic=topic, scenario=scenario, constraint=constraint)
        yield {
            "category": category,
            "difficulty": difficulty,
            "topic": topic,
            "question": question,
            "seed_hash": question_hash(question),
        }


def build_prompt(candidate: dict) -> str:
    return (
        f"分类：{candidate['category']}\n"
        f"难度：{candidate['difficulty']}（{DIFFICULTY_GUIDANCE[candidate['difficulty']]}）\n"
        f"问题：{candidate['question']}\n\n"
        "请返回 JSON 对象，字段如下：\n"
        '{"answer": "中文答案，先结论再步骤/原理/注意事项，约500-800字", '
        '"code": "可直接复制的代码、配置、模板或清单；接单类可为话术/表格模板", '
        '"exercise": "一个动手练习，含明确完成标准", '
        '"tags": ["3-6个检索标签"]}\n'
        "要求：答案脱离上下文可读；代码优先原生 HTML/CSS/JavaScript 或 Python 标准库，"
        "确需第三方库时写清安装方式；至少给出一个可验证点。"
    )


def call_api(base_url: str, model: str, api_key: str, prompt: str,
             max_tokens: int, timeout: float) -> tuple[dict, dict]:
    """调用 OpenAI 兼容接口，返回 (解析后的内容 dict, usage dict)。"""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
        "max_tokens": max_tokens,
        # GLM 思考模式会把正文放进 reasoning_content、content 为空，关掉思考只要 JSON。
        "enable_thinking": False,
        "thinking": {"type": "disabled"},
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    message = data["choices"][0]["message"]
    content = message.get("content") or message.get("reasoning_content") or ""
    usage = data.get("usage") or {}
    return parse_content(content), usage


def parse_content(content: str) -> dict:
    text = (content or "").strip()
    # GLM 思考文本会混在正文前：取最后一次出现的【答案】起的小节段。
    idx = text.rfind("【答案】")
    if idx >= 0:
        section = text[idx:]
        parts = re.split(r"【(答案|代码|练习|标签)】", section)
        fields = {}
        for i in range(1, len(parts) - 1, 2):
            fields[parts[i]] = parts[i + 1].strip()
        if fields.get("答案") and fields.get("代码"):
            return {"answer": fields.get("答案", ""), "code": fields.get("代码", ""),
                    "exercise": fields.get("练习", ""), "tags": fields.get("标签", "")}
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"模型返回中没有 JSON 对象，原文前200字：{text[:200]!r}")
    snippet = text[start:end + 1]
    try:
        parsed = json.loads(snippet)
    except json.JSONDecodeError:
        # GLM 常返回近似 JSON：无引号键、单引号、尾随逗号。逐级容错修复。
        repaired = re.sub(r"([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:", r'\1"\2":', snippet)
        repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
        try:
            parsed = json.loads(repaired)
        except json.JSONDecodeError:
            import ast
            try:
                parsed = ast.literal_eval(snippet)
            except (ValueError, SyntaxError) as exc:
                raise ValueError(f"JSON 解析失败：{exc}，原文前300字：{snippet[:300]!r}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("模型返回不是 JSON 对象")
    return parsed


def validate_content(content: dict) -> dict:
    answer = str(content.get("answer") or "").strip()
    code = str(content.get("code") or "").strip()
    exercise = str(content.get("exercise") or "").strip()
    tags = content.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,，、]", tags) if t.strip()]
    tags = [str(t).strip() for t in tags if str(t).strip()][:6]
    if len(answer) < 120:
        raise ValueError("answer 过短，疑似空话")
    if not code:
        raise ValueError("code 为空")
    if len(exercise) < 20:
        raise ValueError("exercise 过短")
    if not tags:
        raise ValueError("tags 为空")
    return {"answer": answer, "code": code, "exercise": exercise, "tags": tags}


class RateLimiter:
    """全局请求间隔控制，避免小并发时瞬间打满接口。"""

    def __init__(self, interval: float):
        self.interval = max(0.0, interval)
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        if self.interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_at)
            self._next_at = start + self.interval
        delay = start - time.monotonic()
        if delay > 0:
            time.sleep(delay)


def generate_one(candidate: dict, args, api_key: str,
                 limiter: RateLimiter) -> tuple[dict, int]:
    """生成单条，带有限重试；返回 (条目, 本条 Token 用量)。"""
    prompt = build_prompt(candidate)
    last_error: Exception | None = None
    for attempt in range(1, args.max_retries + 1):
        try:
            limiter.wait()
            content, usage = call_api(
                args.base_url, args.model, api_key, prompt,
                args.max_tokens, args.timeout,
            )
            fields = validate_content(content)
            total_tokens = int(usage.get("total_tokens") or 0)
            if total_tokens <= 0:
                # 接口没返回 usage 时按字符数粗估，保证预算闸门仍然有效。
                total_tokens = (len(prompt) + len(json.dumps(fields, ensure_ascii=False))) // 2
            entry = {
                "id": candidate["seed_hash"][:16],
                "category": candidate["category"],
                "question": candidate["question"],
                "answer": fields["answer"],
                "code": fields["code"],
                "exercise": fields["exercise"],
                "difficulty": candidate["difficulty"],
                "tags": fields["tags"],
                "created_at": datetime.now(timezone.utc).isoformat(),
                "quality": "AI生成",
                "seed_hash": candidate["seed_hash"],
                "usage": {
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                    "total_tokens": total_tokens,
                },
            }
            return entry, total_tokens
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
                ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
            last_error = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403):
                # 参数/鉴权类错误重试无意义，立即暴露，避免白烧时间。
                raise RuntimeError(f"接口返回 HTTP {exc.code}，请检查模型名与 API Key") from exc
            if attempt < args.max_retries:
                time.sleep(min(30.0, 2.0 ** attempt))
    raise RuntimeError(f"重试 {args.max_retries} 次仍失败：{last_error}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 AI自动化+前端 知识条目到 JSONL")
    parser.add_argument("--limit", type=int, default=100, help="本批最多生成条数（默认 100）")
    parser.add_argument("--token-budget", type=int, default=250_000,
                        help="本批 Token 上限，达到后自动停（默认 250000）")
    parser.add_argument("--resume", action="store_true",
                        help="断点续跑：跳过输出文件中已有的问题")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help=f"输出 JSONL 路径（默认 {DEFAULT_OUTPUT}）")
    parser.add_argument("--concurrency", type=int, default=4,
                        help="并发数（默认 1 串行；确认稳定后可设 2-3）")
    parser.add_argument("--interval", type=float, default=0.5,
                        help="两次请求之间的最小间隔秒数（默认 0.5）")
    parser.add_argument("--max-retries", type=int, default=2, help="单条失败重试上限（默认 3）")
    parser.add_argument("--max-tokens", type=int, default=3000, help="单条输出 Token 上限（默认 1600）")
    parser.add_argument("--timeout", type=float, default=150.0, help="单次请求超时秒数（默认 120）")
    parser.add_argument("--seed", type=int, default=20261231, help="选题随机种子（默认固定，便于复现）")
    parser.add_argument("--model", default=os.environ.get("SCNET_MODEL", DEFAULT_MODEL),
                        help=f"模型名（默认 {DEFAULT_MODEL}，可用环境变量 SCNET_MODEL 覆盖）")
    parser.add_argument("--base-url", default=os.environ.get("SCNET_BASE_URL", DEFAULT_BASE_URL),
                        help=f"OpenAI 兼容接口地址（默认 {DEFAULT_BASE_URL}）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只打印选题计划，不调用接口、不写文件")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.limit <= 0:
        print("--limit 必须为正整数", file=sys.stderr)
        return 2
    if args.token_budget <= 0:
        print("--token-budget 必须为正整数", file=sys.stderr)
        return 2
    concurrency = max(1, min(args.concurrency, 8))

    output_path = Path(args.output)
    existing_hashes = load_existing_hashes(output_path) if (args.resume or output_path.exists()) else set()
    if existing_hashes and not args.resume:
        print(f"提示：{output_path} 已有 {len(existing_hashes)} 个问题哈希，"
              "将自动跳过重复问题（等同断点续跑）。")

    rng = random.Random(args.seed)
    stream = candidate_stream(rng)
    planned_hashes = set(existing_hashes)

    def next_candidate() -> dict:
        while True:
            candidate = next(stream)
            if candidate["seed_hash"] in planned_hashes:
                continue
            planned_hashes.add(candidate["seed_hash"])
            return candidate

    if args.dry_run:
        print(f"选题计划（前 {args.limit} 条，不调用接口）：")
        for i in range(1, args.limit + 1):
            c = next_candidate()
            print(f"{i:>4}. [{c['category']}/{c['difficulty']}] {c['question']}")
        print(f"预计 Token：约 {args.limit * 2000:,}（按每条约 2000 估算）")
        return 0

    api_key = os.environ.get("SCNET_API_KEY", "").strip()
    if not api_key:
        print("缺少环境变量 SCNET_API_KEY。请在 GitHub 仓库 Settings → Secrets 中添加，"
              "或本地运行时临时注入；不要把 Key 写进代码或聊天。", file=sys.stderr)
        return 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(args.interval)
    write_lock = threading.Lock()
    generated = 0
    failed = 0
    total_tokens = 0
    submitted = 0

    print(f"开始生成：目标 {args.limit} 条，Token 上限 {args.token_budget:,}，"
          f"并发 {concurrency}，模型 {args.model}，输出 {output_path}")

    with output_path.open("a", encoding="utf-8") as out_fh:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {}
            # 先填满并发窗口，之后完成一条补一条，便于随时按预算停派发。
            while submitted < args.limit and total_tokens < args.token_budget:
                candidate = next_candidate()
                future = pool.submit(generate_one, candidate, args, api_key, limiter)
                futures[future] = candidate
                submitted += 1
                if len(futures) >= concurrency:
                    break

            while futures:
                for future in as_completed(list(futures)):
                    candidate = futures.pop(future)
                    try:
                        entry, used = future.result()
                    except RuntimeError as exc:
                        failed += 1
                        if generated == 0 and failed >= 5:
                            print("连续5条失败且0成功，判定接口/解析有系统性问题，提前停止本批。", file=sys.stderr)
                            for pending in futures:
                                pending.cancel()
                            futures.clear()
                            break
                        print(f"失败 [{candidate['category']}] {candidate['question'][:40]}…：{exc}")
                        if "HTTP 401" in str(exc) or "HTTP 403" in str(exc):
                            print("鉴权失败，停止本批生成。", file=sys.stderr)
                            for pending in futures:
                                pending.cancel()
                            futures.clear()
                            break
                    else:
                        with write_lock:
                            out_fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                            out_fh.flush()
                        generated += 1
                        total_tokens += used
                        if generated % 10 == 0 or generated == 1:
                            print(f"已生成 {generated} 条，累计 Token {total_tokens:,}"
                                  f" / {args.token_budget:,}，失败 {failed} 条")
                    # 补派发下一条（未达条数与预算上限时）。
                    if submitted < args.limit and total_tokens < args.token_budget:
                        candidate = next_candidate()
                        future = pool.submit(generate_one, candidate, args, api_key, limiter)
                        futures[future] = candidate
                        submitted += 1
                    break  # 回到 as_completed 重新等待，避免忙轮询

    print(f"本批结束：成功 {generated} 条，失败 {failed} 条，"
          f"累计 Token {total_tokens:,}（上限 {args.token_budget:,}）。")
    if total_tokens >= args.token_budget:
        print("已达到本批 Token 上限，自动停止。")
    return 0 if generated > 0 or failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
