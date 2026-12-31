#!/usr/bin/env python3
"""知识条目质检：查重、字段完整性、代码块存在率、随机抽查。

纯 Python 标准库实现。

示例：
    python3 quality_check.py
    python3 quality_check.py data/entries.jsonl --sample 10
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

REQUIRED_FIELDS = [
    "category", "question", "answer", "code", "exercise",
    "difficulty", "tags", "created_at", "quality",
]
VALID_DIFFICULTIES = {"beginner", "intermediate", "advanced"}


def normalize_question(text: str) -> str:
    """与 generate.py 相同的归一化口径，保证查重一致。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def shingles(text: str, size: int = 3) -> set[str]:
    """字符片段集合，用于近似重复的 Jaccard 相似度。"""
    if len(text) <= size:
        return {text} if text else set()
    return {text[i:i + size] for i in range(len(text) - size + 1)}


def load_entries(path: Path) -> tuple[list[dict], list[int]]:
    entries: list[dict] = []
    bad_lines: list[int] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                bad_lines.append(lineno)
                continue
            if isinstance(entry, dict):
                entry["_line"] = lineno
                entries.append(entry)
            else:
                bad_lines.append(lineno)
    return entries, bad_lines


def find_exact_duplicates(entries: list[dict]) -> list[list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for entry in entries:
        key = normalize_question(str(entry.get("question") or ""))
        if key:
            groups[key].append(entry)
    return [group for group in groups.values() if len(group) > 1]


def find_near_duplicates(entries: list[dict], threshold: float,
                         max_pairs: int = 50) -> list[tuple[float, dict, dict]]:
    """用片段倒排索引找候选对，避免几万条两两比较。

    只统计共享片段数达到下限的候选对，再算 Jaccard；高频片段
    （出现在过多条目中）不进索引，避免候选爆炸。
    """
    normalized = [normalize_question(str(e.get("question") or "")) for e in entries]
    shingle_sets = [shingles(text) for text in normalized]
    exact_keys = set(normalized)

    posting: dict[str, list[int]] = defaultdict(list)
    for idx, grams in enumerate(shingle_sets):
        for gram in grams:
            posting[gram].append(idx)

    # 出现在超过 2% 条目中的片段区分度太低，跳过。
    freq_cap = max(20, len(entries) // 50)
    shared_counts: Counter[tuple[int, int]] = Counter()
    for idx, grams in enumerate(shingle_sets):
        neighbours: Counter[int] = Counter()
        for gram in grams:
            holders = posting[gram]
            if len(holders) > freq_cap:
                continue
            for other in holders:
                if other > idx:
                    neighbours[other] += 1
        for other, shared in neighbours.items():
            # Jaccard 达到阈值时共享片段至少为较小集合的 threshold 倍量级，
            # 这里用保守下限过滤，减少无效计算。
            smaller = min(len(grams), len(shingle_sets[other]))
            if smaller and shared >= max(3, int(smaller * threshold * 0.6)):
                shared_counts[(idx, other)] = shared

    pairs: list[tuple[float, dict, dict]] = []
    for (i, j) in shared_counts:
        if normalized[i] == normalized[j]:
            continue  # 完全重复单独报告
        union = shingle_sets[i] | shingle_sets[j]
        if not union:
            continue
        similarity = len(shingle_sets[i] & shingle_sets[j]) / len(union)
        if similarity >= threshold:
            pairs.append((similarity, entries[i], entries[j]))
    pairs.sort(key=lambda item: item[0], reverse=True)
    return pairs[:max_pairs]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="知识条目质检报告")
    parser.add_argument("path", nargs="?", default="data/entries.jsonl",
                        help="条目 JSONL 路径（默认 data/entries.jsonl）")
    parser.add_argument("--sample", type=int, default=10,
                        help="随机抽查打印条数（默认 10）")
    parser.add_argument("--seed", type=int, default=None,
                        help="抽查随机种子；不填则每次随机")
    parser.add_argument("--near-threshold", type=float, default=0.75,
                        help="近似重复 Jaccard 阈值（默认 0.75）")
    args = parser.parse_args(argv)

    path = Path(args.path)
    if not path.exists():
        print(f"文件不存在：{path}。先运行 generate.py 生成条目。", file=sys.stderr)
        return 2

    entries, bad_lines = load_entries(path)
    total = len(entries)
    print(f"=== 质检报告：{path} ===")
    print(f"条目总数：{total}")
    if bad_lines:
        print(f"无法解析的行：{len(bad_lines)} 行，行号 {bad_lines[:20]}")
    if total == 0:
        print("暂无条目，先试跑：python3 generate.py --limit 100")
        return 0

    # 字段完整性
    missing_counter: Counter[str] = Counter()
    empty_counter: Counter[str] = Counter()
    invalid_difficulty = 0
    for entry in entries:
        for field in REQUIRED_FIELDS:
            if field not in entry:
                missing_counter[field] += 1
            elif field == "tags":
                if not entry[field]:
                    empty_counter[field] += 1
            elif not str(entry[field]).strip():
                empty_counter[field] += 1
        if entry.get("difficulty") not in VALID_DIFFICULTIES:
            invalid_difficulty += 1
    print("\n--- 字段完整性 ---")
    for field in REQUIRED_FIELDS:
        ok = total - missing_counter[field] - empty_counter[field]
        print(f"{field:<12} 完整 {ok}/{total}（{ok / total:.1%}）"
              f" 缺失 {missing_counter[field]}，为空 {empty_counter[field]}")
    print(f"难度取值非法：{invalid_difficulty} 条")

    # 分布
    print("\n--- 分布 ---")
    for label, field in (("分类", "category"), ("难度", "difficulty"), ("质量标记", "quality")):
        counter = Counter(str(e.get(field) or "（空）") for e in entries)
        parts = "，".join(f"{name} {count}（{count / total:.1%}）"
                          for name, count in counter.most_common())
        print(f"{label}：{parts}")

    # 代码块存在率与答案长度
    with_code = sum(1 for e in entries if str(e.get("code") or "").strip())
    answer_lengths = [len(str(e.get("answer") or "")) for e in entries]
    short_answers = sum(1 for n in answer_lengths if n < 200)
    long_answers = sum(1 for n in answer_lengths if n > 2000)
    print("\n--- 内容指标 ---")
    print(f"代码块存在率：{with_code}/{total}（{with_code / total:.1%}）")
    print(f"答案长度：平均 {sum(answer_lengths) / total:.0f} 字，"
          f"过短（<200字）{short_answers} 条，过长（>2000字）{long_answers} 条")

    # Token 对账（生成器写入的 usage）
    total_tokens = sum(int((e.get("usage") or {}).get("total_tokens") or 0)
                       for e in entries)
    if total_tokens:
        print(f"累计 Token（usage 记录）：{total_tokens:,}，条均 {total_tokens / total:.0f}")

    # 查重
    exact_groups = find_exact_duplicates(entries)
    exact_count = sum(len(g) - 1 for g in exact_groups)
    print("\n--- 查重 ---")
    print(f"完全重复：{len(exact_groups)} 组，多余条目 {exact_count} 条")
    for group in exact_groups[:10]:
        lines = "、".join(str(e["_line"]) for e in group)
        print(f"  行 {lines}：{group[0].get('question')}")

    near_pairs = find_near_duplicates(entries, args.near_threshold)
    print(f"近似重复（相似度 ≥ {args.near_threshold}）：{len(near_pairs)} 对（最多展示 50 对）")
    for similarity, first, second in near_pairs[:20]:
        print(f"  {similarity:.2f} 行{first['_line']}「{first.get('question')}」")
        print(f"       行{second['_line']}「{second.get('question')}」")

    # 随机抽查
    sample_size = min(max(args.sample, 0), total)
    if sample_size:
        rng = random.Random(args.seed)
        sample = rng.sample(entries, sample_size)
        print(f"\n--- 随机抽查 {sample_size} 条（人工核对正确性与代码可运行性）---")
        for i, entry in enumerate(sample, start=1):
            print(f"\n[{i}] 行{entry['_line']} [{entry.get('category')}/{entry.get('difficulty')}"
                  f"/{entry.get('quality')}] {entry.get('question')}")
            print(f"标签：{', '.join(str(t) for t in (entry.get('tags') or []))}")
            print(f"答案：{entry.get('answer')}")
            print(f"代码/模板：\n{entry.get('code')}")
            print(f"练习：{entry.get('exercise')}")

    print("\n=== 质检结束 ===")
    print("提醒：抽查通过不等于整批已验证；只有逐条人工核对并复现成功的条目才能标「已验证」。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
