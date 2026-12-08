import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DEFAULT_MARGIN = 2.5
CREATE_LOCK = threading.Lock()
EDITOR_REQUESTED = False
NO_OPEN = False
SERVER_TOKEN = ""

BOX_KINDS = ("note", "tip", "warn")
BOX_KIND_TITLE = {"note": "注", "tip": "技巧", "warn": "注意"}
BOX_KIND_TEXT = {
    "note": "提示框适合放补充说明、术语解释与延伸阅读。",
    "tip": "技巧框适合放推导捷径、实现建议与经验规则。",
    "warn": "注意框适合放常见错误、前提条件与边界情形。",
}

DEFAULT_BOXES = [
    {"kind": "note", "title": "注", "text": BOX_KIND_TEXT["note"]},
    {"kind": "tip", "title": "技巧", "text": BOX_KIND_TEXT["tip"]},
    {"kind": "warn", "title": "注意", "text": BOX_KIND_TEXT["warn"]},
]

DEFAULT_CONFIG = {
    "mode": "paper",
    "margin": DEFAULT_MARGIN,
    "tables": True,
    "figures": True,
    "theorems": True,
    "cetz": False,
    "ratio": "16-9",
    "accent": "#2f5d8a",
    "boxes": DEFAULT_BOXES,
}

FONTS_TEMPLATE = r"""// 字体设置：Fandol（中文）+ TeX Gyre Pagella / Heros（西文）+ TeX Gyre Pagella Math（数学）
// 用法：文档开头 #import "prem.typ": *，随后 #show: conf
// 编译：typst compile main.typ

#let latin = "TeX Gyre Pagella"
#let cjk = "FandolSong"

// 无衬线：西文 Heros，中文黑体
#let heiti(body) = text(font: ("TeX Gyre Heros", "FandolHei"), body)
// 楷体：中文用 FandolKai，西文保持 Pagella
#let kaishu(body) = text(font: (latin, "FandolKai"), body)
// 仿宋
#let fangsong(body) = text(font: (latin, "FandolFang R"), body)
// 等宽：按 x 高度与正文对齐（431/469）
#let mono(body) = box(text(font: "Latin Modern Mono", size: 1.088em, body))
"""

IMAGE_TEXT_TEMPLATE = r"""
// 左图右文：图占 width 指定的栏宽，正文在右栏顶部对齐
#let image-text(img, body, width: 46%, gutter: 1.4em) = grid(
  columns: (width, 1fr),
  gutter: gutter,
  align: (center, left),
  img,
  body,
)
"""

CETZ_IMPORT = r"""
// cetz：坐标、曲线与几何图形
#import "@preview/cetz:0.4.2": canvas, draw
"""

SETTINGS_TEMPLATE = r"""
// 本模板的默认配置，可直接修改
#let page-margin = __MARGIN__cm
#let center-tables = __CENTER_TABLES__
#let center-figures = __CENTER_FIGURES__
#let accent = rgb("__ACCENT__")
"""

BOXES_TEMPLATE = r"""
// 提示框：左侧色条 + 浅色底，换颜色只需改 boxed 的第一个参数
#let boxed(accent, title: none, body) = block(
  width: 100%,
  inset: (x: 1em, y: 0.7em),
  radius: 3pt,
  fill: accent.lighten(93%),
  stroke: (left: 2.5pt + accent),
  above: 1em,
  below: 1em,
)[
  #set par(first-line-indent: 0pt, spacing: 0.7em)
  #if title != none [
    #text(size: 0.95em, weight: "bold", fill: accent.darken(15%))[#title]
    #parbreak()
  ]
  #body
]

#let note(body, title: [注]) = boxed(rgb("#356a99"), title: title, body)
#let tip(body, title: [技巧]) = boxed(rgb("#3f7a5a"), title: title, body)
#let warn(body, title: [注意]) = boxed(rgb("#a5662b"), title: title, body)
"""

