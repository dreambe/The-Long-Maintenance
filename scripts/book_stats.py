#!/usr/bin/env python3
"""Count actual manuscript prose. Never generate or pad manuscript content."""
from pathlib import Path
from collections import defaultdict
import argparse
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]
TARGET = 1_000_001
EXPECTED = set(range(1, 121))
END = "<!-- END CHAPTER -->"

def prose(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return "\n".join(line for line in text.splitlines()
                     if not re.match(r"^\s*#{1,6}\s", line))

def hanzi(text):
    return sum(
        "\u3400" <= ch <= "\u4dbf" or "\u4e00" <= ch <= "\u9fff"
        or "\U00020000" <= ch <= "\U0003134f"
        for ch in text
    )

def collect():
    chapters = []
    occurrences = defaultdict(list)
    numbers = []
    for path in sorted((ROOT / "novel/volumes").glob("*/ch[0-9][0-9][0-9].md")):
        text = path.read_text(encoding="utf-8")
        body = prose(text)
        number = int(path.stem[2:])
        numbers.append(number)
        title = next((s.lstrip("#").strip() for s in text.splitlines()
                      if s.startswith("# ")), path.stem)
        item = {
            "chapter": number, "title": title,
            "path": str(path.relative_to(ROOT)),
            "hanzi": hanzi(body),
            "draft_finished": text.rstrip().endswith(END),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()
        }
        chapters.append(item)
        for para in re.split(r"\n\s*\n", body):
            p = re.sub(r"\s+", "", para)
            if hanzi(p) >= 100:
                occurrences[hashlib.sha256(p.encode()).hexdigest()].append(item["path"])
    completed = [c for c in chapters if c["draft_finished"]]
    total = sum(c["hanzi"] for c in chapters)
    finished_total = sum(c["hanzi"] for c in completed)
    complete_numbers = {c["chapter"] for c in completed}
    duplicates = [paths for paths in occurrences.values() if len(paths) > 1]
    numerical_gate = (complete_numbers == EXPECTED and len(numbers) == 120
                      and finished_total >= TARGET and not duplicates)
    return {
        "status": "全书初稿达到篇幅和章节门槛，仍须文学与连续性审校"
                  if numerical_gate else "未完稿",
        "counting_rule": "仅chNNN.md正文纯汉字；排除标题、HTML注释及全部规划/连续性资料",
        "required_hanzi_at_least": TARGET,
        "planned_chapters": 120,
        "draft_files": len(chapters),
        "finished_chapters": len(completed),
        "hanzi_all_written_prose": total,
        "hanzi_in_finished_chapters": finished_total,
        "remaining_hanzi_at_least": max(0, TARGET - finished_total),
        "missing_finished_chapters": sorted(EXPECTED - complete_numbers),
        "duplicate_chapter_numbers": sorted(n for n in set(numbers) if numbers.count(n) > 1),
        "repeated_long_paragraph_locations": duplicates[:30],
        "chapters": chapters
    }

def markdown(result):
    out = [
        "# 小说实际进度",
        "",
        "本文件由实际正文统计生成；计划字数与科学文章不计入。",
        "",
        f"**状态：{result['status']}。**",
        "",
        f"- 已完成章节：{result['finished_chapters']} / 120。",
        f"- 已完成章节正文：{result['hanzi_in_finished_chapters']:,} 纯汉字。",
        f"- 包括写作中的章节，当前已落盘正文：{result['hanzi_all_written_prose']:,} 纯汉字。",
        f"- 超过百万字的最低门槛：{TARGET:,} 纯汉字。",
        f"- 按已完成章节计算，仍差至少：{result['remaining_hanzi_at_least']:,} 纯汉字。",
        "",
        "完成标记只表示作者完成该章初稿，不代替跨章校对或出版级质量验收。",
        "",
        "| 章 | 标题 | 纯汉字 | 状态 |",
        "| --- | --- | ---: | --- |"
    ]
    for c in result["chapters"]:
        relative = c["path"].removeprefix("novel/")
        status = "初稿完成" if c["draft_finished"] else "写作中"
        title_cell = f"[{c['title']}]({relative})" if c["draft_finished"] else c["title"]
        out.append(f"| {c['chapter']:03d} | {title_cell} | {c['hanzi']:,} | {status} |")
    out.extend(["", "## 统计边界", "",
        "大纲、共享假设、参考文献、章标题、CONTINUITY编辑记录和本文均不计小说字数。",
        "重复长段落与重复章号会单独报告，不能以重复内容达到门槛。", ""])
    if result["repeated_long_paragraph_locations"]:
        out.extend(["## 待复核的重复长段落", "",
                    "存在完全相同的长段落；需要人工确认或修订，统计不自动删除正文。", ""])
    return "\n".join(out)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = collect()
    if args.write:
        (ROOT / "novel/PROGRESS.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (ROOT / "novel/PROGRESS.md").write_text(markdown(result), encoding="utf-8")
    summary = {k:v for k,v in result.items() if k not in ("chapters","missing_finished_chapters")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
