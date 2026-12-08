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
BOX_TAGS = {"note": "提示", "tip": "技巧", "warn": "注意"}
BOX_DEFAULT_LABEL = {"note": "注", "tip": "技巧", "warn": "注意"}
BOX_DEFAULT_COLOR = {"note": "#356a99", "tip": "#3f7a5a", "warn": "#a5662b"}
BOX_DEMO_TEXT = {
    "note": "提示框适合放补充说明、术语解释与延伸阅读。",
    "tip": "技巧框适合放推导捷径、实现建议与经验规则。",
    "warn": "注意框适合放常见错误、前提条件与边界情形。",
}

CJK_FONTS = {
    "song": "FandolSong",
    "hei": "FandolHei",
    "kai": "FandolKai",
    "fang": "FandolFang R",
}
LATIN_FONTS = {
    "pagella": "TeX Gyre Pagella",
    "heros": "TeX Gyre Heros",
    "termes": "TeX Gyre Termes",
}
MATH_FONTS = {
    "pagella": "TeX Gyre Pagella Math",
    "ncm": "New Computer Modern Math",
    "stix": "STIX Two Math",
}
LEADING = {"tight": 0.8, "normal": 1.0, "loose": 1.2}
TABLE_SIZES = {"normal": "none", "10": "10pt", "9": "9pt"}
QED_MARKS = {"stroked": "$square.stroked$", "filled": "$square.filled$", "none": "none"}

DEFAULT_CONFIG = {
    "mode": "paper",
    "ratio": "16-9",
    "accent": "#2f5d8a",
    "margin-x": 2.5,
    "margin-y": 2.5,
    "page-number": "center",
    "cjk-font": "song",
    "latin-font": "pagella",
    "math-font": "pagella",
    "paper-size": 11,
    "slide-size": 18,
    "leading": "normal",
    "indent": True,
    "heading-font": "heiti",
    "heading-color": "#1f2937",
    "heading-numbering": "1.1",
    "tables": True,
    "table-size": "normal",
    "figures": True,
    "callouts": True,
    "callout-items": [
        {"kind": "note", "label": "注", "color": "#356a99"},
        {"kind": "tip", "label": "技巧", "color": "#3f7a5a"},
        {"kind": "warn", "label": "注意", "color": "#a5662b"},
    ],
    "callout-radius": 3,
    "callout-border": "left",
    "callout-fill": "light",
    "theorems": True,
    "theorem-color": "#356a99",
    "theorem-style": "bar",
    "theorem-numbering": "continuous",
    "proof-style": "box",
    "qed": "stroked",
    "cetz": False,
    "slide-title-style": "line",
    "slide-title-align": "left",
    "title-slide-style": "center",
}

COMMON_HELPERS = r"""
#let heiti(body) = text(font: ("TeX Gyre Heros", "FandolHei"), body)
#let kaishu(body) = text(font: (latin, "FandolKai"), body)
#let fangsong(body) = text(font: (latin, "FandolFang R"), body)
#let mono(body) = box(text(font: "Latin Modern Mono", size: 1.088em, body))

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

CALL_OUT_DEFS = r"""
// 提示框：颜色、圆角、边框位置与填充浓度都由 prem.typ 顶部的配置决定
#let callout(accent, title: none, body) = {
  let fill = if callout-fill == "none" {
    none
  } else if callout-fill == "medium" {
    accent.lighten(88%)
  } else {
    accent.lighten(94%)
  }
  let stroke = if callout-border == "left" {
    (left: 2.5pt + accent)
  } else if callout-border == "all" {
    1pt + accent
  } else {
    none
  }
  block(
    width: 100%,
    inset: (x: 1em, y: 0.7em),
    radius: callout-radius,
    fill: fill,
    stroke: stroke,
    breakable: false,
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
}
"""

THEOREM_DEFS = r"""
// 定理类环境共用一个计数器，编号方式与外观由配置决定
#let theorem-number = context {
  let n = theorem-counter.get().first()
  let sec = counter(heading).get()
  if theorem-numbering == "section" and sec.len() > 0 {
    numbering("1.1", sec.first(), n)
  } else {
    numbering("1", n)
  }
}

#let theorem-fill = if theorem-style == "bar" {
  theorem-color.lighten(94%)
} else {
  none
}

#let theorem-stroke = if theorem-style == "bar" {
  (left: 2pt + theorem-color)
} else if theorem-style == "line" {
  (top: 0.8pt + theorem-color, bottom: 0.8pt + theorem-color)
} else {
  none
}