MATH_TEMPLATE = r"""
// 定理类环境共用一个计数器；证明以右端方块结束
#let theorem-counter = counter("theorem")

#let theorem-block(kind, body, title: none, color: rgb("#356a99")) = block(
  width: 100%,
  inset: (x: 0.9em, y: 0.6em),
  radius: 3pt,
  fill: color.lighten(94%),
  stroke: (left: 2pt + color),
  above: 0.9em,
  below: 0.9em,
)[
  #set par(first-line-indent: 0pt, spacing: 0.6em)
  #theorem-counter.step()
  #text(weight: "bold", fill: color.darken(20%))[#kind #context theorem-counter.display()#if title != none [（#title）]]
  #parbreak()
  #body
]

#let theorem(body, title: none) = theorem-block("定理", body, title: title)
#let lemma(body, title: none) = theorem-block("引理", body, title: title)
#let corollary(body, title: none) = theorem-block("推论", body, title: title)
#let definition(body, title: none) = theorem-block("定义", body, title: title, color: rgb("#3f7a5a"))

#let proof(body) = block(
  width: 100%,
  inset: (x: 0.9em, y: 0.6em),
  radius: 3pt,
  fill: luma(248),
  stroke: (left: 1.5pt + luma(170)),
  above: 0.8em,
  below: 1em,
)[
  #set par(first-line-indent: 0pt, spacing: 0.6em)
  #text(weight: "bold")[证明.] #body #h(1fr) $square$
]
"""

PAPER_DEFS = r"""
// 标题页：对应 \maketitle，标题 \LARGE 加粗，作者与日期 \normalsize
#let cover(title: [], subtitle: none, author: none, date: none) = align(center)[
  #set par(spacing: 0pt)
  #v(4.2em)
  #text(size: 17.28pt, weight: "bold")[#title]
  #if subtitle != none [
    #v(16.7pt)
    #text(size: 17.28pt, weight: "bold")[#subtitle]
  ]
  #if author != none [
    #v(24.8pt)
    #text(size: 11pt)[#author]
  ]
  #if date != none [
    #v(if author != none { 9pt } else { 24.8pt })
    #text(size: 11pt)[#date]
  ]
]

// 摘要：左右各缩进 2.5em，10pt，标题居中加粗
#let abstract-block(body) = block(
  inset: (left: 2.5em, right: 2.5em),
  above: 3.18em,
  below: 1.2em,
)[
  #align(center)[#text(size: 10pt, weight: "bold")[摘要]]
  #v(5.5pt)
  #block[
    #set text(size: 10pt)
    #set par(leading: 0.76em, spacing: 0.76em)
    #body
  ]
]
"""

PAPER_CONF = r"""
#let conf(body) = {
  set page(paper: "a4", margin: page-margin, numbering: "1", number-align: center)
  set text(font: (latin, cjk), size: 11pt, lang: "zh", region: "cn")
  // 行距 0.8em 对应 ctex 的 1.3 倍行距；段间距取一行
  set par(
    justify: true,
    leading: 0.8em,
    spacing: 0.8em,
    first-line-indent: (amount: 2em, all: true),
  )
  set list(indent: 2em, spacing: 0.55em)
  set enum(indent: 2em, spacing: 0.55em)

  // 节标题：\Large / \large / \normalsize 加粗，编号与标题间空 1em
  set heading(numbering: "1.1")
  show heading: it => {
    let (size, above, below) = if it.level == 1 {
      (14.4pt, 1.83em, 1.25em)
    } else if it.level == 2 {
      (12pt, 1.3em, 1.23em)
    } else {
      (11pt, 1.1em, 0.55em)
    }
    let num = if it.numbering != none {
      numbering(it.numbering, ..counter(heading).at(it.location())) + h(1em)
    }
    block(above: above, below: below, sticky: true)[
      #set par(first-line-indent: 0pt)
      #text(font: (latin, cjk), size: size, weight: "bold")[#num#it.body]
    ]
  }

  show math.equation: set text(font: "TeX Gyre Pagella Math")
  show math.equation.where(block: true): set block(above: 10pt, below: 10pt)

  if center-tables {
    show table: it => align(center, it)
  }
  if center-figures {
    show figure: set align(center)
    show figure.caption: it => align(center, it)
    show image: it => align(center, it)
  }

  // 强调：中文用楷体，西文用 Pagella 斜体
  show emph: it => text(font: (latin, "FandolKai"), style: "italic", it.body)

  body
}
"""

SLIDES_DEFS = r"""
// 幻灯片：标题页、章节页与内容页都用显式组件，不依赖额外主题包
#let title-slide(title: [], subtitle: none, author: none, date: none) = align(center + horizon)[
  #set par(spacing: 0.5em)
  #text(size: 2.2em, weight: "bold", fill: accent)[#title]
  #if subtitle != none [
    #v(0.3em)
    #text(size: 1.25em, fill: luma(100))[#subtitle]
  ]
  #if author != none [
    #v(2.2em)
    #text(size: 0.95em)[#author]
  ]
  #if date != none [
    #v(0.2em)
    #text(size: 0.85em, fill: luma(130))[#date]
  ]
]

#let slide(title: none, body) = {
  pagebreak(weak: true)
  block(width: 100%, below: 1.1em)[
    #set par(first-line-indent: 0pt)
    #text(size: 1.5em, weight: "bold", fill: accent)[#title]
    #v(0.15em)
    #line(length: 100%, stroke: 0.8pt + accent)
  ]
  body
}

#let section-slide(title) = {
  pagebreak(weak: true)
  align(center + horizon)[
    #text(size: 1.9em, weight: "bold", fill: accent)[#title]
  ]
}
"""

