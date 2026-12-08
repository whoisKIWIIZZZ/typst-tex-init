import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_MARGIN = 2.5
CREATE_LOCK = threading.Lock()
EDITOR_REQUESTED = False
NO_OPEN = False
SERVER_TOKEN = ""

PREM_TEMPLATE = """// 字体设置：Fandol（中文）+ TeX Gyre Pagella / Heros（西文）+ TeX Gyre Pagella Math（数学）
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

// 左图右文：图占 width 指定的栏宽，正文在右栏顶部对齐
#let image-text(img, body, width: 46%, gutter: 1.4em) = grid(
  columns: (width, 1fr),
  gutter: gutter,
  align: (center, left),
  img,
  body,
)

// 标题页：对应 \\maketitle，标题 \\LARGE 加粗，作者与日期 \\normalsize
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

// 本模板的默认配置，可直接修改
#let page-margin = __MARGIN__cm
#let center-tables = __CENTER_TABLES__
#let center-figures = __CENTER_FIGURES__
__BOXES__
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

  // 节标题：\\Large / \\large / \\normalsize 加粗，编号与标题间空 1em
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

BOXES_TEMPLATE = """// 提示框：左侧色条 + 浅色底，换颜色只需改 boxed 的第一个参数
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

MAIN_TEMPLATE = """// 编译：typst compile main.typ
#import "prem.typ": *

#show: conf
#set document(title: "论文中文标题")

#cover(
  title: "论文中文标题",
  subtitle: "English Subtitle",
  author: [作者姓名 #h(1em) 合作者姓名 \\ 单位名称],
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

左图右文可以用 #mono[image-text(image("figure.png", width: 100%), [说明文字])] 排版。
__BOXES_DEMO__"""

BOXES_DEMO = """
== 提示框
#note[提示框适合放补充说明、术语解释与延伸阅读。]

#tip[技巧框适合放推导捷径、实现建议与经验规则。]

#warn[注意框适合放常见错误、前提条件与边界情形。]
"""


def typst_bool(value):
    return "true" if value else "false"


def build_prem(config):
    boxes = BOXES_TEMPLATE if config["boxes"] else ""
    text = PREM_TEMPLATE
    text = text.replace("__MARGIN__", f'{config["margin"]:g}')
    text = text.replace("__CENTER_TABLES__", typst_bool(config["tables"]))
    text = text.replace("__CENTER_FIGURES__", typst_bool(config["figures"]))
    text = text.replace("__BOXES__\n", boxes)
    return text


def build_main(config):
    text = MAIN_TEMPLATE
    demo = BOXES_DEMO if config["boxes"] else ""
    text = text.replace("__BOXES_DEMO__", demo)
    return text


def normalize_config(raw):
    try:
        margin = float(raw.get("margin", DEFAULT_MARGIN))
    except (TypeError, ValueError):
        margin = DEFAULT_MARGIN
    margin = round(min(max(margin, 1.0), 6.0), 2)
    return {
        "margin": margin,
        "tables": bool(raw.get("tables", True)),
        "figures": bool(raw.get("figures", True)),
        "boxes": bool(raw.get("boxes", True)),
    }


