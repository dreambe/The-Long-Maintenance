#!/usr/bin/env python3
"""Measure existing manuscript prose. Never generate literary content."""
from pathlib import Path
from collections import defaultdict
import argparse, hashlib, json, re

ROOT = Path(__file__).resolve().parents[1]
TARGET = 1_000_001
EXPECTED = set(range(1, 121))
STATUS_PATH = ROOT / "chapter_status.json"

def prose(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return "\n".join(line for line in text.splitlines()
                     if not re.match(r"^\s*#{1,6}\s", line))

def hanzi(text):
    return sum("\u3400" <= c <= "\u4dbf" or "\u4e00" <= c <= "\u9fff"
               or "\U00020000" <= c <= "\U0003134f" for c in text)

def collect():
    approved = json.loads(STATUS_PATH.read_text()) if STATUS_PATH.exists() else {}
    chapters, numbers = [], []
    occurrences = defaultdict(list)
    forbidden = []
    editorial = []
    for path in sorted((ROOT / "volumes").glob("*/ch[0-9][0-9][0-9].md")):
        text = path.read_text(encoding="utf-8")
        body = prose(text)
        number = int(path.stem[2:])
        digest = hashlib.sha256(text.encode()).hexdigest()
        title = next((line[2:].strip() for line in text.splitlines()
                      if line.startswith("# ")), path.stem)
        receipt_candidates = [json.loads(receipt_path.read_text()).get(f"{number:03d}", {})
                              for receipt_path in sorted(path.parent.glob("AUTHOR_STATUS*.json"))]
        author_finished = any(receipt.get("status") == "draft_complete"
                              and receipt.get("sha256") == digest
                              and receipt.get("body_han") == hanzi(body)
                              and hanzi(body) > 0 and "人类" not in body
                              for receipt in receipt_candidates)
        item = {"chapter":number, "title":title,
                "path":str(path.relative_to(ROOT)), "hanzi":hanzi(body),
                "sha256":digest,
                "draft_finished":(approved.get(f"{number:03d}",{}).get("sha256")==digest or author_finished)}
        chapters.append(item)
        numbers.append(number)
        if "人类" in body:
            forbidden.append(item["path"])
        pattern = r"本章|前一章|第[零一二三四五六七八九十百千0-9]+章|本书|读者|作者|小说|正文|大纲|肉眼"
        for match in re.finditer(pattern, body):
            editorial.append({"path":item["path"], "term":match.group(),
                              "context":body[max(0,match.start()-30):match.end()+50]})
        for para in re.split(r"\n\s*\n",body):
            clean = re.sub(r"\s+","",para)
            if hanzi(clean) >= 100:
                occurrences[hashlib.sha256(clean.encode()).hexdigest()].append(item["path"])
    duplicates = [paths for paths in occurrences.values() if len(paths)>1]
    complete = [c for c in chapters if c["draft_finished"]]
    complete_numbers = {c["chapter"] for c in complete}
    finished_total = sum(c["hanzi"] for c in complete)
    duplicate_numbers = sorted(n for n in set(numbers) if numbers.count(n)>1)
    gate = (complete_numbers == EXPECTED and len(numbers)==120 and finished_total>=TARGET
            and not duplicates and not duplicate_numbers and not forbidden and not editorial)
    return {
        "status":"全书完整初稿；达到章节与篇幅门槛，仍须文学审校" if gate else "正式重写中，未完稿",
        "counting_rule":"仅新版chNNN.md正文纯汉字，排除标题、注释及全部规划/编辑资料",
        "required_hanzi_at_least":TARGET,"planned_chapters":120,
        "draft_files":len(chapters),"finished_chapters":len(complete),
        "hanzi_all_written_prose":sum(c["hanzi"] for c in chapters),
        "hanzi_in_finished_chapters":finished_total,
        "remaining_hanzi_at_least":max(0,TARGET-finished_total),
        "missing_finished_chapters":sorted(EXPECTED-complete_numbers),
        "duplicate_chapter_numbers":duplicate_numbers,
        "repeated_long_paragraph_locations":duplicates,
        "forbidden_term_locations":forbidden,"editorial_reference_locations":editorial,"chapters":chapters}

def markdown(result):
    lines=["# 第二版实际正文进度","",
           "本页从新版实际源稿生成，旧稿、细纲、试写设计与科学文章不计入。","",
           f"**状态：{result['status']}。**","",
           f"- 初稿完成章节：{result['finished_chapters']} / 120。",
           f"- 完成章节正文：{result['hanzi_in_finished_chapters']:,} 纯汉字。",
           f"- 连同写作中的章节，已落盘正文：{result['hanzi_all_written_prose']:,} 纯汉字。",
           f"- 全书最低门槛：{TARGET:,} 纯汉字。","",
           "完成状态来自作者完成回执并核对文件摘要及实际字数；修改后需重新核定。初稿完成不等于出版级逐句编辑。","",
           "| 章 | 标题 | 纯汉字 | 状态 |","| --- | --- | ---: | --- |"]
    for c in result["chapters"]:
        label="初稿完成" if c["draft_finished"] else "写作中"
        title_cell = f"[{c['title']}]({c['path']})" if c["draft_finished"] else c["title"]
        lines.append(f"| {c['chapter']:03d} | {title_cell} | {c['hanzi']:,} | {label} |")
    lines+=["","## 核对边界","",
            "仅技术核对章节编号、正文汉字、完全相同的长段落、指定禁词与阅读版结构；不声称自动验证文学质量。",""]
    return "\n".join(lines)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--mark",nargs="+",type=int)
    args=parser.parse_args()
    if args.mark:
        result=collect()
        status=json.loads(STATUS_PATH.read_text()) if STATUS_PATH.exists() else {}
        for number in args.mark:
            matches=[c for c in result["chapters"] if c["chapter"]==number]
            if len(matches)!=1:raise SystemExit(f"Not one chapter: {number}")
            c=matches[0]
            if c["hanzi"]<1:raise SystemExit(f"Empty chapter: {number}")
            if c["path"] in result["forbidden_term_locations"]:
                raise SystemExit(f"Forbidden term: {number}")
            status[f"{number:03d}"]={"sha256":c["sha256"],"stage":"author_draft_complete"}
        STATUS_PATH.write_text(json.dumps(status,ensure_ascii=False,indent=2)+"\n")
    result=collect()
    if args.write:
        (ROOT/"PROGRESS.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
        (ROOT/"PROGRESS.md").write_text(markdown(result))
    print(json.dumps({k:v for k,v in result.items()
                     if k not in ("chapters","missing_finished_chapters")},
                     ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