SLIDES_CONF = r"""
#let conf(body) = {
  set page(
    paper: "__PAPER__",
    margin: page-margin,
    numbering: "1",
    number-align: right,
  )
  set text(font: (latin, cjk), size: 18pt, lang: "zh", region: "cn")
  set par(
    justify: false,
    leading: 0.95em,
    spacing: 0.8em,
    first-line-indent: 0pt,
  )
  set list(indent: 1.2em, spacing: 0.55em)
  set enum(indent: 1.2em, spacing: 0.55em)

  show math.equation: set text(font: "TeX Gyre Pagella Math")
  show math.equation.where(block: true): set block(above: 10pt, below: 10pt)

  if center-tables {
    show table: it => align(center, it)
  }
  if center-figures {
    show figure: set align(center)
    show figure.caption: it => align(center, it)
    show image: it => align(center, it)
  }

  show emph: it => text(font: (latin, "FandolKai"), style: "italic", it.body)

  body
}
"""

PAPER_HEAD = r"""// 编译：typst compile main.typ
#import "prem.typ": *

#show: conf
#set document(title: "论文中文标题")

#cover(
  title: "论文中文标题",
  subtitle: "English Subtitle",
  author: [作者姓名 #h(1em) 合作者姓名 \ 单位名称],
  date: [],
)

#abstract-block[
  摘要示例：中文正文使用 FandolSong（宋体），西文使用 TeX Gyre Pagella，数学使用 TeX Gyre Pagella Math。
]

= 引言
这是中文正文示例，_楷体用于强调_，*宋体加粗用于强调*，#heiti[黑体用于无衬线文字]，#mono[code/path.sh] 使用等宽字体。

行内公式 $x_i in bb(R)^d$，行间公式：
$ cal(L)(theta) = sum_(i=1)^n norm(f_theta (x_i) - y_i)_2^2 + lambda norm(theta)_1 . $

== 字体对照
中文正文与加粗使用宋体，强调使用楷体，节标题使用宋体加粗。西文正文、无衬线、等宽分别使用 Pagella、Heros、Latin Modern Mono。

== 表格与图
表格默认居中，图与其题注默认居中；两者都由 prem.typ 顶部的开关控制。

#table(
  columns: (auto, auto, 1fr),
  stroke: none,
  align: (left, center, left),
  table.hline(stroke: 0.5pt),
  [项目], [字体], [用途],
  table.hline(stroke: 0.5pt),
  [正文], [FandolSong], [中文段落与标题],
  [西文], [TeX Gyre Pagella], [拉丁字母与数字],
  [数学], [TeX Gyre Pagella Math], [行内与行间公式],
  table.hline(stroke: 0.5pt),
)

#figure(
  block(
    width: 60%,
    height: 3.2cm,
    radius: 3pt,
    fill: luma(238),
    stroke: 1pt + luma(190),
    align(center + horizon, text(fill: luma(120))[示例图占位]),
  ),
  caption: [示例图：默认居中，题注也居中],
)

左图右文：把图放在左栏，文字放在右栏。

#block(above: 0.6em, below: 0.6em)[
  #set par(justify: false)
  #mono[image-text(image("figure.png", width: 100%), [说明文字])]
]
"""

SLIDES_HEAD = r"""// 编译：typst compile main.typ
#import "prem.typ": *

#show: conf
#set document(title: "幻灯片标题")

#title-slide(
  title: "幻灯片标题",
  subtitle: "English Subtitle",
  author: "作者姓名",
  date: [2026 年 12 月],
)

#slide(title: "要点")[
  - 第一点：一页只讲一件事
  - 第二点：公式与列表保持大字号
  - 第三点：#mono[slide] 组件会自动分页
]

#slide(title: "公式")[
  行内公式 $x_i in bb(R)^d$ 与行间公式：

  $ cal(L)(theta) = sum_(i=1)^n norm(f_theta (x_i) - y_i)_2^2 + lambda norm(theta)_1 $
]

#slide(title: "表格与图")[
  #table(
    columns: (auto, auto, 1fr),
    stroke: none,
    align: (left, center, left),
    table.hline(stroke: 0.5pt),
    [项目], [字体], [用途],
    table.hline(stroke: 0.5pt),
    [正文], [FandolSong], [中文段落与标题],
    [西文], [TeX Gyre Pagella], [拉丁字母与数字],
    table.hline(stroke: 0.5pt),
  )

  #v(1em)

  #figure(
    block(
      width: 70%,
      height: 3.2cm,
      radius: 3pt,
      fill: luma(238),
      stroke: 1pt + luma(190),
      align(center + horizon, text(fill: luma(120))[示例图占位]),
    ),
    caption: [示例图：默认居中，题注也居中],
  )
]
"""