def config_from_query(query):
    raw = {
        "margin": query.get("margin", [str(DEFAULT_MARGIN)])[0],
        "tables": query.get("tables", ["1"])[0] == "1",
        "figures": query.get("figures", ["1"])[0] == "1",
        "boxes": query.get("boxes", ["1"])[0] == "1",
    }
    return normalize_config(raw)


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
    html = html.replace("__MARGIN__", f"{DEFAULT_MARGIN:g}")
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
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self.send_body(200, "text/html; charset=utf-8", render_index().encode("utf-8"))
            return
        if parsed.path == "/preview":
            config = config_from_query(parse_qs(parsed.query))
            pages, error = compile_preview(config)
            if error:
                self.send_json(200, {"error": error})
            else:
                self.send_json(200, {"pages": pages})
            return
        self.send_body(404, "text/plain; charset=utf-8", b"not found")

    def do_POST(self):
        if urlparse(self.path).path != "/generate":
            self.send_body(404, "text/plain; charset=utf-8", b"not found")
            return
        if self.headers.get("X-Typstinit-Token", "") != SERVER_TOKEN:
            self.send_json(403, {"error": "无效的配置页会话，请重新运行 typstinit"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = json.loads(self.rfile.read(length) or b"{}")
            config = normalize_config(raw)
            result = generate_project(config, raw.get("editor", True))
        except Exception as exc:
            self.send_json(500, {"error": f"生成失败：{exc}"})
            return
        status = 200 if result.get("ok") else 409
        self.send_json(status, result)
        if result.get("ok"):
            global EDITOR_REQUESTED
            EDITOR_REQUESTED = bool(result.get("open_editor") and not NO_OPEN)
            threading.Timer(0.3, self.server.shutdown).start()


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
  aside { width: 330px; flex: none; background: var(--panel); border-right: 1px solid var(--line);
          padding: 28px 24px; overflow-y: auto; display: flex; flex-direction: column; gap: 22px; }
  h1 { font-size: 19px; margin: 0 0 6px; letter-spacing: .01em; }
  .lead { margin: 0; color: var(--muted); font-size: 12.5px; }
  fieldset { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 0; }
  legend { padding: 0 6px; color: var(--muted); font-size: 12px; }
  .field { display: flex; flex-direction: column; gap: 6px; }
  .field label { font-weight: 600; }
  .range-row { display: flex; align-items: center; gap: 10px; }
  input[type=range] { flex: 1; accent-color: var(--accent); }
  output { min-width: 58px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
  .check { display: flex; align-items: center; gap: 8px; padding: 3px 0; }
  .check input { accent-color: var(--accent); }
  .check small { color: var(--muted); }
  button { border: 0; border-radius: 8px; padding: 11px 14px; font-size: 14px; font-weight: 600;
           background: var(--accent); color: var(--accent-ink); cursor: pointer; }
  button:disabled { opacity: .55; cursor: default; }
  .hint { min-height: 20px; color: var(--muted); font-size: 12.5px; white-space: pre-wrap; word-break: break-word; }
  .hint.error { color: #b91c1c; }
  main { flex: 1; min-width: 0; overflow-y: auto; padding: 24px; }
  .bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px;
         color: var(--muted); font-size: 12.5px; }
  #pages { display: flex; flex-direction: column; gap: 20px; align-items: center; }
  #pages svg { width: min(100%, 820px); height: auto; background: #fff; box-shadow: 0 1px 4px rgba(0,0,0,.16);
               border-radius: 2px; }
  .done { color: #15803d; font-weight: 600; }
</style>
</head>
<body>
<aside>
  <div>
    <h1>typstinit</h1>
    <p class="lead">生成 Fandol + Pagella 的中文 Typst 模板。右侧是实际编译出的页面，配置会写进 prem.typ。</p>
  </div>

  <div class="field">
    <label for="margin">页边距</label>
    <div class="range-row">
      <input type="range" id="margin" min="1.5" max="4" step="0.1" value="__MARGIN__">
      <output id="margin-out">__MARGIN__ cm</output>
    </div>
  </div>

  <fieldset>
    <legend>默认行为</legend>
    <label class="check"><input type="checkbox" id="tables" checked> 表格居中</label>
    <label class="check"><input type="checkbox" id="figures" checked> 图与图题居中</label>
  </fieldset>

  <fieldset>
    <legend>组件</legend>
    <label class="check"><input type="checkbox" id="boxes" checked> 提示框、技巧框、注意框</label>
    <label class="check"><input type="checkbox" id="editor" checked> 生成后打开 VS Code</label>
  </fieldset>

  <button id="create">生成项目</button>
  <div id="status" class="hint"></div>
</aside>

<main>
  <div class="bar"><span>模板预览</span><span id="pages-info"></span></div>
  <div id="pages"></div>
</main>

<script>
  const $ = (id) => document.getElementById(id);
  let timer = null, seq = 0, generated = false;

  function config() {
    return {
      margin: Number($("margin").value),
      tables: $("tables").checked,
      figures: $("figures").checked,
      boxes: $("boxes").checked,
      editor: $("editor").checked,
    };
  }

  function schedule() {
    $("margin-out").value = Number($("margin").value).toFixed(1) + " cm";
    clearTimeout(timer);
    timer = setTimeout(refresh, 180);
  }

  async function refresh() {
    if (generated) return;
    const mine = ++seq;
    const c = config();
    const query = new URLSearchParams({
      margin: String(c.margin),
      tables: c.tables ? "1" : "0",
      figures: c.figures ? "1" : "0",
      boxes: c.boxes ? "1" : "0",
    });
    $("pages-info").textContent = "正在编译…";
    try {
      const response = await fetch("/preview?" + query);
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
        headers: { "Content-Type": "application/json", "X-Typstinit-Token": "__TOKEN__" },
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

  $("margin").addEventListener("input", schedule);
  ["tables", "figures", "boxes"].forEach((id) => $(id).addEventListener("change", schedule));
  $("create").addEventListener("click", createProject);
  refresh();
</script>
</body>
</html>
"""


def main():
    global NO_OPEN, SERVER_TOKEN

    parser = argparse.ArgumentParser(prog="typstinit", description="生成中文 Typst 论文模板")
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
    print(f"typstinit: 配置页 {url}")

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