#let theorem-inset = if theorem-style == "plain" {
  (x: 0em, y: 0.4em)
} else {
  (x: 0.9em, y: 0.6em)
}

#let theorem-block(kind, body, title: none) = block(
  width: 100%,
  inset: theorem-inset,
  radius: 3pt,
  fill: theorem-fill,
  stroke: theorem-stroke,
  breakable: false,
  above: 0.9em,
  below: 0.9em,
)[
  #set par(first-line-indent: 0pt, spacing: 0.6em)
  #theorem-counter.step()
  #text(weight: "bold", fill: theorem-color)[#kind #theorem-number#if title != none [（#title）]]
  #parbreak()
  #body
]

#let theorem(body, title: none) = theorem-block("定理", body, title: title)
#let lemma(body, title: none) = theorem-block("引理", body, title: title)
#let corollary(body, title: none) = theorem-block("推论", body, title: title)
#let definition(body, title: none) = theorem-block("定义", body, title: title)

#let proof-fill = if proof-style == "box" { luma(248) } else { none }
#let proof-stroke = if proof-style == "box" { (left: 1.5pt + luma(170)) } else { none }

#let proof(body) = block(
  width: 100%,
  inset: (x: 0.9em, y: 0.6em),
  radius: 3pt,
  fill: proof-fill,
  stroke: proof-stroke,
  breakable: false,
  above: 0.8em,
  below: 1em,
)[
  #set par(first-line-indent: 0pt, spacing: 0.6em)
  #text(weight: "bold")[证明.] #body #if qed != none [#h(1fr) #qed]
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

SLIDES_DEFS = r"""
// 幻灯片：标题页、章节页与内容页；标题栏样式与对齐由配置决定
#let title-slide(title: [], subtitle: none, author: none, date: none) = {
  if title-slide-style == "left" {
    align(left + horizon)[
      #set par(spacing: 0.5em)
      #text(size: 2.2em, weight: "bold", fill: accent)[#title]
      #v(0.3em)
      #line(length: 32%, stroke: 2pt + accent)
      #if subtitle != none [
        #v(0.5em)
        #text(size: 1.2em, fill: luma(100))[#subtitle]
      ]
      #v(1.6em)
      #if author != none [
        #text(size: 0.95em)[#author]
      ]
      #if date != none [
        #v(0.2em)
        #text(size: 0.85em, fill: luma(130))[#date]
      ]
    ]
  } else {
    align(center + horizon)[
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
  }
}

#let slide-head(title) = {
  let label = text(size: 1.5em, weight: "bold", fill: accent)[#title]
  if slide-title-style == "band" {
    block(
      width: 100%,
      below: 1em,
      fill: accent.lighten(90%),
      inset: (x: 0.7em, y: 0.45em),
      radius: 3pt,
    )[#align(slide-title-align, label)]
  } else if slide-title-style == "bar" {
    block(
      width: 100%,
      below: 1em,
      stroke: (left: 4pt + accent),
      inset: (left: 0.7em),
    )[#align(slide-title-align, label)]
  } else if slide-title-style == "plain" {
    block(width: 100%, below: 1em)[#align(slide-title-align, label)]
  } else {
    block(width: 100%, below: 1em)[
      #align(slide-title-align, label)
      #v(0.15em)
      #line(length: 100%, stroke: 0.8pt + accent)
    ]
  }
}

#let slide(title: none, body) = {
  pagebreak(weak: true)
  slide-head(title)
  body
}

#let section-slide(title) = {
  pagebreak(weak: true)
  align(center + horizon)[
    #text(size: 1.9em, weight: "bold", fill: accent)[#title]
  ]
}
"""

PAPER_CONF = r"""
#let conf(body) = {
  set page(paper: "a4", margin: page-margin, numbering: page-numbering, number-align: page-number-align)
  set text(font: (latin, cjk), size: body-size, lang: "zh", region: "cn")
  set par(
    justify: true,
    leading: line-leading,
    spacing: line-leading,
    first-line-indent: (amount: first-indent, all: true),
  )
  set list(indent: 2em, spacing: 0.55em)
  set enum(indent: 2em, spacing: 0.55em)

  set heading(numbering: heading-numbering)
  show heading: it => {
    if it.level == 1 { theorem-counter.update(0) }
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
      #text(font: heading-font, size: size, weight: "bold", fill: heading-color)[#num#it.body]
    ]
  }

  show math.equation: set text(font: math-font)
  show math.equation.where(block: true): set block(above: 10pt, below: 10pt)

  show table: it => {
    let body = if table-size != none { text(size: table-size, it) } else { it }
    if table-center { align(center, body) } else { body }
  }
  if figure-center {
    show figure: set align(center)
    show figure.caption: it => align(center, it)
    show image: it => align(center, it)
  }

  show emph: it => text(font: (latin, "FandolKai"), style: "italic", it.body)

  body
}
"""

SLIDES_CONF = r"""
#let conf(body) = {
  set page(
    paper: "__PAPER__",
    margin: page-margin,
    numbering: page-numbering,
    number-align: page-number-align,
  )
  set text(font: (latin, cjk), size: body-size, lang: "zh", region: "cn")
  set par(
    justify: false,
    leading: line-leading,
    spacing: line-leading,
    first-line-indent: 0pt,
  )
  set list(indent: 1.2em, spacing: 0.55em)
  set enum(indent: 1.2em, spacing: 0.55em)

  show math.equation: set text(font: math-font)
  show math.equation.where(block: true): set block(above: 10pt, below: 10pt)

  show table: it => {
    let body = if table-size != none { text(size: table-size, it) } else { it }
    if table-center { align(center, body) } else { body }
  }
  if figure-center {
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
  摘要示例：中文正文使用所选的中文与西文字体，数学使用所选数学字体；页边距、行距与首行缩进都由 prem.typ 顶部的配置决定。
]

= 引言
这是中文正文示例，_楷体用于强调_，*正文加粗用于强调*，#heiti[黑体用于无衬线文字]，#mono[code/path.sh] 使用等宽字体。

行内公式 $x_i in bb(R)^d$，行间公式：
$ cal(L)(theta) = sum_(i=1)^n norm(f_theta (x_i) - y_i)_2^2 + lambda norm(theta)_1 . $

== 字体对照
中文正文、标题、强调分别使用配置中选定的字体；西文与等宽字体同样来自配置。

== 表格与图
表格与图的居中和表格字号由配置决定，正文中的设置只是默认值。

#table(
  columns: (auto, auto, 1fr),
  stroke: none,
  align: (left, center, left),
  table.hline(stroke: 0.5pt),
  [项目], [字体], [用途],
  table.hline(stroke: 0.5pt),
  [正文], [中文字体], [中文段落与标题],
  [西文], [西文字体], [拉丁字母与数字],
  [数学], [数学字体], [行内与行间公式],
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
  caption: [示例图：居中与题注位置由配置控制],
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
  - 一页只讲一件事
  - 字号、行距与页边距由配置决定
  - #mono[slide] 组件自动分页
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
    [正文], [中文字体], [中文段落与标题],
    [西文], [西文字体], [拉丁字母与数字],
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
    caption: [示例图：居中与题注位置由配置控制],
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

  #definition(title: [二次型])[形如 $sum_(i,j) a_(i j) x_i x_j$ 的齐次多项式称为二次型。]
]
"""

CETZ_BODY = r"""canvas({
    import draw: *
    line((0, 0), (6.4, 0))
    line((0, -1.2), (0, 1.2))
    let pts = range(0, 65).map(i => (i * 0.1, calc.sin(i * 0.1)))
    line(..pts, stroke: accent)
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


def hex_color(value, fallback):
    text = str(value)
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.lower()
    return fallback


def settings_block(config):
    cjk = CJK_FONTS[config["cjk-font"]]
    latin = LATIN_FONTS[config["latin-font"]]
    math_font = MATH_FONTS[config["math-font"]]
    heading_font = {
        "heiti": '(latin, "FandolHei")',
        "song": "(latin, cjk)",
        "kai": '(latin, "FandolKai")',
    }[config["heading-font"]]
    page_numbering = '"1"' if config["page-number"] != "none" else "none"
    page_align = config["page-number"] if config["page-number"] != "none" else "center"
    heading_numbering = "none" if config["heading-numbering"] == "none" else f'"{config["heading-numbering"]}"'
    first_indent = "2em" if config["indent"] else "0pt"
    body_size = config["paper-size"] if config["mode"] == "paper" else config["slide-size"]
    table_size = TABLE_SIZES[config["table-size"]]
    qed = QED_MARKS[config["qed"]]

    lines = [
        "// 本模板的配置；改这里即可调整版式",
        f'#let latin = "{latin}"',
        f'#let cjk = "{cjk}"',
        f'#let accent = rgb("{config["accent"]}")',
        f'#let math-font = "{math_font}"',
        f'#let body-size = {body_size:g}pt',
        f'#let line-leading = {LEADING[config["leading"]]:g}em',
        f'#let first-indent = {first_indent}',
        f'#let page-margin = (x: {config["margin-x"]:g}cm, y: {config["margin-y"]:g}cm)',
        f'#let page-numbering = {page_numbering}',
        f'#let page-number-align = {page_align}',
        f'#let heading-numbering = {heading_numbering}',
        f'#let heading-font = {heading_font}',
        f'#let heading-color = rgb("{config["heading-color"]}")',
        f'#let table-center = {typst_bool(config["tables"])}',
        f'#let table-size = {table_size}',
        f'#let figure-center = {typst_bool(config["figures"])}',
        f'#let callout-radius = {config["callout-radius"]:g}pt',
        f'#let callout-border = "{config["callout-border"]}"',
        f'#let callout-fill = "{config["callout-fill"]}"',
        f'#let theorem-color = rgb("{config["theorem-color"]}")',
        f'#let theorem-style = "{config["theorem-style"]}"',
        f'#let theorem-numbering = "{config["theorem-numbering"]}"',
        f'#let proof-style = "{config["proof-style"]}"',
        f'#let qed = {qed}',
        '#let theorem-counter = counter("theorem")',
        f'#let slide-title-style = "{config["slide-title-style"]}"',
        f'#let slide-title-align = {config["slide-title-align"]}',
        f'#let title-slide-style = "{config["title-slide-style"]}"',
    ]
    return "\n".join(lines)


def callout_defs(config):
    lines = [CALL_OUT_DEFS.strip()]
    for item in config["callout-items"]:
        kind = item["kind"]
        label = item["label"]
        color = item["color"]
        lines.append(f'#let {kind}(body, title: [{label}]) = callout(rgb("{color}"), title: title, body)')
    return "\n".join(lines)


def build_prem(config):
    parts = [COMMON_HELPERS, settings_block(config)]
    if config["cetz"]:
        parts.append(CETZ_IMPORT)
    if config["callouts"]:
        parts.append(callout_defs(config))
    if config["theorems"]:
        parts.append(THEOREM_DEFS)
    if config["mode"] == "paper":
        parts.extend([PAPER_DEFS, PAPER_CONF])
    else:
        parts.extend([SLIDES_DEFS, SLIDES_CONF.replace("__PAPER__", "presentation-" + config["ratio"])])
    return "\n".join(parts)


def callouts_demo(config):
    if not config["callouts"]:
        return ""
    labels = {item["kind"]: item["label"] for item in config["callout-items"]}
    lines = [f"#note[{BOX_DEMO_TEXT['note']}]", f"#tip[{BOX_DEMO_TEXT['tip']}]", f"#warn[{BOX_DEMO_TEXT['warn']}]"]
    return "\n= 提示框\n" + "\n\n".join(lines) + "\n"


def callouts_slide(config):
    if not config["callouts"]:
        return ""
    lines = [f"#note[{BOX_DEMO_TEXT['note']}]", f"#tip[{BOX_DEMO_TEXT['tip']}]", f"#warn[{BOX_DEMO_TEXT['warn']}]"]
    return '\n#slide(title: "提示框")[\n' + "\n\n".join(lines) + "\n]\n"


def build_main(config):
    if config["mode"] == "paper":
        parts = [PAPER_HEAD]
        if config["theorems"]:
            parts.append(THEOREM_DEMO)
        parts.append(callouts_demo(config))
        if config["cetz"]:
            parts.append(CETZ_DEMO)
    else:
        parts = [SLIDES_HEAD]
        if config["theorems"]:
            parts.append(THEOREM_SLIDE)
        parts.append(callouts_slide(config))
        if config["cetz"]:
            parts.append(CETZ_SLIDE)
    return "".join(parts)


def normalize_config(raw):
    if not isinstance(raw, dict):
        raw = {}

    def number(key, fallback, low, high):
        try:
            value = float(raw.get(key, fallback))
        except (TypeError, ValueError):
            value = fallback
        return round(min(max(value, low), high), 2)

    raw_items = raw.get("callout-items", DEFAULT_CONFIG["callout-items"])
    if not isinstance(raw_items, list):
        raw_items = DEFAULT_CONFIG["callout-items"]
    items_by_kind = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in BOX_KINDS:
            continue
        label = str(item.get("label") or "").strip()[:20] or BOX_DEFAULT_LABEL[kind]
        label = label.replace("[", "(").replace("]", ")")
        items_by_kind[kind] = {
            "kind": kind,
            "label": label,
            "color": hex_color(item.get("color"), BOX_DEFAULT_COLOR[kind]),
        }
    callout_items = []
    for kind in BOX_KINDS:
        callout_items.append(items_by_kind.get(kind, {
            "kind": kind,
            "label": BOX_DEFAULT_LABEL[kind],
            "color": BOX_DEFAULT_COLOR[kind],
        }))

    def choice(key, allowed, fallback):
        value = raw.get(key, fallback)
        return value if value in allowed else fallback

    mode = "slides" if raw.get("mode") == "slides" else "paper"
    return {
        "mode": mode,
        "ratio": choice("ratio", ("16-9", "4-3"), "16-9"),
        "accent": hex_color(raw.get("accent"), DEFAULT_CONFIG["accent"]),
        "margin-x": number("margin-x", 2.5, 1.0, 5.0),
        "margin-y": number("margin-y", 2.5, 1.0, 5.0),
        "page-number": choice("page-number", ("center", "right", "none"), "center"),
        "cjk-font": choice("cjk-font", CJK_FONTS, "song"),
        "latin-font": choice("latin-font", LATIN_FONTS, "pagella"),
        "math-font": choice("math-font", MATH_FONTS, "pagella"),
        "paper-size": number("paper-size", 11, 9, 14),
        "slide-size": number("slide-size", 18, 14, 30),
        "leading": choice("leading", LEADING, "normal"),
        "indent": bool(raw.get("indent", True)),
        "heading-font": choice("heading-font", ("heiti", "song", "kai"), "heiti"),
        "heading-color": hex_color(raw.get("heading-color"), DEFAULT_CONFIG["heading-color"]),
        "heading-numbering": choice("heading-numbering", ("1.1", "1.1.1", "none"), "1.1"),
        "tables": bool(raw.get("tables", True)),
        "table-size": choice("table-size", TABLE_SIZES, "normal"),
        "figures": bool(raw.get("figures", True)),
        "callouts": bool(raw.get("callouts", True)),
        "callout-items": callout_items,
        "callout-radius": choice("callout-radius", (0, 3, 8), 3),
        "callout-border": choice("callout-border", ("left", "all", "none"), "left"),
        "callout-fill": choice("callout-fill", ("none", "light", "medium"), "light"),
        "theorems": bool(raw.get("theorems", True)),
        "theorem-color": hex_color(raw.get("theorem-color"), DEFAULT_CONFIG["theorem-color"]),
        "theorem-style": choice("theorem-style", ("bar", "line", "plain"), "bar"),
        "theorem-numbering": choice("theorem-numbering", ("continuous", "section"), "continuous"),
        "proof-style": choice("proof-style", ("box", "plain"), "box"),
        "qed": choice("qed", QED_MARKS, "stroked"),
        "cetz": bool(raw.get("cetz", False)),
        "slide-title-style": choice("slide-title-style", ("line", "band", "bar", "plain"), "line"),
        "slide-title-align": choice("slide-title-align", ("left", "center"), "left"),
        "title-slide-style": choice("title-slide-style", ("center", "left"), "center"),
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
  aside { width: 370px; flex: none; background: var(--panel); border-right: 1px solid var(--line);
          padding: 24px 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
  aside > * { flex-shrink: 0; max-width: 100%; }
  h1 { font-size: 19px; margin: 0 0 4px; }
  .lead { margin: 0; color: var(--muted); font-size: 12.5px; }
  details { border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }
  summary { cursor: pointer; font-weight: 600; list-style: none; }
  summary::-webkit-details-marker { display: none; }
  summary::after { content: "+"; float: right; color: var(--muted); font-weight: 400; }
  details[open] summary::after { content: "−"; }
  details[open] summary { margin-bottom: 10px; }
  fieldset { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 0;
             min-width: 0; width: 100%; }
  legend { padding: 0 6px; color: var(--muted); font-size: 12px; }
  .field { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .field > label { font-weight: 500; font-size: 12.5px; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 9px 10px; }
  .grid2 .full { grid-column: 1 / -1; }
  input[type=range] { flex: 1; accent-color: var(--accent); }
  output { min-width: 58px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
  .check { display: flex; align-items: center; gap: 8px; padding: 3px 0; }
  .check input { accent-color: var(--accent); }
  small { color: var(--muted); display: block; font-size: 12px; }
  .segmented { display: flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .segmented label { flex: 1; text-align: center; padding: 8px 0; cursor: pointer; font-weight: 600; }
  .segmented input { position: absolute; width: 0; height: 0; opacity: 0; pointer-events: none; }
  .segmented label:has(input:checked) { background: var(--accent); color: var(--accent-ink); }
  .segmented label + label { border-left: 1px solid var(--line); }
  .mode-slides .paper-only, .mode-paper .slides-only { display: none; }
  select, input[type=text], input[type=number], input[type=color] {
    font: inherit; color: inherit; background: var(--panel); border: 1px solid var(--line);
    border-radius: 6px; padding: 6px 8px; width: 100%;
  }
  input[type=color] { padding: 2px; height: 32px; }
  .callout-row { display: grid; grid-template-columns: 46px 1fr 42px; gap: 8px; align-items: center;
                 margin-bottom: 8px; }
  .callout-row .tag { color: var(--muted); font-size: 12px; }
  button { border: 0; border-radius: 8px; padding: 11px 14px; font: inherit; font-weight: 600;
           background: var(--accent); color: var(--accent-ink); cursor: pointer; }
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
    <p class="lead">字体、页边距、框的样式与幻灯片版式都写进 prem.typ，右侧是实际编译结果。</p>
  </div>

  <div class="segmented">
    <label><input type="radio" name="mode" value="paper" id="mode-paper" checked><span>论文</span></label>
    <label><input type="radio" name="mode" value="slides" id="mode-slides"><span>幻灯片</span></label>
  </div>

  <details open>
    <summary>页面</summary>
    <div class="grid2">
      <div class="field"><label for="margin-x">左右边距 (cm)</label><input type="number" id="margin-x" min="1" max="5" step="0.1"></div>
      <div class="field"><label for="margin-y">上下边距 (cm)</label><input type="number" id="margin-y" min="1" max="5" step="0.1"></div>
      <div class="field full"><label for="page-number">页码</label>
        <select id="page-number">
          <option value="center">底部居中</option>
          <option value="right">底部靠右</option>
          <option value="none">不显示</option>
        </select>
      </div>
    </div>
  </details>

  <details open>
    <summary>字体与正文</summary>
    <div class="grid2">
      <div class="field"><label for="cjk-font">中文字体</label>
        <select id="cjk-font">
          <option value="song">宋体 FandolSong</option>
          <option value="hei">黑体 FandolHei</option>
          <option value="kai">楷体 FandolKai</option>
          <option value="fang">仿宋 FandolFang</option>
        </select>
      </div>
      <div class="field"><label for="latin-font">西文字体</label>
        <select id="latin-font">
          <option value="pagella">Pagella</option>
          <option value="heros">Heros</option>
          <option value="termes">Termes</option>
        </select>
      </div>
      <div class="field full"><label for="math-font">数学字体</label>
        <select id="math-font">
          <option value="pagella">TeX Gyre Pagella Math</option>
          <option value="ncm">New Computer Modern Math</option>
          <option value="stix">STIX Two Math</option>
        </select>
      </div>
      <div class="field paper-only"><label for="paper-size">论文字号 (pt)</label><input type="number" id="paper-size" min="9" max="14" step="0.5"></div>
      <div class="field slides-only"><label for="slide-size">幻灯片字号 (pt)</label><input type="number" id="slide-size" min="14" max="30" step="1"></div>
      <div class="field"><label for="leading">行距</label>
        <select id="leading">
          <option value="tight">紧凑</option>
          <option value="normal">标准</option>
          <option value="loose">宽松</option>
        </select>
      </div>
      <label class="check paper-only full"><input type="checkbox" id="indent"> 首行缩进 2em</label>
    </div>
  </details>

  <details class="paper-only">
    <summary>标题与编号</summary>
    <div class="grid2">
      <div class="field"><label for="heading-font">标题字体</label>
        <select id="heading-font">
          <option value="heiti">黑体</option>
          <option value="song">宋体</option>
          <option value="kai">楷体</option>
        </select>
      </div>
      <div class="field"><label for="heading-color">标题颜色</label><input type="color" id="heading-color"></div>
      <div class="field full"><label for="heading-numbering">编号</label>
        <select id="heading-numbering">
          <option value="1.1">1.1</option>
          <option value="1.1.1">1.1.1</option>
          <option value="none">不编号</option>
        </select>
      </div>
    </div>
  </details>

  <details>
    <summary>表格与图</summary>
    <div class="grid2">
      <label class="check full"><input type="checkbox" id="tables"> 表格居中</label>
      <div class="field full"><label for="table-size">表格字号</label>
        <select id="table-size">
          <option value="normal">跟随正文</option>
          <option value="10">10pt</option>
          <option value="9">9pt</option>
        </select>
      </div>
      <label class="check full"><input type="checkbox" id="figures"> 图与题注居中</label>
    </div>
  </details>

  <details>
    <summary>提示框</summary>
    <label class="check"><input type="checkbox" id="callouts"> 启用提示框</label>
    <div id="callout-list"></div>
    <div class="grid2">
      <div class="field"><label for="callout-radius">圆角</label>
        <select id="callout-radius">
          <option value="0">直角</option>
          <option value="3">小圆角</option>
          <option value="8">大圆角</option>
        </select>
      </div>
      <div class="field"><label for="callout-border">边框</label>
        <select id="callout-border">
          <option value="left">左侧色条</option>
          <option value="all">全边框</option>
          <option value="none">无边框</option>
        </select>
      </div>
      <div class="field full"><label for="callout-fill">填充</label>
        <select id="callout-fill">
          <option value="none">无</option>
          <option value="light">浅色</option>
          <option value="medium">中浅色</option>
        </select>
      </div>
    </div>
  </details>

  <details>
    <summary>定理与证明</summary>
    <label class="check"><input type="checkbox" id="theorems"> 启用定理、引理、定义与证明</label>
    <div class="grid2">
      <div class="field"><label for="theorem-color">定理颜色</label><input type="color" id="theorem-color"></div>
      <div class="field"><label for="theorem-style">定理形状</label>
        <select id="theorem-style">
          <option value="bar">色条 + 浅底</option>
          <option value="line">上下线</option>
          <option value="plain">纯文字</option>
        </select>
      </div>
      <div class="field"><label for="theorem-numbering">定理编号</label>
        <select id="theorem-numbering">
          <option value="continuous">全文连续</option>
          <option value="section">按节重新编号</option>
        </select>
      </div>
      <div class="field"><label for="proof-style">证明框</label>
        <select id="proof-style">
          <option value="box">灰底框</option>
          <option value="plain">无框</option>
        </select>
      </div>
      <div class="field"><label for="qed">证毕符号</label>
        <select id="qed">
          <option value="stroked">空心方块</option>
          <option value="filled">实心方块</option>
          <option value="none">无</option>
        </select>
      </div>
    </div>
  </details>

  <details class="slides-only">
    <summary>幻灯片版式</summary>
    <div class="grid2">
      <div class="field"><label for="ratio">比例</label>
        <select id="ratio">
          <option value="16-9">16:9</option>
          <option value="4-3">4:3</option>
        </select>
      </div>
      <div class="field"><label for="accent">主题色</label><input type="color" id="accent"></div>
      <div class="field"><label for="slide-title-style">标题栏</label>
        <select id="slide-title-style">
          <option value="line">下划线</option>
          <option value="band">色块</option>
          <option value="bar">左侧竖条</option>
          <option value="plain">纯文字</option>
        </select>
      </div>
      <div class="field"><label for="slide-title-align">标题对齐</label>
        <select id="slide-title-align">
          <option value="left">左对齐</option>
          <option value="center">居中</option>
        </select>
      </div>
      <div class="field full"><label for="title-slide-style">标题页</label>
        <select id="title-slide-style">
          <option value="center">居中</option>
          <option value="left">左对齐</option>
        </select>
      </div>
    </div>
  </details>

  <details>
    <summary>绘图</summary>
    <label class="check"><input type="checkbox" id="cetz"> cetz 坐标与曲线</label>
    <small>首次编译从 packages.typst.org 下载 cetz。</small>
  </details>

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
  const KINDS = [["note", "提示"], ["tip", "技巧"], ["warn", "注意"]];

  function renderCallouts(items) {
    const list = $("callout-list");
    list.replaceChildren();
    KINDS.forEach(([kind, tag]) => {
      const item = items.find((entry) => entry.kind === kind) || { label: "", color: "#356a99" };
      const row = document.createElement("div");
      row.className = "callout-row";

      const mark = document.createElement("span");
      mark.className = "tag";
      mark.textContent = tag;

      const label = document.createElement("input");
      label.type = "text";
      label.id = "label-" + kind;
      label.value = item.label || "";
      label.placeholder = "默认标题";

      const color = document.createElement("input");
      color.type = "color";
      color.id = "color-" + kind;
      color.value = item.color || "#356a99";

      row.append(mark, label, color);
      list.append(row);
    });
  }

  function readCallouts() {
    return KINDS.map(([kind]) => ({
      kind,
      label: $("label-" + kind).value,
      color: $("color-" + kind).value,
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
      ratio: $("ratio").value,
      accent: $("accent").value,
      "margin-x": Number($("margin-x").value),
      "margin-y": Number($("margin-y").value),
      "page-number": $("page-number").value,
      "cjk-font": $("cjk-font").value,
      "latin-font": $("latin-font").value,
      "math-font": $("math-font").value,
      "paper-size": Number($("paper-size").value),
      "slide-size": Number($("slide-size").value),
      leading: $("leading").value,
      indent: $("indent").checked,
      "heading-font": $("heading-font").value,
      "heading-color": $("heading-color").value,
      "heading-numbering": $("heading-numbering").value,
      tables: $("tables").checked,
      "table-size": $("table-size").value,
      figures: $("figures").checked,
      callouts: $("callouts").checked,
      "callout-items": readCallouts(),
      "callout-radius": Number($("callout-radius").value),
      "callout-border": $("callout-border").value,
      "callout-fill": $("callout-fill").value,
      theorems: $("theorems").checked,
      "theorem-color": $("theorem-color").value,
      "theorem-style": $("theorem-style").value,
      "theorem-numbering": $("theorem-numbering").value,
      "proof-style": $("proof-style").value,
      qed: $("qed").value,
      cetz: $("cetz").checked,
      "slide-title-style": $("slide-title-style").value,
      "slide-title-align": $("slide-title-align").value,
      "title-slide-style": $("title-slide-style").value,
      editor: $("editor").checked,
    };
  }

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 250);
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
  document.querySelectorAll("aside input, aside select").forEach((input) => {
    input.addEventListener("input", schedule);
    input.addEventListener("change", schedule);
  });
  $("create").addEventListener("click", createProject);

  $("margin-x").value = DEFAULTS["margin-x"];
  $("margin-y").value = DEFAULTS["margin-y"];
  $("page-number").value = DEFAULTS["page-number"];
  $("cjk-font").value = DEFAULTS["cjk-font"];
  $("latin-font").value = DEFAULTS["latin-font"];
  $("math-font").value = DEFAULTS["math-font"];
  $("paper-size").value = DEFAULTS["paper-size"];
  $("slide-size").value = DEFAULTS["slide-size"];
  $("leading").value = DEFAULTS["leading"];
  $("indent").checked = DEFAULTS["indent"];
  $("heading-font").value = DEFAULTS["heading-font"];
  $("heading-color").value = DEFAULTS["heading-color"];
  $("heading-numbering").value = DEFAULTS["heading-numbering"];
  $("tables").checked = DEFAULTS["tables"];
  $("table-size").value = DEFAULTS["table-size"];
  $("figures").checked = DEFAULTS["figures"];
  $("callouts").checked = DEFAULTS["callouts"];
  $("callout-radius").value = DEFAULTS["callout-radius"];
  $("callout-border").value = DEFAULTS["callout-border"];
  $("callout-fill").value = DEFAULTS["callout-fill"];
  $("theorems").checked = DEFAULTS["theorems"];
  $("theorem-color").value = DEFAULTS["theorem-color"];
  $("theorem-style").value = DEFAULTS["theorem-style"];
  $("theorem-numbering").value = DEFAULTS["theorem-numbering"];
  $("proof-style").value = DEFAULTS["proof-style"];
  $("qed").value = DEFAULTS["qed"];
  $("cetz").checked = DEFAULTS["cetz"];
  $("ratio").value = DEFAULTS["ratio"];
  $("accent").value = DEFAULTS["accent"];
  $("slide-title-style").value = DEFAULTS["slide-title-style"];
  $("slide-title-align").value = DEFAULTS["slide-title-align"];
  $("title-slide-style").value = DEFAULTS["title-slide-style"];
  renderCallouts(DEFAULTS["callout-items"]);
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