THEOREM_DEMO = r"""
= 定理与证明
#theorem[对任意实数 $x$，有 $x^2 >= 0$。]
#proof[由 $x^2 = x dot x$ 与实数的有序性直接得到。]

#definition(title: [二次型])[形如 $sum_(i,j) a_(i j) x_i x_j$ 的齐次多项式称为二次型。]

#lemma[若 $A$ 为对称矩阵，则 $A$ 的二次型为实值。]
#corollary[对称矩阵的特征值均为实数。]
"""

THEOREM_SLIDE = r"""
#slide(title: "定理与证明")[
  #theorem[对任意实数 $x$，有 $x^2 >= 0$。]
  #proof[由 $x^2 = x dot x$ 与实数的有序性直接得到。]
]
"""

CETZ_BODY = r"""canvas({
    import draw: *
    line((0, 0), (6.4, 0))
    line((0, -1.2), (0, 1.2))
    let pts = range(0, 65).map(i => (i * 0.1, calc.sin(i * 0.1)))
    line(..pts, stroke: rgb("#356a99"))
  })"""

CETZ_DEMO = """
== 绘图
#figure(
  """ + CETZ_BODY + """,
  caption: [cetz 绘制的正弦曲线],
)
"""

CETZ_SLIDE = """
#slide(title: "绘图")[
  #figure(
    """ + CETZ_BODY + """,
    caption: [cetz 绘制的正弦曲线],
  )
]
"""


