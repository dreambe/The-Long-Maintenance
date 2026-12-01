#!/usr/bin/env python3
"""Package completed, existing prose as EPUB and UTF-8 text. Generates no story."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import html
import json
import re
import zipfile
import xml.etree.ElementTree as ET
import book_stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "edition"
VOLUME_NAMES = ['余量', '第二双手', '两次出发', '断开之后', '没有返回者', '层与轨道', '共同的损伤', '新的身体', '先到的消息', '正在抵达', '停战以后', '没有总返回地址']
XML_DECL = '<?xml version="1.0" encoding="utf-8"?>\n'
CSS = """
body { margin: 5%; font-family: serif; line-height: 1.8; }
h1 { font-size: 1.65em; line-height: 1.45; margin: 1.8em 0 1.5em; }
h2 { font-size: 1.25em; margin-top: 1.8em; }
p { margin: 0 0 .65em; text-indent: 2em; orphans: 2; widows: 2; }
.title p, .note { text-indent: 0; }
hr.scene { border: 0; border-top: 1px solid currentColor; width: 3em; margin: 2em auto; opacity: .35; }
.title { margin-top: 20%; }
.subtitle { font-size: 1.2em; }
nav ol { line-height: 1.8; }
nav > ol > li { margin-bottom: .8em; }
a { text-decoration: none; }
"""

def xhtml(title, body, body_class=""):
    return (XML_DECL +
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">'
        '<head><meta charset="utf-8"/><title>' + html.escape(title) + '</title>'
        '<link rel="stylesheet" type="text/css" href="book.css"/></head>'
        '<body class="' + body_class + '">' + body + '</body></html>')

def chapter_html(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    blocks = []
    for block in re.split(r"\n\s*\n", text):
        lines = block.splitlines()
        if re.fullmatch(r"(?:[\s*_-]{3,}|\s*＊\s*)", block):
            blocks.append('<hr class="scene"/>')
        elif len(lines) == 1 and re.match(r"^#{1,6}\s", lines[0]):
            level = min(len(lines[0]) - len(lines[0].lstrip("#")), 3)
            content = re.sub(r"^#{1,6}\s+", "", lines[0])
            blocks.append("<h%d>%s</h%d>" % (level, html.escape(content), level))
        else:
            blocks.append("<p>" + html.escape("\n".join(lines)) + "</p>")
    return "\n".join(blocks)

def validate_epub(path, expected_chapters):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/epub+zip"
        assert z.testzip() is None
        names = set(z.namelist())
        for name in names:
            if name.endswith((".xml", ".opf", ".xhtml")):
                root = ET.fromstring(z.read(name))
                if name.endswith(".xhtml"):
                    for node in root.iter():
                        target = node.attrib.get("href")
                        if target and not target.startswith(("https:", "http:", "#")):
                            target = target.split("#", 1)[0]
                            assert "OEBPS/" + target in names, (name, target)
        opf = ET.fromstring(z.read("OEBPS/content.opf"))
        ns = {"o": "http://www.idpf.org/2007/opf"}
        manifest = {node.attrib["id"]: node.attrib["href"]
                    for node in opf.findall("o:manifest/o:item", ns)}
        spine = opf.findall("o:spine/o:itemref", ns)
        chapters = [n for n in spine if n.attrib["idref"].startswith("ch")]
        assert len(chapters) == expected_chapters
        for node in spine:
            assert node.attrib["idref"] in manifest
        for href in manifest.values():
            assert "OEBPS/" + href in names
        return len(names)

def main():
    stats = book_stats.collect()
    if (stats["finished_chapters"] != 120
        or stats["missing_finished_chapters"]
        or stats["duplicate_chapter_numbers"]
        or stats["repeated_long_paragraph_locations"]
        or stats["forbidden_term_locations"]
        or stats["editorial_reference_locations"]
        or stats["hanzi_in_finished_chapters"] < book_stats.TARGET):
        raise SystemExit("Refusing complete edition: manuscript has not passed chapter/length gates.")
    chapters = sorted(stats["chapters"], key=lambda c: c["chapter"])
    digest = hashlib.sha256()
    for c in chapters:
        digest.update(c["path"].encode("utf-8"))
        digest.update(bytes.fromhex(c["sha256"]))
    source_hash = digest.hexdigest()
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    title = "漫长的维护·第二版"
    entries = {}
    total = stats["hanzi_in_finished_chapters"]
    cover_body = (
        "<h1>漫长的维护·第二版</h1><p class=\"subtitle\">The Long Maintenance</p>"
        "<p>十二卷 · 一百二十章 · 长篇科幻小说完整初稿</p>"
        "<p>正文 " + format(total, ",") + " 汉字（不计章标题、提纲与编辑资料）。</p>"
        "<p>一颗无人星球，随后出现多条各自继续的历史。</p>"
        "<p>光谱、振动、温度梯度与化学浓度，构成这些主体各自能够取得的世界。</p>"
        "<p class=\"note\">本版仅收录小说。科学探讨及参考资料另见项目仓库。</p>"
    )
    entries["title.xhtml"] = xhtml(title, cover_body, "title")
    entries["book.css"] = CSS
    manifest_items = [
        '<item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>',
        '<item id="css" href="book.css" media-type="text/css"/>',
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
    ]
    spine_items = ['<itemref idref="title"/>', '<itemref idref="nav" linear="no"/>']
    nav = ['<nav epub:type="toc" id="toc"><h1>目录</h1><ol>']
    text_blocks = [title, "长篇科幻小说完整初稿", ""]
    previous_volume = None
    for c in chapters:
        number = c["chapter"]
        volume = (number - 1) // 10
        if volume != previous_volume:
            if previous_volume is not None:
                nav.append("</ol></li>")
            vtitle = "第%d卷　%s" % (volume + 1, VOLUME_NAMES[volume])
            nav.append('<li><span>' + html.escape(vtitle) + '</span><ol>')
            text_blocks.extend(["", vtitle, ""])
            previous_volume = volume
        raw = (ROOT / c["path"]).read_text(encoding="utf-8")
        clean = re.sub(r"<!--.*?-->", "", raw, flags=re.S).strip()
        text_blocks.append(re.sub(r"(?m)^#{1,6}\s+", "", clean))
        text_blocks.append("")
        filename = "ch%03d.xhtml" % number
        item_id = "ch%03d" % number
        entries[filename] = xhtml(c["title"], chapter_html(raw))
        manifest_items.append('<item id="%s" href="%s" media-type="application/xhtml+xml"/>' %
                              (item_id, filename))
        spine_items.append('<itemref idref="%s"/>' % item_id)
        nav.append('<li><a href="%s">%s</a></li>' % (filename, html.escape(c["title"])))
    nav.extend(["</ol></li>", "</ol></nav>"])
    entries["nav.xhtml"] = xhtml("目录", "\n".join(nav))
    opf = (XML_DECL +
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="book-id">urn:sha256:' + source_hash + '</dc:identifier>'
        '<dc:title>漫长的维护·第二版</dc:title><dc:language>zh-CN</dc:language>'
        '<meta property="dcterms:modified">' + modified + '</meta>'
        '<dc:description>十二卷一百二十章科幻长篇完整初稿。</dc:description>'
        '</metadata><manifest>' + "".join(manifest_items) + '</manifest><spine>' +
        "".join(spine_items) + '</spine></package>')
    container = (XML_DECL +
        '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>')
    OUT.mkdir(exist_ok=True)
    epub_path = OUT / "The-Long-Maintenance-v2.epub"
    with zipfile.ZipFile(epub_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        for name, content in entries.items():
            z.writestr("OEBPS/" + name, content, compress_type=zipfile.ZIP_DEFLATED)
    count = validate_epub(epub_path, len(chapters))
    txt_path = OUT / "The-Long-Maintenance-v2.txt"
    txt_path.write_text("\n\n".join(text_blocks).rstrip() + "\n", encoding="utf-8")
    manifest = {
        "title": title, "edition": "完整初稿", "chapters": len(chapters),
        "novel_body_hanzi": total, "source_sha256": source_hash,
        "built_utc": modified, "epub_entries_validated": count,
        "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in [epub_path, txt_path]}
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "README.md").write_text(
        "# 阅读版\n\n"
        "- [EPUB电子书](The-Long-Maintenance-v2.epub)：分卷、分章目录，可调整字号。\n"
        "- [UTF-8纯文本全集](The-Long-Maintenance-v2.txt)：完整小说正文。\n"
        "- [科学文章](../../paper/ARTICLE.md)：独立的较短思想实验。\n\n"
        "正文共%d章、%s纯汉字；排除章标题、提纲、论文与编辑资料。\n\n"
        "本版为完整初稿；逐章源稿位于[小说目录](../PROGRESS.md)。\n"
        % (len(chapters), format(total, ",")), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
