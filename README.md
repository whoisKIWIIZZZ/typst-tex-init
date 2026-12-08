# typst-tex-init

两个初始化命令，为中文论文生成字体和排版一致的两套模板：

- `texinit`：ctex + XeLaTeX 模板
- `typstinit`：Typst 模板，在浏览器里选配置并实时预览生成的页面，可生成论文或幻灯片

论文模板默认 A4、2.5cm 页边距、11pt 正文、Fandol 宋体、TeX Gyre Pagella 西文、Pagella Math 数学、2em 首行缩进、节标题宋体加粗；`typstinit` 的页边距可调，幻灯片使用 16:9 或 4:3。

## 安装

依赖：`typst` 0.14 及以上、`python3`、TeX Live（提供 Fandol 与 TeX Gyre 字体）、`latexmk`/`xelatex`（只用 LaTeX 模板时）。

```bash
git clone https://github.com/whoisKIWIIZZZ/typst-tex-init.git
cd typst-tex-init
mkdir -p ~/bin
ln -sfn "$PWD/typstinit" ~/bin/typstinit
ln -sfn "$PWD/texinit" ~/bin/texinit
```

`~/bin` 需要在 `PATH` 中。

## texinit

```bash
mkdir my-paper && cd my-paper && texinit
```

生成 `main.tex`、`prem.tex`、`.vscode/settings.json`（latexmk-xelatex recipe），然后打开 VS Code。`main.tex` 与 `prem.tex` 已存在时不写入任何文件。

`texinit --no-open` 不打开 VS Code。

## typstinit

```bash
mkdir my-paper && cd my-paper && typstinit
```

打开配置页，配置的是模板行为而不是示例正文：

- 模板类型：论文 / 幻灯片
- 页面：左右边距、上下边距分别设置；页码可居中、靠右或隐藏
- 字体：中文宋体 / 黑体 / 楷体 / 仿宋，西文 Pagella / Heros / Termes，数学 Pagella Math / New Computer Modern Math / STIX Two Math
- 正文：论文字号、幻灯片字号、行距（紧凑 / 标准 / 宽松）、论文首行缩进
- 论文标题：标题字体（黑体 / 宋体 / 楷体）、标题颜色、编号格式 1.1 / 1.1.1 / 不编号
- 表格：居中开关、表格字号（跟随正文 / 10pt / 9pt）；图与题注居中开关
- 提示框：三种框分别设置默认标题与颜色；共用圆角（直角 / 小 / 大）、边框（左侧色条 / 全边框 / 无）、填充（无 / 浅 / 中浅）
- 定理：颜色、形状（色条加浅底 / 上下线 / 纯文字）、编号（全文连续 / 按节重新编号）、证明框（灰底框 / 无框）、证毕符号（空心 / 实心 / 无）
- 幻灯片：16:9 或 4:3、主题色、内容页标题栏（下划线 / 色块 / 左侧竖条 / 纯文字）、标题对齐、标题页布局（居中 / 左对齐）
- cetz 坐标与曲线（`@preview/cetz:0.4.2`，首次编译联网下载）
- 生成后是否打开 VS Code

每改一项，右侧用 `typst compile --format svg` 编译真实输出并显示页面，预览与最终文件由同一套生成代码产出。点“生成项目”后写入 `main.typ` 与 `prem.typ`；任一文件已存在时拒绝覆盖。配置页带本次会话的随机令牌，其他本地页面不能触发生成。

生成后的 `prem.typ` 顶部集中保存这些配置，之后可以直接改：

```typst
#let page-margin = (x: 2.5cm, y: 2.5cm)
#let body-size = 11pt
#let line-leading = 1em
#let page-numbering = "1"
#let heading-font = (latin, cjk)
#let table-size = none
#let callout-border = "left"
#let theorem-style = "bar"
#let theorem-numbering = "continuous"
#let qed = $square.stroked$
```

### 命令选项

| 选项 | 作用 |
|---|---|
| `--no-ui` | 跳过配置页，按默认配置直接生成 |
| `--no-open` | 生成后不打开 VS Code |
| `--no-browser` | 不自动打开浏览器，只打印配置页地址 |

### 论文组件

- `#image-text(image("x.png", width: 100%), [说明文字])`：左图右文，图占 46% 栏宽，正文在右栏顶部对齐。
- `#note[...]`、`#tip[...]`、`#warn[...]`：提示框，默认标题、颜色与形状来自配置；`#note(title: [自定义])[...]` 可单次覆盖标题。
- `#theorem[...]`、`#lemma[...]`、`#corollary[...]`、`#definition[...]`：共用计数器，`title:` 可加括号说明；外观与编号方式来自配置。
- `#proof[...]`：证明块，是否有灰底框与末尾符号由配置决定。
- `#canvas({ import draw: * ... })`：cetz 绘图，开启“cetz 坐标与曲线”后可用。
- `#cover`、`#abstract-block`、`#heiti`、`#kaishu`、`#fangsong`、`#mono`：标题页、摘要与字体切换。

### 幻灯片

`main.typ` 用三个组件写页面，不依赖额外主题包：

```typst
#title-slide(title: "标题", subtitle: "副标题", author: "作者", date: [2026 年 12 月])
#section-slide[章节名]
#slide(title: "页标题")[
  - 要点
]
```

正文字号、行距、页边距、主题色与标题栏样式都来自配置；不缩进、两端不强制对齐。页码位置与论文共用同一项设置。幻灯片同样可以使用提示框、定理与证明框、cetz 和 `image-text`。

### 预览与字体

预览由 `typst` 的 SVG 导出完成，不依赖 tinymist；生成的项目可以直接用 tinymist 或其他 LSP 编辑。

`typstinit` 启动时会检查字体，缺 Fandol 与 `TeX Gyre Pagella Math` 时从 TeX Live 链接到 `~/Library/Fonts`，typst 与 tinymist 都能找到。

## 文件

| 文件 | 作用 |
|---|---|
| `typstinit` | bash 启动器：解析自身路径、准备字体、调用 Python |
| `typstinit.py` | 配置页 HTTP 服务、预览编译、模板生成 |
| `texinit` | LaTeX 模板生成器 |