def typst_string(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def typst_bool(value):
    return "true" if value else "false"


def build_prem(config):
    parts = [FONTS_TEMPLATE, IMAGE_TEXT_TEMPLATE]
    if config["cetz"]:
        parts.append(CETZ_IMPORT)
    parts.append(SETTINGS_TEMPLATE)
    if config["boxes"]:
        parts.append(BOXES_TEMPLATE)
    if config["theorems"]:
        parts.append(MATH_TEMPLATE)
    if config["mode"] == "paper":
        parts.extend([PAPER_DEFS, PAPER_CONF])
    else:
        parts.extend([SLIDES_DEFS, SLIDES_CONF])
    text = "\n".join(parts)
    text = text.replace("__MARGIN__", f'{config["margin"]:g}')
    text = text.replace("__CENTER_TABLES__", typst_bool(config["tables"]))
    text = text.replace("__CENTER_FIGURES__", typst_bool(config["figures"]))
    text = text.replace("__ACCENT__", config["accent"])
    text = text.replace("__PAPER__", "presentation-" + config["ratio"])
    return text


def box_markup(box):
    kind = box["kind"]
    title = typst_string(box["title"])
    return f'#{kind}(title: "{title}")[{box["text"]}]'


def boxes_demo(boxes, mode):
    if mode == "paper":
        lines = [box_markup(box) for box in boxes]
        return "\n= 提示框\n" + "\n\n".join(lines) + "\n"
    slides = []
    for index in range(0, len(boxes), 3):
        chunk = boxes[index:index + 3]
        title = "提示框" if index == 0 else "提示框（续）"
        slides.append(f'#slide(title: "{title}")[\n' + "\n\n".join(box_markup(box) for box in chunk) + "\n]\n")
    return "".join(slides)


def build_main(config):
    if config["mode"] == "paper":
        parts = [PAPER_HEAD]
        if config["theorems"]:
            parts.append(THEOREM_DEMO)
        if config["boxes"]:
            parts.append(boxes_demo(config["boxes"], "paper"))
        if config["cetz"]:
            parts.append(CETZ_DEMO)
    else:
        parts = [SLIDES_HEAD]
        if config["theorems"]:
            parts.append(THEOREM_SLIDE)
        if config["boxes"]:
            parts.append(boxes_demo(config["boxes"], "slides"))
        if config["cetz"]:
            parts.append(CETZ_SLIDE)
    return "".join(parts)


def normalize_config(raw):
    if not isinstance(raw, dict):
        raw = {}
    try:
        margin = float(raw.get("margin", DEFAULT_MARGIN))
    except (TypeError, ValueError):
        margin = DEFAULT_MARGIN
    margin = round(min(max(margin, 1.0), 6.0), 2)

    mode = "slides" if raw.get("mode") == "slides" else "paper"
    ratio = "4-3" if raw.get("ratio") == "4-3" else "16-9"
    accent = str(raw.get("accent", DEFAULT_CONFIG["accent"]))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = DEFAULT_CONFIG["accent"]

    raw_boxes = raw.get("boxes", DEFAULT_BOXES)
    if not isinstance(raw_boxes, list):
        raw_boxes = DEFAULT_BOXES
    boxes = []
    for item in raw_boxes[:12]:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in BOX_KINDS:
            kind = "note"
        title = str(item.get("title") or "").strip()[:40] or BOX_KIND_TITLE[kind]
        text = str(item.get("text") or "").strip()[:400] or BOX_KIND_TEXT[kind]
        boxes.append({"kind": kind, "title": title, "text": text})

    return {
        "mode": mode,
        "margin": margin,
        "tables": bool(raw.get("tables", True)),
        "figures": bool(raw.get("figures", True)),
        "theorems": bool(raw.get("theorems", True)),
        "cetz": bool(raw.get("cetz", False)),
        "ratio": ratio,
        "accent": accent,
        "boxes": boxes,
    }


def compile_preview(config):
    workdir = tempfile.mkdtemp(prefix=".typstinit-", dir=os.getcwd())
    try:
        with open(os.path.join(workdir, "prem.typ"), "w", encoding="utf-8") as f:
            f.write(build_prem(config))
        with open(os.path.join(workdir, "main.typ"), "w", encoding="utf-8") as f:
            f.write(build_main(config))
        output = os.path.join(workdir, "page-{p}.svg")
        result = subprocess.run(
            [
                "typst",
                "compile",
                "--root",
                workdir,
                "--format",
                "svg",
                os.path.join(workdir, "main.typ"),
                output,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "typst compile 失败"
            return None, message
        pages = []
        for index in range(1, 128):
            path = os.path.join(workdir, f"page-{index}.svg")
            if not os.path.exists(path):
                break
            with open(path, encoding="utf-8") as f:
                pages.append(f.read())
        return pages, None
    except FileNotFoundError:
        return None, "未找到 typst 命令"
    except subprocess.TimeoutExpired:
        return None, "typst compile 超时"
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def generate_project(config, open_editor):
    targets = ["main.typ", "prem.typ"]
    with CREATE_LOCK:
        existing = [name for name in targets if os.path.exists(name)]
        if existing:
            return {"error": "当前目录已存在 " + "、".join(existing) + "，未修改任何文件"}
        with open("prem.typ", "w", encoding="utf-8") as f:
            f.write(build_prem(config))
        with open("main.typ", "w", encoding="utf-8") as f:
            f.write(build_main(config))
    return {"ok": True, "open_editor": bool(open_editor)}


def render_index():
    html = INDEX_HTML
    html = html.replace("__CONFIG__", json.dumps(DEFAULT_CONFIG, ensure_ascii=False))
    return html.replace("__TOKEN__", SERVER_TOKEN)


class Handler(BaseHTTPRequestHandler):
    server_version = "typstinit"

    def log_message(self, fmt, *args):
        return

    def send_body(self, code, content_type, data):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_body(code, "application/json; charset=utf-8", data)

    def do_GET(self):
        if urlparse(self.path).path in ("/", "/index.html"):
            self.send_body(200, "text/html; charset=utf-8", render_index().encode("utf-8"))
            return
        self.send_body(404, "text/plain; charset=utf-8", b"not found")

    def do_POST(self):
        path = urlparse(self.path).path
        if self.headers.get("X-Typstinit-Token", "") != SERVER_TOKEN:
            self.send_json(403, {"error": "无效的配置页会话，请重新运行 typstinit"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = json.loads(self.rfile.read(length) or b"{}")
        except Exception as exc:
            self.send_json(400, {"error": f"请求格式错误：{exc}"})
            return

        if path == "/preview":
            pages, error = compile_preview(normalize_config(raw))
            if error:
                self.send_json(200, {"error": error})
            else:
                self.send_json(200, {"pages": pages})
            return

        if path == "/generate":
            config = normalize_config(raw)
            result = generate_project(config, raw.get("editor", True))
            status = 200 if result.get("ok") else 409
            self.send_json(status, result)
            if result.get("ok"):
                global EDITOR_REQUESTED
                EDITOR_REQUESTED = bool(result.get("open_editor") and not NO_OPEN)
                threading.Timer(0.3, self.server.shutdown).start()
            return

        self.send_body(404, "text/plain; charset=utf-8", b"not found")


INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>typstinit · 模板配置</title>
<style>
  :root {
    --bg: #f3f4f6; --panel: #ffffff; --ink: #1f2937; --muted: #6b7280;
    --line: #e5e7eb; --accent: #2563eb; --accent-ink: #ffffff;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #111827; --panel: #1f2937; --ink: #f3f4f6; --muted: #9ca3af;
            --line: #374151; --accent: #3b82f6; --accent-ink: #ffffff; }
  }
  * { box-sizing: border-box; }
  body { margin: 0; height: 100vh; display: flex; background: var(--bg); color: var(--ink);
         font: 14px/1.55 -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }
  aside { width: 360px; flex: none; background: var(--panel); border-right: 1px solid var(--line);
          padding: 26px 22px; overflow-y: auto; display: flex; flex-direction: column; gap: 18px; }
  aside > * { flex-shrink: 0; }
  h1 { font-size: 19px; margin: 0 0 6px; }
  .lead { margin: 0; color: var(--muted); font-size: 12.5px; }
  fieldset { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 0;
             min-width: 0; width: 100%; }
  legend { padding: 0 6px; color: var(--muted); font-size: 12px; }
  aside > * { max-width: 100%; }
  .field { display: flex; flex-direction: column; gap: 6px; }
  .field > label { font-weight: 600; }
  .range-row { display: flex; align-items: center; gap: 10px; }
  input[type=range] { flex: 1; accent-color: var(--accent); }
  output { min-width: 58px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
  .check { display: flex; align-items: center; gap: 8px; padding: 3px 0; }
  .check input { accent-color: var(--accent); }
  small { color: var(--muted); display: block; }
  .segmented { display: flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .segmented label { flex: 1; text-align: center; padding: 8px 0; cursor: pointer; font-weight: 600; }
  .segmented input { position: absolute; width: 0; height: 0; opacity: 0; pointer-events: none; }
  .segmented label:has(input:checked) { background: var(--accent); color: var(--accent-ink); }
  .segmented label + label { border-left: 1px solid var(--line); }
  .mode-slides .paper-only, .mode-paper .slides-only { display: none; }
  select, input[type=text], input[type=color], textarea {
    font: inherit; color: inherit; background: var(--panel); border: 1px solid var(--line);
    border-radius: 6px; padding: 6px 8px;
  }
  input[type=color] { padding: 2px; width: 44px; height: 30px; }
  textarea { width: 100%; resize: vertical; min-height: 46px; }
  .box-row { border-top: 1px dashed var(--line); padding: 10px 0 8px; display: flex; flex-direction: column;
             gap: 6px; min-width: 0; }
  .box-row:first-child { border-top: 0; padding-top: 2px; }
  .box-line { display: flex; gap: 6px; align-items: center; }
  .box-line select { width: 76px; }
  .box-line input { flex: 1; min-width: 0; }
  .box-remove { border: 0; background: transparent; color: var(--muted); font-size: 18px;
                line-height: 1; cursor: pointer; padding: 2px 6px; }
  .box-remove:hover { color: #b91c1c; }
  button { border: 0; border-radius: 8px; padding: 11px 14px; font: inherit; font-weight: 600;
           background: var(--accent); color: var(--accent-ink); cursor: pointer; }
  button.secondary { background: transparent; color: var(--muted); border: 1px dashed var(--line); padding: 7px 10px; }
  button:disabled { opacity: .55; cursor: default; }
  .hint { min-height: 20px; color: var(--muted); font-size: 12.5px; white-space: pre-wrap; word-break: break-word; }
  .hint.error { color: #b91c1c; }
  .hint.done { color: #15803d; font-weight: 600; }
  main { flex: 1; min-width: 0; overflow-y: auto; padding: 24px; }
  .bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px;
         color: var(--muted); font-size: 12.5px; }
  #pages { display: flex; flex-direction: column; gap: 20px; align-items: center; }
  #pages svg { width: min(100%, 820px); height: auto; background: #fff; box-shadow: 0 1px 4px rgba(0,0,0,.16);
               border-radius: 2px; }
</style>
</head>
<body class="mode-paper">
<aside>
  <div>
    <h1>typstinit</h1>
    <p class="lead">Fandol + Pagella 的中文 Typst 模板。右侧是实际编译结果，配置会写进 prem.typ。</p>
  </div>

  <div class="segmented">
    <label><input type="radio" name="mode" value="paper" id="mode-paper" checked><span>论文</span></label>
    <label><input type="radio" name="mode" value="slides" id="mode-slides"><span>幻灯片</span></label>
  </div>

  <div class="field">
    <label for="margin">页边距</label>
    <div class="range-row">
      <input type="range" id="margin" min="1.5" max="4" step="0.1" value="2.5">
      <output id="margin-out">2.5 cm</output>
    </div>
  </div>

  <fieldset class="paper-only">
    <legend>论文默认行为</legend>
    <label class="check"><input type="checkbox" id="tables"> 表格居中</label>
    <label class="check"><input type="checkbox" id="figures"> 图与图题居中</label>
  </fieldset>

  <fieldset class="slides-only">
    <legend>幻灯片</legend>
    <div class="field">
      <label for="ratio">版式</label>
      <select id="ratio">
        <option value="16-9">16:9</option>
        <option value="4-3">4:3</option>
      </select>
    </div>
    <div class="check">
      <label for="accent">主题色</label>
      <input type="color" id="accent" value="#2f5d8a">
    </div>
  </fieldset>

  <fieldset>
    <legend>数学环境</legend>
    <label class="check"><input type="checkbox" id="theorems"> 定理、引理、定义与证明框</label>
  </fieldset>

  <fieldset>
    <legend>绘图</legend>
    <label class="check"><input type="checkbox" id="cetz"> cetz 坐标与曲线</label>
    <small>首次编译从 packages.typst.org 下载 cetz。</small>
  </fieldset>

  <fieldset>
    <legend>提示框</legend>
    <div id="box-list"></div>
    <button type="button" id="add-box" class="secondary">添加一个</button>
    <small>留空则使用该类型的默认标题与文字。</small>
  </fieldset>

  <label class="check"><input type="checkbox" id="editor" checked> 生成后打开 VS Code</label>

  <button id="create">生成项目</button>
  <div id="status" class="hint"></div>
</aside>

<main>
  <div class="bar"><span>模板预览</span><span id="pages-info"></span></div>
  <div id="pages"></div>
</main>

<script>
  const $ = (id) => document.getElementById(id);
  const DEFAULTS = __CONFIG__;
  const TOKEN = "__TOKEN__";
  let timer = null, seq = 0, generated = false;

  function makeBoxRow(box) {
    const row = document.createElement("div");
    row.className = "box-row";

    const line = document.createElement("div");
    line.className = "box-line";

    const kind = document.createElement("select");
    kind.className = "box-kind";
    [["note", "注"], ["tip", "技巧"], ["warn", "注意"]].forEach(([value, label]) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      kind.append(option);
    });
    kind.value = box.kind;

    const title = document.createElement("input");
    title.type = "text";
    title.className = "box-title";
    title.placeholder = "标题";
    title.value = box.title || "";

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "box-remove";
    remove.textContent = "×";
    remove.setAttribute("aria-label", "删除这个框");

    const text = document.createElement("textarea");
    text.className = "box-text";
    text.placeholder = "框内文字";
    text.rows = 2;
    text.value = box.text || "";

    line.append(kind, title, remove);
    row.append(line, text);
    return row;
  }

  function renderBoxes(boxes) {
    const list = $("box-list");
    list.replaceChildren();
    boxes.forEach((box) => list.append(makeBoxRow(box)));
  }

  function readBoxes() {
    return [...document.querySelectorAll(".box-row")].map((row) => ({
      kind: row.querySelector(".box-kind").value,
      title: row.querySelector(".box-title").value,
      text: row.querySelector(".box-text").value,
    }));
  }

  function mode() {
    return document.querySelector('input[name="mode"]:checked').value;
  }

  function applyMode() {
    document.body.className = "mode-" + mode();
  }

  function config() {
    return {
      mode: mode(),
      margin: Number($("margin").value),
      tables: $("tables").checked,
      figures: $("figures").checked,
      theorems: $("theorems").checked,
      cetz: $("cetz").checked,
      ratio: $("ratio").value,
      accent: $("accent").value,
      boxes: readBoxes(),
      editor: $("editor").checked,
    };
  }

  function schedule() {
    $("margin-out").value = Number($("margin").value).toFixed(1) + " cm";
    clearTimeout(timer);
    timer = setTimeout(refresh, 200);
  }

  async function refresh() {
    if (generated) return;
    const mine = ++seq;
    const payload = config();
    delete payload.editor;
    $("pages-info").textContent = "正在编译…";
    try {
      const response = await fetch("/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Typstinit-Token": TOKEN },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (mine !== seq) return;
      if (data.error) {
        $("pages-info").textContent = "编译失败";
        $("status").className = "hint error";
        $("status").textContent = data.error;
        return;
      }
      $("pages").innerHTML = data.pages.join("");
      $("pages-info").textContent = "共 " + data.pages.length + " 页";
      $("status").className = "hint";
      $("status").textContent = "";
    } catch (err) {
      if (mine !== seq) return;
      $("pages-info").textContent = "预览失败";
      $("status").className = "hint error";
      $("status").textContent = String(err);
    }
  }

  async function createProject() {
    const button = $("create");
    button.disabled = true;
    $("status").className = "hint";
    $("status").textContent = "正在写入 main.typ 与 prem.typ…";
    try {
      const response = await fetch("/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Typstinit-Token": TOKEN },
        body: JSON.stringify(config()),
      });
      const data = await response.json();
      if (!response.ok || data.error) {
        $("status").className = "hint error";
        $("status").textContent = data.error || "生成失败";
        button.disabled = false;
        return;
      }
      generated = true;
      $("status").className = "hint done";
      $("status").textContent = "已生成 main.typ 与 prem.typ，可以关闭本页。";
      $("pages-info").textContent = "已生成";
    } catch (err) {
      $("status").className = "hint error";
      $("status").textContent = "生成失败：" + err;
      button.disabled = false;
    }
  }

  document.querySelectorAll('input[name="mode"]').forEach((input) => {
    input.addEventListener("change", () => { applyMode(); schedule(); });
  });
  $("margin").addEventListener("input", schedule);
  ["tables", "figures", "theorems", "cetz", "ratio", "accent"].forEach((id) => {
    $(id).addEventListener("input", schedule);
    $(id).addEventListener("change", schedule);
  });
  $("box-list").addEventListener("input", schedule);
  $("box-list").addEventListener("change", schedule);
  $("box-list").addEventListener("click", (event) => {
    if (event.target.classList.contains("box-remove")) {
      event.target.closest(".box-row").remove();
      schedule();
    }
  });
  $("add-box").addEventListener("click", () => {
    $("box-list").append(makeBoxRow({ kind: "note", title: "", text: "" }));
    schedule();
  });
  $("create").addEventListener("click", createProject);

  $("margin").value = DEFAULTS.margin;
  $("margin-out").value = Number(DEFAULTS.margin).toFixed(1) + " cm";
  $("tables").checked = DEFAULTS.tables;
  $("figures").checked = DEFAULTS.figures;
  $("theorems").checked = DEFAULTS.theorems;
  $("cetz").checked = DEFAULTS.cetz;
  $("ratio").value = DEFAULTS.ratio;
  $("accent").value = DEFAULTS.accent;
  renderBoxes(DEFAULTS.boxes);
  applyMode();
  refresh();
</script>
</body>
</html>
"""


def main():
    global NO_OPEN, SERVER_TOKEN

    parser = argparse.ArgumentParser(prog="typstinit", description="生成中文 Typst 论文或幻灯片模板")
    parser.add_argument("--no-ui", action="store_true", help="不打开配置页，按默认配置直接生成")
    parser.add_argument("--no-open", action="store_true", help="生成后不打开 VS Code")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器，只打印配置页地址")
    args = parser.parse_args()

    NO_OPEN = args.no_open
    SERVER_TOKEN = secrets.token_urlsafe(16)

    if args.no_ui:
        result = generate_project(normalize_config({}), False)
        if result.get("error"):
            print("typstinit: " + result["error"], file=sys.stderr)
            return 1
        print("typstinit: 已生成 main.typ 与 prem.typ")
        return 0

    existing = [name for name in ("main.typ", "prem.typ") if os.path.exists(name)]
    if existing:
        print("typstinit: " + "、".join(existing) + " 已存在，未修改任何文件", file=sys.stderr)
        return 1

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"typstinit: 配置页 {url}", flush=True)

    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

    config_path = os.path.join(os.getcwd(), "prem.typ")
    created = os.path.exists(config_path)
    if created and EDITOR_REQUESTED:
        try:
            subprocess.run(["code", "."], check=False)
        except FileNotFoundError:
            print("typstinit: 未找到 code 命令，文件已生成", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
