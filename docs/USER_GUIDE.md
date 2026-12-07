# myLibrary 用户指南 / User Guide

> 完整的使用说明（原 README），从安装到每个功能。项目简介见 [../README.md](../README.md)。
> The complete manual (formerly the README), from installation to every feature. For an
> overview of the project, see [../README.md](../README.md).


**用你自己的 PDF 学习：阅读、查词、做笔记、记录进度，全部在你自己的电脑上。**
**Study from your own PDFs: read, look up words, take notes and track progress, all on your own computer.**

myLibrary 是一个本地运行的学习工具，适用于任何学科的书籍、论文和学位论文。
myLibrary is a study tool that runs locally, for books, papers and theses in any subject.

- **阅读 Read**：在浏览器里的阅读器（PDF.js）中读书，自动记住读到哪一页。
  Read in a browser-based reader (PDF.js) that remembers where you stopped.
- **查词 Look up**：双击单词或拖选短语，先看学科术语表的释义，再看离线英汉词典。
  Double-click a word or drag over a phrase: your subject glossaries first, then an offline
  English–Chinese dictionary.
- **搜索 Search**：一次搜索你所有的书，看看不同作者如何解释同一个概念。
  Search all your books at once to see how different authors explain the same idea.
- **笔记 Notes**：每章一个 Markdown 笔记，可以在 PDF 旁边直接编辑和预览。
  One Markdown note per chapter, edited and previewed right beside the PDF.
- **进度 Progress**：章节勾选、阅读记录、生词复习卡片，以及（可选）检验例题的 Python 脚本。
  Chapter ticks, a reading log, vocabulary review cards and (optionally) Python scripts for
  checking worked examples.

**不包含任何书籍**：请使用你自己的 PDF。**No books are included**: bring your own PDFs.

**非商业用途免费**（个人学习、学校、研究；见[许可](#18-许可贡献与安装包--license-contributing-and-the-package)）。
免安装的**现成安装包**（不需要 Python 或命令行）即将推出，价格 **9.9 元人民币**。欢迎贡献：见
[CONTRIBUTING.md](../CONTRIBUTING.md)。
**Free for non-commercial use** (personal study, schools, research; see
[License](#18-许可贡献与安装包--license-contributing-and-the-package)). A **ready-to-use
package** (no Python or command line needed) is coming soon, for **9.9 RMB**. Contributions are
welcome: see [CONTRIBUTING.md](../CONTRIBUTING.md).

> 作者用它学习光学设计。本仓库的 `library/` 是作者书库的一份**冻结的公开示例**：书架、笔记、约 300
> 条的光学术语表、章节脚本和一个小型光学代码模块（书本身不包含在内）。myLibrary 从不打开或修改它；想试用的话，把它复制到
> 别处，再作为私人书库添加。你自己的书库放在单独的文件夹里，可以用于任何学科（见[用于你自己的学科](#16-用于你自己的学科--use-it-for-your-own-subject)）。
> The author uses it to learn optical design. `library/` in this repository is a **frozen public
> showcase** of the author's library: shelves, notes, an optics glossary of about 300 terms,
> chapter scripts and a small optics code module (the books themselves are not included).
> myLibrary never opens or changes it; to try it out, copy it elsewhere and add it as a
> personal library. Your own library lives in its own folder, for any subject (see
> [Use it for your own subject](#16-用于你自己的学科--use-it-for-your-own-subject)).

**关于本文档 / About this guide.** 中文在前，英文紧随其后。按钮名称按界面原样写出（界面上的中文按钮都带英文）。
Chinese comes first, English right after it. Button names are written exactly as they appear
in the app (every Chinese label in the app has its English next to it).

---

## 目录 / Contents

1. [安装与首次启动 / Installation and first launch](#1-安装与首次启动--installation-and-first-launch)
2. [一次典型的学习 / A typical study session](#2-一次典型的学习--a-typical-study-session)
3. [书库页面 / The library page](#3-书库页面--the-library-page)
4. [添加和管理文档 / Adding and managing documents](#4-添加和管理文档--adding-and-managing-documents)
5. [阅读器 / The reader](#5-阅读器--the-reader)
6. [查词与学术阅读 / Looking up words and terms](#6-查词与学术阅读--looking-up-words-and-terms)
7. [术语表 / Glossaries](#7-术语表--glossaries)
8. [搜索与发现 / Search and discovery](#8-搜索与发现--search-and-discovery)
9. [笔记 / Notes](#9-笔记--notes)
10. [学习与进度 / Learning and progress](#10-学习与进度--learning-and-progress)
11. [数据存储与安全 / Your data and keeping it safe](#11-数据存储与安全--your-data-and-keeping-it-safe)
12. [设置 / Settings](#12-设置--settings)
13. [命令参考 / Command reference](#13-命令参考--command-reference)
14. [常见问题 / Troubleshooting and FAQ](#14-常见问题--troubleshooting-and-faq)
15. [功能状态：已实现、已验证、计划中 / Feature status: implemented, verified, planned](#15-功能状态已实现已验证计划中--feature-status-implemented-verified-planned)
16. [用于你自己的学科 / Use it for your own subject](#16-用于你自己的学科--use-it-for-your-own-subject)
17. [开发与测试 / Development and testing](#17-开发与测试--development-and-testing)
18. [许可、贡献与安装包 / License, contributing and the package](#18-许可贡献与安装包--license-contributing-and-the-package)
19. [使用的组件 / Built with](#19-使用的组件--built-with)

---

## 1. 安装与首次启动 / Installation and first launch

### 1.1 准备 / Prerequisites

| 需要 Needed | 用途 What for |
|---|---|
| [uv](https://docs.astral.sh/uv/) | 安装 Python 和所需的包。Installs Python and the packages. |
| [Git](https://git-scm.com/) | 下载本工具（也可以下载 zip）。Downloads the tool (or download the zip). |
| 现代浏览器 A modern browser | 书库页面和阅读器（作者用 Microsoft Edge）。The library page and the reader (the author uses Microsoft Edge). |
| 可选 Optional: [VS Code](https://code.visualstudio.com/) + Python 扩展 extension | 在外部编辑器中写笔记、运行章节脚本。Notes in an outside editor, and chapter scripts. |

本工具在 **Windows** 上开发和测试（CI 也运行在 Windows 上）。桌面快捷方式和文件夹选择对话框只在 Windows 上有；在其他系统上请从终端启动服务器（未测试）。
The tool is developed and tested on **Windows** (CI runs on Windows too). The desktop shortcut
and the folder picker are Windows-only; on other systems, start the server from a terminal
(not tested).

### 1.2 安装 / Install with uv

```powershell
# 工具放在你的用户文件夹，例如 C:\Users\<you>\myLibrary
# The tool goes into your home folder, e.g. C:\Users\<you>\myLibrary
git clone https://github.com/NanLi0207/myLibrary.git "$HOME\myLibrary"
cd "$HOME\myLibrary"
uv sync                                # 安装 Python 和包 (.venv) / install Python and the packages
uv run scripts/make_shortcut.py        # Windows：桌面和开始菜单快捷方式 / Desktop + Start menu shortcut
```

这个文件夹只放**工具**。你的书和笔记放在单独的**书库**文件夹里（首次启动时创建），所以用 `git pull` 更新工具永远不会碰到它们。
This folder holds only **the tool**. Your books and notes go into a separate **library** folder
(created on first start), so updating the tool with `git pull` never touches them.

> 如果刚用 winget 安装了 uv，终端找不到 `uv`：关闭并重新打开终端（或 VS Code）。
> If you just installed uv with winget and the terminal can't find `uv`: close and reopen the
> terminal (or VS Code).

### 1.3 Windows 快捷方式 / Windows shortcuts

`uv run scripts/make_shortcut.py` 在**桌面**和**开始菜单**创建名为 **myLibrary** 的快捷方式。双击它（或按 Win 键输入 "myLibrary"）即可启动。服务器在一个**最小化的窗口**中运行。
`uv run scripts/make_shortcut.py` creates a **myLibrary** shortcut on the **Desktop** and in the
**Start menu**. Double-click it (or press Win and type "myLibrary") to start. The server runs
in a **minimized window**.

### 1.4 启动和停止 / Starting and stopping

| 操作 Action | 怎么做 How |
|---|---|
| 启动 Start | 双击 **myLibrary** 快捷方式，或运行 `uv run scripts/library_server.py`。书库页面会在浏览器中打开：`http://127.0.0.1:8765`。Double-click the **myLibrary** shortcut, or run `uv run scripts/library_server.py`. The library page opens in your browser at `http://127.0.0.1:8765`. |
| 已经在运行时再次启动 Start again while running | 只会重新打开页面（该书库已在其他端口运行时也一样）。如果另一个 myLibrary 正在用**另一个**书库运行，会提示你先退出它或换端口。It just opens the page again (also when that library is already open on another port). If another myLibrary is running with a **different** library, it tells you to quit that one or use another port. |
| 多个书库 Several libraries | 在源码目录中双击 **Start myLibrary Dev.cmd**，先选**书库模式**：私人书库 (Personal Libraries) 或 测试/示例书库 (Test & Demo)；书库页面上的 **📚 切换书库 (Switch library)** 也可以切换。见 [docs/LIBRARIES.md](LIBRARIES.md)（也讲如何把整个书库复制到另一台电脑）。In a source checkout, double-click **Start myLibrary Dev.cmd** and choose a **Library Mode** first; **📚 Switch library** on the library page switches too. See [docs/LIBRARIES.md](LIBRARIES.md) (also: copying a whole library to another computer). |
| 停止 Stop | 书库页面上的 **Quit**；或关闭最小化的服务器窗口；在终端中按 Ctrl+C。你在每本书中的位置已经保存。**Quit** on the library page; or close the minimized server window; or Ctrl+C in the terminal. Your place in each book is already saved. |
| 换端口 Another port | `uv run scripts/library_server.py --port 8766` |

服务器**只监听你自己的电脑**（127.0.0.1），其他电脑无法访问。
The server **listens only on your own computer** (127.0.0.1); other computers can't reach it.

### 1.5 首次启动 / The first start

1. **创建书库 Creates a library**：没有设置书库时，首次启动会创建 `文档\myLibrary Library`（`Documents\myLibrary Library`）并记住它（写入工具文件夹中的 `local.toml`）。
   With no library set, the first start creates `Documents\myLibrary Library` and remembers it
   (in `local.toml` in the tool's folder).
2. **下载阅读器组件 Downloads the reading view**：PDF 阅读器（PDF.js）、离线词典（ECDICT）、笔记预览库（markdown-it）和公式库（KaTeX），共约 74 MB，只下载一次，固定版本并校验 checksum。下载完成前，书以普通 PDF 打开，没有查词和笔记面板。
   The PDF viewer (PDF.js), the offline dictionary (ECDICT), the notes' preview library
   (markdown-it) and its maths (KaTeX), about 74 MB, downloaded once, pinned and
   checksum-verified. Until they're ready, books open as plain PDFs, without lookup or the notes
   panel.
3. **建立搜索索引 Indexes your books** for full-text search, in the background (seconds per book).
4. **恢复中断的操作 Recovers interrupted operations**：如果上次的重命名被中断，会自动回滚。
   If a rename was interrupted last time, it's rolled back.

然后把 PDF 加进来：点击 **＋ Add**，或把 PDF 拖到页面上（见[第 4 节](#4-添加和管理文档--adding-and-managing-documents)）。
Then add your PDFs: click **＋ Add**, or drag PDFs onto the page (see
[section 4](#4-添加和管理文档--adding-and-managing-documents)).

<!-- 截图建议 / Screenshot suggestion: docs/images/library-page-first-start.png — the empty library page right after the first start, with ＋ Add highlighted. -->

### 1.6 现成安装包 / The ready-to-use package

安装包（Windows，zip）包含便携版 Python、PDF 阅读器、词典和笔记预览库，**首次启动即可离线使用**，无需命令行。
The package (Windows, zip) includes a portable Python, the PDF viewer, the dictionary and the
notes' preview library: it **works offline from the first start**, with no command line.

1. 解压到你想放的位置（例如 `D:\myLibrary`），双击 **Start myLibrary.cmd**。
   Unzip it where you want to keep it (e.g. `D:\myLibrary`) and double-click
   **Start myLibrary.cmd**.
2. 首次启动会在桌面和开始菜单创建 **myLibrary** 快捷方式，以后用它们启动。安装包不显示服务器窗口，用页面上的 **Quit** 停止。
   The first start creates **myLibrary** shortcuts on the Desktop and in the Start menu; use
   those from then on. The package shows no server window: stop it with **Quit** on the page.
3. 设置保存在 `%APPDATA%\myLibrary\settings.toml`，日志在 `%APPDATA%\myLibrary\myLibrary.log`，所以换新版本时设置保留。
   Settings are kept in `%APPDATA%\myLibrary\settings.toml` and the log in
   `%APPDATA%\myLibrary\myLibrary.log`, so a new version keeps them.

安装包关闭了 Python 功能（章节脚本），其余阅读和学习功能都有。**Show the Python features** 设置在安装包中默认关闭。
The package leaves out the Python features (chapter scripts); everything else for reading and
studying is there. The **Show the Python features** setting is off by default in the package.

### 1.7 离线使用与需要联网的功能 / Offline use and what needs the internet

首次下载完成后，阅读、查词、标注、笔记、全文搜索、生词复习和阅读记录都**完全离线**。以下功能需要联网：
After the first download, reading, lookup, marks, notes, full-text search, vocabulary review and
the reading log work **fully offline**. These need the internet:

| 功能 Feature | 联系的网站 What it contacts |
|---|---|
| 首次下载阅读器组件 First download of the reading view | PDF.js、ECDICT、markdown-it、KaTeX 的下载地址 Their download sites |
| 添加文档时识别信息 Identifying a document when it's added | Open Library、Crossref、DataCite、arXiv、OpenAlex（`add_book.py --offline` 跳过 Open Library 查询 / skips the Open Library lookup） |
| 学科分类 Subjects | OpenAlex（添加时和 ⟳ Refresh 时 / when adding and on ⟳ Refresh） |
| 🔎 Find online 和 ＋ Add to library | OpenAlex、Crossref、DataCite、arXiv、Open Library，以及开放获取 PDF 的网站 and the open-access PDF's site |
| 保存 OpenAlex 密钥时检查 Checking an OpenAlex key when saved | api.openalex.org |
| 弹窗中的链接 Links in the popup | Wikipedia、维基百科 (Chinese Wikipedia)、百度百科 (Baidu Baike)、Bing 翻译 (Bing Translator)：只在你点击时，并把所选文字发送给该网站 only when you click, and they send the selected text to that site |
| ☁ Back up | 你的 Git 远程仓库（如 GitHub）；**目前暂停** Your git remote (e.g. GitHub); **paused for now** |

离线时，添加文档仍然可以：缺少的标题、年份和作者会从 PDF 本身读取。离线时每次在线查询会先重试几秒再放弃，所以离线添加较慢。
Offline, adding documents still works: a missing title, year or author is read from the PDF
itself. Each online lookup retries for a few seconds before giving up, so adding while offline
is slower.

---

## 2. 一次典型的学习 / A typical study session

1. **打开书库**，在你正在读的书上点击 **Continue · p. N**。书会在阅读器中打开到你上次停下的那一页，这一章的笔记出现在右侧的笔记面板中。
   **Open the library** and click **Continue · p. N** on the book you're reading. It opens in
   the reader at the page where you stopped, with that chapter's notes in the notes panel on
   the right.
2. **阅读。** 双击不认识的单词，或拖选一个短语（见[第 6 节](#6-查词与学术阅读--looking-up-words-and-terms)）。用 **加入生词本** (Save word) 保存有用的单词。
   **Read.** Double-click a word you don't know, or drag over a phrase (see
   [section 6](#6-查词与学术阅读--looking-up-words-and-terms)). Keep useful words with
   **加入生词本** (Save word).
3. **用自己的话做笔记**，写在面板中：要点、公式、问题。停止输入 1.5 秒后自动保存。
   **Take notes in your own words** in the panel: key ideas, equations, questions. They're saved
   1.5 seconds after you stop typing.
4. **用 Python 检验**（可选）：在章节上点击 **Script**，重新计算例题（见[第 10.4 节](#104-章节脚本--chapter-scripts)）。
   **Check it in Python** (optional): click **Script** on the chapter and recompute a worked
   example (see [section 10.4](#104-章节脚本--chapter-scripts)).
5. **随时停下。** 位置会自动保存，直接关闭标签页即可。
   **Stop whenever you like.** Your place is saved automatically; just close the tab.
6. **读完一章后**，在书库页面上勾选它（Chapters → 复选框 checkbox）。
   **When you've finished a chapter**, tick it on the library page (Chapters → checkbox).

---

## 3. 书库页面 / The library page

书库页面是 myLibrary 的主页：每个文档一张卡片（或列表中的一行），顶部是工具按钮。
The library page is myLibrary's home: one card (or list line) per document, with the tools at
the top.

<!-- 截图建议 / Screenshot suggestion: docs/images/library-page.png — the library page with the top bar, shelf bar and a few cards. -->

### 3.1 顶部按钮 / The top bar

| 按钮 Button | 作用 What it does |
|---|---|
| **＋ Add** | 选择 PDF（书、论文或学位论文）添加到书库。也可以直接把 PDF 拖到页面上。Choose PDFs (books, papers or theses) to add. You can also drag PDFs onto the page. |
| **⟳ Refresh** | 登记你手动复制到 `books/`、`papers/` 或 `theses/` 中的 PDF；为没有学科的条目查找学科；检查重复（见 [4.8](#48-刷新--refresh)）。Registers PDFs you copied into `books/`, `papers/` or `theses/` yourself; looks up subjects for items without one; checks for repeats (see [4.8](#48-刷新--refresh)). |
| **🔎 Find online** | 在网上查找书、论文和学位论文（见 [8.3](#83-在线查找--find-online)）。Searches the internet for books, papers and theses (see [8.3](#83-在线查找--find-online)). |
| **📇 Review words** | 生词复习卡片；数字表示今天要复习的个数（见 [10.2](#102-复习生词--review-words)）。Vocabulary review cards; the number shows how many are due (see [10.2](#102-复习生词--review-words)). |
| **☁ Back up** | 自动 Git 备份，**目前暂停**：显示为 ☁ Back up (paused)，点击只说明原因，不提交也不推送；只在书库位于有上游分支的 Git 仓库中时显示（见 [11.4](#114-备份与恢复--backup-and-restore)）。The automatic Git backup, **paused for now**: shown as ☁ Back up (paused); clicking it only says why, committing and pushing nothing. Shown only when the library is in a git repository with an upstream (see [11.4](#114-备份与恢复--backup-and-restore)). |
| **💾 Back up** | 把书库备份成带日期的 zip，放到你选择的文件夹。没有 Git 上游、已设置备份文件夹、或 ☁ Git 备份暂停时（目前如此）显示。Saves a dated zip of the library to a folder you choose. Shown without a git upstream, when a backup folder is set, or while the ☁ Git backup is paused (as now). |
| **⚙ Settings** | 设置（见[第 12 节](#12-设置--settings)）。Settings (see [section 12](#12-设置--settings)). |
| **Quit** | 停止 myLibrary（先询问）。正在运行的任务会先到达安全点再停止。Stops myLibrary (asks first). Running jobs reach a safe point before it stops. |

标题下面的一行显示统计（书、论文、学位论文、页数、已读章节），以及阅读记录：**📈 🔥 3-day streak · 2 h 10 min this week ›**。点击它打开阅读记录（见 [10.1](#101-阅读记录--reading-log)）。
The line under the title shows totals (books, papers, theses, pages, chapters read) and your
reading log: **📈 🔥 3-day streak · 2 h 10 min this week ›**. Click it for the reading log (see
[10.1](#101-阅读记录--reading-log)).

### 3.2 搜索、筛选和排序 / Search, filter and sort

| 控件 Control | 作用 What it does |
|---|---|
| 搜索框 Search box | 每个词都必须出现在以下任一项中：标题、作者、年份、出版社、期刊、大学、导师、ISBN、DOI、关键词、学科、书架、章节标题。找不到时提供 **🔎 Search online**，用同样的词在网上搜索。Every word must appear in the title, authors, year, publisher, journal, university, supervisors, ISBN, DOI, keywords, subject, shelf or chapter titles. When nothing matches, **🔎 Search online** searches the internet for the same words. |
| 类型菜单 Kind menu | **All / Books / Papers / Theses**，带数量。With counts. |
| 学科领域菜单 Field menu | 一次只显示一个领域（来自 OpenAlex）；没有任何条目有领域时隐藏。Shows one field at a time (from OpenAlex); hidden when no item has one. |
| 书架栏 Shelf bar | **All** 和当前显示条目所在的每个书架，带数量；点击只看这个书架。**All** and each shelf of the items shown, with counts; click one to see only that shelf. |
| 排序 Sort | **Sort: title / author / newest / progress / recently added / recently read** |
| **▦ Cards / ☰ List** | 卡片或紧凑列表。超过 24 个条目时默认是列表。Cards or a compact list. More than 24 items starts as a list. |

类型、领域、书架、排序和视图都会记在这个浏览器里。
Kind, field, shelf, sort and view are remembered in this browser.

**列表视图 / List view.** 每行显示类型、标题、作者、年份、ISBN 或 DOI、进度、上次阅读和 **Continue · p. N**（或 **Start reading**）。点击某一行（或在行上按 Enter / 空格）展开它的完整卡片，再点一次收起。**▾ Unfold all** 展开所有显示的行，**▴ Fold all** 全部收起。点击列名（标题、作者、年份、进度、上次阅读）排序。
Each line shows the kind, title, authors, year, ISBN or DOI, progress, last read and
**Continue · p. N** (or **Start reading**). Click a line (or press Enter or Space on it) to
unfold its full card; click again to fold it. **▾ Unfold all** opens every line shown,
**▴ Fold all** closes them. The column names (title, author, year, progress, last read) sort
the list.

### 3.3 卡片上的按钮 / On each card

| 按钮或内容 Button or item | 作用 What it does |
|---|---|
| **Continue · p. N** | 在上次读到的页面打开，这一章的笔记在笔记面板中（如果有章节脚本，也在编辑器中打开）。Opens at the page you last read, with that chapter's notes in the notes panel (and its script in your editor, if there is one). |
| **Start reading** / **Continue** / **Read again** / **Read** | 还没有保存位置时：打开第一个未勾选的章节（全部勾选时是 Read again；没有章节时是 Read）。No page saved yet: opens the first unticked chapter (Read again when all are ticked; Read without chapters). |
| **PDF** | 在阅读器中从第一页打开。文件不在时显示 **PDF missing**，笔记和脚本仍然可以打开。Opens in the reader at page 1. If the file is gone, it shows **PDF missing**; notes and scripts still open. |
| **Notes** | 在外部编辑器中打开笔记的 `README.md`（论文是 `notes.md`）（见[第 12 节](#12-设置--settings)）。Opens the notes' `README.md` (`notes.md` for a paper) in your outside editor (see [section 12](#12-设置--settings)). |
| **Chapters** | 显示章节列表：每章有复选框（勾选 = 读完）、**Read**（打开这一章）和 **Script**（Python 脚本，仅在开启 Python 功能时）。Shows the chapter list: a checkbox (tick = finished), **Read** (opens that chapter) and **Script** (its Python script, only with the Python features on). |
| **Mark as read** / **✓ Read** | 仅论文（代替 Chapters）：标记已读或未读。Papers only (instead of Chapters): mark it read or unread. |
| **Shelves** | 编辑这个条目所在的书架，用 `;` 分隔（最多 12 个）。Edit the item's shelves, separated by `;` (at most 12). |
| **OCR (~N min)** | 仅扫描版：在后台添加文字层（见 [4.6](#46-扫描版与-ocr--scanned-documents-and-ocr)）。Scans only: adds a text layer in the background (see [4.6](#46-扫描版与-ocr--scanned-documents-and-ocr)). |
| **Cite ▾** | 引用格式菜单，每种都有预览，点击即复制：APA、IEEE、GB/T 7714（中国国家标准 Chinese national standard）、BibTeX (LaTeX)、RIS (EndNote, Zotero, Mendeley)。A menu of citation formats, each with a preview; click one to copy it. |
| **DOI 10.…** / **ISBN** / **Open Library** | 出版社或大学的页面链接。Links to the work's page. |
| 标签 Tags | 类型（Book / Paper / 学位类型 degree），论文和学位论文的关键词，绿色的书架标签，学科（例如 "工程 Engineering › Railway Engineering and Dynamics"）。The kind (Book / Paper / degree), keywords for papers and theses, green shelf tags, and the subject. |
| 进度 Progress | 进度条和 "0/8 chapters · 3%"；"Last read: page 41 · Ch 2 · date" 或 "Next: <chapter>"。The bar and "0/8 chapters · 3%"; "Last read: page 41 · Ch 2 · date" or "Next: <chapter>". |

书库页面**没有**删除、重命名或修改书目信息的按钮。移除文档用命令行（见 [4.9](#49-移除文档--removing-a-document)）。
The library page has **no** delete, rename or edit-details buttons. Removing a document is done
from the terminal (see [4.9](#49-移除文档--removing-a-document)).

### 3.4 进度与勾选章节 / Progress and ticking chapters

**勾选**表示你把这一章标记为**读完**。勾选会把 `- [x]` 写入这本书的 `notes/<book>/README.md`；你也可以手动编辑这个清单。没有任何操作会自动勾选章节：浏览不等于读完。
A **ticked** chapter is one you've marked as **finished**. Ticking writes `- [x]` into the
book's `notes/<book>/README.md`; you can also edit that checklist by hand. Nothing ticks a
chapter automatically: skimming isn't finishing.

**保存勾选 / Saving a tick:**
- 勾选后复选框立即显示新状态，并标为"正在保存"（变淡，左下角显示 **Saving 1 tick…**）；只有服务器确认写入 README 后才算保存。
  The box shows the new state at once, marked "saving" (faded, with **Saving 1 tick…** at the
  bottom left); it counts as saved only once the server has written it to the README.
- 保存失败（服务器未连接或出错）时，勾选保留并标红，左下角显示 **1 tick not saved** 和 **Retry**（重试）。服务器拒绝时（例如章节已不在 README 中），复选框回到 README 中的状态，左下角的说明一直显示到你点 **OK**。
  If saving fails (no server, or an error), the tick is kept and marked red, with **1 tick not
  saved** and **Retry** at the bottom left. If the server refuses it (e.g. the chapter is no
  longer in the README), the box goes back to the README's state, and a note at the bottom left
  says why until you click **OK**.
- 还有勾选没保存时关闭或离开页面，浏览器会先询问。快速连点同一个复选框时，以最后一次为准。
  Leaving the page while a tick isn't saved yet, the browser asks first. Clicking one box
  several times quickly: the last click is what's saved.
- **另一个标签页或窗口先改了同一章时**：你的点击不会覆盖它。复选框仍显示你的点击（橙色框），左下角说明现在的状态，并提供 **Apply mine**（应用我的：在最新状态上再保存一次）和 **OK**（保留现在的状态）。不会自动重试。在 VS Code 等编辑器中的修改不在此列：它们绕过了 myLibrary，较旧的标签页仍可能覆盖它们。
  **When another tab or window changed the same chapter first**, your click doesn't overwrite it.
  The box keeps showing your click (an amber outline), and a note at the bottom left says the
  chapter's state now, with **Apply mine** (save yours on that newer state) and **OK** (keep it as
  it is). Nothing is retried by itself. Changes made in an editor such as VS Code aren't covered:
  they bypass myLibrary, and an older tab can still overwrite them.
- 页面在保存完成前被关闭或浏览器崩溃时，这个勾选记在浏览器中，下次打开**同一个书库**的页面时自动再发送一次（每章只发送最后一次点击）；如果 README 在那次点击之后被修改过（例如在 VS Code 中，或阅读器更新了 "Last read"），就不会直接应用，而是像上面一样显示冲突，由你选择 **Apply mine** 或 **OK**。超过 30 天、损坏或者对应的章节已经不在的记录会被丢弃（不会保存），页面会说明丢弃了几个。
  If the page is closed or the browser crashes before the save completes, the tick is kept in
  the browser and sent again the next time **the same library's** page opens (only the last
  click of each chapter); if the README changed after that click (in VS Code, say, or the reader
  updating "Last read"), it isn't applied by itself: it shows as a conflict, as above, for you to choose **Apply mine**
  or **OK**. Kept ticks over 30 days
  old, damaged, or for a chapter no longer there are discarded (not saved), and the page says
  how many.
- 恢复只在同一个浏览器中进行（另一个浏览器、清除了网站数据或者浏览器不能存储时都没有），依靠的是电脑的时钟：如果时钟被往回调过，较早的点击可能被当作较新的。
  Recovery works only in the same browser (not another one, after its site data is cleared, or
  where it can't store anything), and it relies on the computer's clock: if the clock was set
  back, an older click can pass for a newer one.

**进度**取两者中较大的：已勾选章节的比例，或上次阅读的页码占全书页数的比例。**Sort: progress** 先列**在读** (Reading) 的文档（进度最多的在前，相同时最近读的在前），再列**想读** (To Read)（最近添加的在前），最后列**读完** (Finished)（最近读完的在前）。
**Progress** is whichever is further: the share of chapters ticked, or the last page read out
of the book's pages. **Sort: progress** lists **Reading** documents first (furthest along first, then the most recently read), then **To Read** (newest added first), then **Finished** (most recently finished first); formerly it put the furthest-along first, then the most recently
read.

#### 阅读状态 / Reading status

每个文档有一个阅读状态，在卡片和列表行的 **Status** 菜单中选择：

| 选择 Choice | 含义 Meaning |
|---|---|
| **Automatic** (自动) | 勾过章节或读过页面时为 **Reading** (在读)，否则为 **To Read** (想读)；菜单中显示现在推断出的状态，例如 "Automatic (Reading)"。从不自动变成读完。Reading once a chapter is ticked or a page read, else To Read; the menu shows which, e.g. "Automatic (Reading)". Never Finished by itself. |
| **To Read** (想读) / **Reading** (在读) | 你选择的状态，不管进度如何。The status you chose, whatever the progress. |
| **Finished** (读完) | 只有你选择时才是读完；记下日期（"since 2026-11-11"）。再次打开阅读不会改变它。Only when you choose it; the date is recorded ("since 2026-11-11"). Reading it again doesn't change it. |

- 读到最后一页或勾选了所有章节**不等于**读完：进度到 100% 时，卡片上会出现 **Mark as finished?**（标记为读完？），只有点击它才会改变状态。
  Reaching the last page or ticking every chapter **isn't** finishing: at 100% the card shows
  **Mark as finished?**, and only clicking it changes the status.
- 状态记在这本书笔记的 `README.md` 中的一行，例如 `Reading status: finished (2026-11-11)`；选 Automatic 会删掉这一行。其他内容（包括换行方式）不变。如果这一行写成了 myLibrary 不认识的样子，或者有多行，卡片上会显示 "Status: not understood"，菜单不可用，请在 README 中改正。
  The status is one line in the book's notes `README.md`, e.g. `Reading status: finished
  (2026-11-11)`; Automatic removes it. Nothing else changes (line endings included). If the line
  isn't one myLibrary understands, or there's more than one, the card shows "Status: not
  understood" and the menu isn't offered: correct it in the README.
- 筛选：搜索框旁边的 **Any status / To Read / Reading / Finished** 菜单（带数量），选择记在这个浏览器中。
  Filter: the **Any status / To Read / Reading / Finished** menu next to the search box (with
  counts), remembered in this browser.
- 保存方式和勾选章节一样：保存中、失败时可重试、在另一个标签页先改过时提供 **Apply mine** / **OK**，未保存时离开页面先询问。和勾选不同，状态的修改不会记在浏览器中：浏览器在保存完成前崩溃时，这次修改会丢失，下次打开时显示原来的状态。
  Saved like chapter ticks: saving, Retry on failure, **Apply mine** / **OK** when another tab
  changed it first, a question before leaving while unsaved. Unlike ticks, a status change isn't
  kept in the browser meanwhile: if the browser crashes before it's saved, the change is lost and
  the old status shows next time.
- 静态页面 `library.html` 显示状态并可以筛选，但不能修改。论文的 **Mark as read** 仍然只改变进度，不改变状态。
  The static `library.html` shows the status and filters by it, without changing it. A paper's
  **Mark as read** still changes only its progress, not its status.

### 3.5 学科与书架 / Subjects and shelves

**书架**按主题分组，一个条目可以在多个书架上。书架保存在 `catalog.csv` 的 `shelves` 列。
**Shelves** group documents by subject; an item can be on several. They're stored in the
`shelves` column of `catalog.csv`.

**每个条目都会得到一个学科**，来自 [OpenAlex](https://openalex.org) 对约 2.5 亿作品的分类（26 个领域，约 4,500 个主题，基于 Scopus 学科分类）：论文和学位论文按 DOI，书按标题和作者。
**Every item gets a subject** from [OpenAlex](https://openalex.org)'s classification of some
250 million works (26 fields, about 4,500 topics, based on the Scopus subject areas): a paper or
thesis by its DOI, a book by its title and author.

新条目如何放上书架（从不修改你自己放好的书架，也不凭弱证据猜测）：
How a new item is shelved (never changing shelves you set yourself, never guessing on weak
evidence):

1. OpenAlex 对主题有把握（分数 ≥ 0.5）：**这个主题成为书架**，没有的话就新建。
   OpenAlex is sure of the topic (score ≥ 0.5): **the topic becomes a shelf**, a new one if
   needed.
2. 你自己的书架：书架名出现在条目信息中（标题、关键词、学科、期刊），或条目与这个书架的条目很相似，或它使用了某个学科术语表中的专业术语；总是一起使用的书架会一起加上。
   Your own shelves: the shelf's name is in the item's details (title, keywords, subjects,
   journal), or the item closely resembles that shelf's items, or it uses the specialist terms
   of that shelf's glossary; shelves you always use together are added together.
3. 把握较小的主题（≥ 0.3），然后是最相似的书架。OpenAlex 没有记录的条目（报告、小出版社的书）取相似作品中最多的主题（如果大多数一致）。
   A less sure topic (≥ 0.3), then the clearly most similar shelf. An item OpenAlex has no
   record of (a report, a small publisher's book) gets the topic most similar works are about,
   if most of them agree.
4. 都不满足：保持不在任何书架上。
   None of these: it stays unshelved.

🕘 History 会说明条目被放到了哪里；卡片上的 **Shelves** 可以修改。在 `library.toml` 中给书架起中文名（附英文）：
The 🕘 History says where an item went; **Shelves** on its card changes it. Give a shelf a
label (Chinese with its English) in `library.toml`:

```toml
[shelves]
"Advanced optical system design" = "先进光学系统设计 Advanced optical system design"
"Railway Engineering and Dynamics" = "铁路工程与动力学 Railway Engineering and Dynamics"
```

条目的书架、学科和领域还决定查词弹窗中哪个术语表排在前面（见[第 7 节](#7-术语表--glossaries)）。
An item's shelves, subject and field also decide which glossary comes first in the lookup
popup (see [section 7](#7-术语表--glossaries)).

从终端查看 / From the terminal:

```powershell
uv run scripts/subjects.py           # 每个条目的学科 / each item's subject
uv run scripts/subjects.py --apply   # 记录学科并上架（同 ⟳ Refresh）/ record and shelve (as ⟳ Refresh does)
uv run scripts/shelves.py            # 建议的书架与你的选择对比 / suggestions next to your own choice
uv run scripts/shelves.py --apply    # 给不在任何书架上的条目上架 / shelve the items on no shelf
```

---

## 4. 添加和管理文档 / Adding and managing documents

### 4.1 名称与身份 / Names and identity

每个文档有一个**名称**（slug）：`<第一作者姓>-<年份>-<短标题>`，小写，例如 `shannon-1997-art-science-optical-design`。同一个名称用于 PDF、笔记文件夹和脚本文件夹。文档始终是 PDF。
Every document has a **name** (slug): `<first-author-surname>-<year>-<short-title>`, lowercase,
e.g. `shannon-1997-art-science-optical-design`. The same name is used for the PDF, its notes
folder and its scripts folder. Documents are always PDFs.

每个文档还有一个**永久 id**（UUID，`catalog.csv` 的第一列），添加时给定，永不改变。阅读记录、搜索、书库页面和阅读器都用这个 id。所以文档改名或修正信息后仍是同一个文档。`http://127.0.0.1:8765/read/<id>?page=12` 总能打开它（任何端口都可以）。
Every document also has a **permanent id** (a UUID, `catalog.csv`'s first column), given once
when it's added and never changed. The reading log, search, library page and reader all use
it, so a document stays the same document when it's renamed or its details are corrected.
`http://127.0.0.1:8765/read/<id>?page=12` always opens it (on whatever port the server uses).

### 4.2 从书库页面添加 / Adding from the library page

1. 点击 **＋ Add** 选择一个或多个 PDF，或从文件资源管理器**把 PDF 拖到页面上**（"Drop PDFs here to add them"）。其他文件会被跳过。
   Click **＋ Add** and choose one or more PDFs, or **drag PDFs from File Explorer onto the
   page** ("Drop PDFs here to add them"). Other files are skipped.
2. 每个 PDF 被复制到书库中，在后台识别、命名和登记；面板显示进度。
   Each PDF is copied into the library and identified, named and registered in the background;
   a panel shows the progress.
3. 完成后，消息收进 **🕘 History**（点击打开或关闭；出错会注明；**Clear** 清空）。页面会自动刷新。
   When they're done, the messages fold into **🕘 History** (click to open or close it; it
   says if anything went wrong; **Clear** empties it). The page reloads by itself.

**什么都不用输入。** 在线找不到的信息从 PDF 本身读取：首页上的大号标题、印刷的年份或 PDF 的创建日期、PDF 信息中的作者，都没有则为 "Unknown"。加密但可读的出版社 PDF 也可以添加。损坏的 PDF（例如下载中断）不会被添加，原样保留并给出提示。
**Nothing has to be typed in.** Whatever can't be found online comes from the PDF itself: the
large title on its first pages, a printed year or the PDF's creation date, the author in its
details, else "Unknown". Copy-protected (encrypted but readable) publisher PDFs work too. A
damaged PDF (e.g. a download that stopped halfway) isn't added; it's left as it is, with a
message.

书的识别顺序：文件名或前几页中的 ISBN（在 Open Library 查询）、PDF 元数据、清理后的文件名、版权页，最后是 Open Library 标题搜索。
A book is identified from, in order: an ISBN in the file name or on the first pages (looked up
on Open Library), the PDF's metadata, the cleaned file name, the copyright line, and finally an
Open Library title search.

### 4.3 重复的文档 / Repeats

同一个文件不会被添加两次，无论从哪里进来（＋ Add、拖放、Find online、⟳ Refresh、`add_book.py`）。只有**内容完全相同的文件**才算**重复**：它被移到 `archive/`，书库条目缺少的信息（期刊……）会补上，History 会说明发生了什么。
The same file is never added twice, however it comes in (＋ Add, dragging, Find online,
⟳ Refresh, `add_book.py`). Only an **identical file** counts as a **repeat**: it's moved to
`archive/`, details the library's entry lacked (the journal, ...) are added, and the History
says what happened.

**相同的 DOI 或 ISBN 不算重复**，仅仅标题或名称相同也不算：一章、几章和整本书都带有书的 ISBN，一篇文章和它的补充材料、接受稿都带有文章的 DOI。
所以只共享 DOI 或 ISBN 的 PDF 作为**各自的文档**保留（各自的笔记和进度），从不被替换、移走或合并，消息会说明它与哪个文档共享 DOI 或 ISBN。
更好的副本（例如有文字层的版本代替扫描件）也不会自动替换：两者都保留，由你决定；如果它们其实是同一个，删除不需要的那个即可。
**The same DOI or ISBN is not a repeat**, nor is the same title or name: one chapter, several
chapters and the whole book all carry the book's ISBN; an article, its supplementary material
and its accepted manuscript all carry the article's DOI. So PDFs that only share a DOI or ISBN
are kept as **documents of their own** (each with its own notes and progress), never replaced,
moved or merged, and the message names the document they share it with. A better copy (e.g. a
searchable version of a scan) doesn't replace the other automatically either: both are kept,
and you decide; if they are in fact the same, remove the one you don't need.

⟳ Refresh 发现同一个文件登记了两次时，保留**信息更多**的那一条（信息、书签、页数），把另一条的笔记、勾选、进度、生词和脚本移过去，再把它移到 `archive/`；两条都有你的工作时只报告，不动。
When ⟳ Refresh finds the same file entered twice, it keeps the entry with **more information**
(details, bookmarks, pages), moves the other's notes, ticks, progress, words and scripts to it,
and moves the other to `archive/`; if both hold your work, it only reports them.

### 4.4 从终端添加 / Adding from the terminal

把 PDF 放进书库的 `books/` 文件夹（文件名随意），然后：
Put the PDF into your library's `books/` folder with any file name, then:

```powershell
uv run scripts/add_book.py --dry-run   # 预览：建议的名称，以及每项信息的来源 / preview: the name, and where each detail came from
uv run scripts/add_book.py             # 执行 / do it
```

脚本识别文档、改名为它的名称、在 `catalog.csv` 中加一行，并根据 PDF 的目录（书签，没有则读印刷的目录页，扫描版用 OCR 读）为每章创建一个笔记模板。注意检查预览中标为来自 "filename" 的信息。信息错了可以指定：
The script identifies the document, renames it to its name, adds a row to `catalog.csv`, and
creates one notes template per chapter from the PDF's table of contents (bookmarks, else the
printed Contents pages, read with OCR for a scan). Check anything the dry run marks as coming
from the "filename". If a detail is wrong:

```powershell
uv run scripts/add_book.py "<library>/books/scan123.pdf" --author "Warren J. Smith" --year 2008 --title "Modern Optical Engineering"
```

| 选项 Option | 作用 What it does |
|---|---|
| `--refresh-chapters` | 重新读取章节列表；只替换还没写过的模板，你的笔记保留。Re-read the chapter lists; replaces only untouched templates, keeping your notes. |
| `--refresh-keywords` | 为没有关键词的论文和学位论文补充关键词。Fill in keywords for papers and theses that have none. |
| `--offline` | 不查询 Open Library。Skip the Open Library lookup. |
| `--ocr` / `--no-ocr` | 扫描版总是 / 从不添加 OCR 文字层（不问）。Always / never OCR scans (without asking). |
| `--publisher` | 指定出版社。Set the publisher. |

### 4.5 论文与学位论文 / Papers and theses

**论文**放在书库的 `papers/` 文件夹中。信息按以下顺序自动填写：
**Papers** live in the library's `papers/` folder. Their details are filled in automatically,
in this order:

1. PDF 信息或前两页中的 **DOI**（从不取参考文献中的 DOI）→ [Crossref](https://www.crossref.org/)：标题、全部作者、年份、期刊、卷、期、页码。
   Its **DOI**, from the PDF's details or its first two pages (never the reference list) →
   [Crossref](https://www.crossref.org/): title, all authors, year, journal, volume, issue,
   pages.
2. **arXiv 编号**（`arXiv:2101.01234`，或名为 `2101.01234.pdf` 的文件）→ arXiv；如果已正式发表，使用期刊版本。
   Its **arXiv number** (`arXiv:2101.01234`, or a file named `2101.01234.pdf`) → arXiv; if
   it's been published since, the journal version is used.
3. 没有编号（大多数老论文）：首页顶部的标题和作者，在 Crossref 搜索，然后在 OpenAlex 搜索。只有当结果的完整标题出现在这一页上时才采用；扫描版的首页先做 OCR。
   No number (most old papers): the title and authors at the top of page 1, searched on
   Crossref, then OpenAlex. A result is used only if its whole title is on that page; a
   scanned first page is read with OCR first.

`papers/` 中的 PDF 一定是论文；从别处添加的 PDF 被识别为论文时会移到 `papers/`。论文的笔记是一个 `notes/<name>/notes.md`（*Summary (in my own words)*、*Key results*、*Method*、*Questions*、*How it relates to my books*），README 中只有一项 *Read the paper*。关键词来自 PDF 信息、首页的 "Keywords:" 行或 OpenAlex。
A PDF in `papers/` is always a paper; one added elsewhere moves to `papers/` when it's
recognised as one. A paper has one notes file, `notes/<name>/notes.md` (*Summary (in my own
words)*, *Key results*, *Method*, *Questions*, *How it relates to my books*), and its README has
one checkbox, *Read the paper*. Keywords come from the PDF's details, its first page's
"Keywords:" line, or OpenAlex.

**学位论文**（博士、硕士、学士、Diplom）放在 `theses/` 中，通过**扉页**识别，例如 *"A thesis submitted … for the degree of Doctor of Philosophy"*、*"Dissertation zur Erlangung des Doktorgrades"*、*"Proefschrift"*、*"Thèse de doctorat"* 或 *"博士学位论文"* (doctoral dissertation)。信息来源依次为：DOI（Crossref 或 DataCite）、arXiv、OpenAlex、扉页本身（标题、作者、年份、学位、大学、导师）。扉页上印的拼写和年份与网上一致时以扉页为准。学位论文像书一样有章节笔记；**Cite** 给出学位论文格式。
**Theses** (PhD, master's, bachelor's, diploma) live in `theses/` and are recognised by their
**title page**, e.g. *"A thesis submitted … for the degree of Doctor of Philosophy"*,
*"Dissertation zur Erlangung des Doktorgrades"*, *"Proefschrift"*, *"Thèse de doctorat"* or
*"博士学位论文"* (doctoral dissertation). Details come from, in order: a DOI (Crossref or
DataCite), arXiv, OpenAlex, and the title page itself (title, author, year, degree,
university, supervisors). The title page's spelling and printed year win when they agree with
what's found online. A thesis has chapter notes like a book; **Cite** gives the thesis forms.

> 限制 Limitation：只有书、论文和学位论文三种类型；报告、标准和手册按书存储。中文文档的目录（第N章）还不能识别，中文章节标题会变成 `untitled`，OCR 文字层只支持拉丁字母。
> Only three types: book, paper and thesis; reports, standards and manuals are stored as
> books. Chinese contents pages (第N章, Chapter N) aren't recognised yet, Chinese chapter titles
> become `untitled`, and the OCR text layer is Latin-only.

### 4.6 扫描版与 OCR / Scanned documents and OCR

扫描版只有页面图像，文字不能选择或搜索。书库页面上这类文档有 **OCR (~N min)** 按钮：确认后在后台添加**隐形文字层**，显示进度条，你可以同时继续阅读。一次只运行一个 OCR。
A scan has only page images, so its text can't be selected or searched. On the library page it
has an **OCR (~N min)** button: after you confirm, it adds an **invisible text layer** in the
background with a progress bar, and you can keep reading meanwhile. One OCR runs at a time.

页面图像保持不变；**OCR 会替换书库中的 PDF**，原扫描件保存在 `archive/books/`。中断后会从停下的地方继续。OCR 文字的位置和拼写不会完全准确（见 [6.1](#61-查词方式--ways-to-look-something-up)）。
The page images stay the same; **OCR replaces the PDF in the library**, and the original scan is
kept in `archive/books/`. An interrupted run continues where it stopped. OCR text is never
perfectly placed or spelled (see [6.1](#61-查词方式--ways-to-look-something-up)).

```powershell
uv run scripts/ocr_pdf.py "<library>/books/<name>.pdf"   # 每页约 1.5 秒；先询问 / ~1.5 s per page; asks first
```

`add_book.py` 在添加扫描版时会询问是否 OCR，每次运行结束时也会询问 `books/` 中还没有文字层的扫描件（Enter = 否）。
`add_book.py` offers OCR for new scans, and at the end of every run asks about each scan in
`books/` that still has no text layer (Enter = no).

### 4.7 书签 / Bookmarks

```powershell
uv run scripts/add_bookmarks.py --dry-run   # 预览 / preview
uv run scripts/add_bookmarks.py             # 为没有书签的书添加可点击的目录 / add a clickable outline to books without one
```

使用书库已找到的章节起始页。已有书签的书从不修改；原文件保存在 `archive/books/`。
It uses the chapter pages the library has found. Books that already have bookmarks are never
changed; originals are kept in `archive/books/`.

### 4.8 刷新 / Refresh

**⟳ Refresh** 做三件事 / does three things:

1. 登记你手动放进 `books/`、`papers/`、`theses/` 的 PDF（等同于 `add_book.py`）。
   Registers PDFs you put into `books/`, `papers/` or `theses/` yourself (like `add_book.py`).
2. 为还没有学科的条目查询学科。
   Looks up subjects for items that don't have one.
3. 检查书库中已有的**重复条目**：保留信息更多的那个（完全相同时保留先添加的）。如果另一个条目有你的内容，先**把内容移过去**：勾选的章节、上次阅读的位置、笔记（写入对应章节的笔记）、生词、章节脚本和书架；然后把它完整地移到 `archive/` 作为备份。如果两个都有你的内容，什么都不动，History 会列出这一对让你决定。
   Checks for **repeats already in the library**: keeps the one with more information
   (identical copies: the one added first). If the other one holds your work, it's **moved
   over first**: ticked chapters, the last-read page, your notes (into the matching chapter's
   notes), saved words, chapter scripts and shelves; the other entry then goes to `archive/`
   complete, as a backup. If both hold your work, nothing is touched and the History names the
   pair for you to decide.

### 4.9 移除文档 / Removing a document

移除只能在终端中进行 / Removing is done from the terminal:

```powershell
uv run scripts/add_book.py --remove <name or id> --dry-run   # 预览 / preview
uv run scripts/add_book.py --remove <name or id>             # 移动前会询问 / asks before moving anything
```

PDF、笔记和脚本移到 `archive/`，**不删除任何东西**。id 不会被遗忘：`retired-documents.json` 记录它已被移除，所以阅读记录仍以标题显示它。要恢复：把文件移回去，然后运行 `add_book.py`。如果你只删除了 PDF，卡片仍在并显示 "PDF missing"，笔记和脚本仍可打开。
The PDF, notes and scripts move to `archive/`; **nothing is deleted**. The id isn't forgotten:
`retired-documents.json` records that it was removed, so your reading history still shows it by
its title. To bring it back, move its files back and run `add_book.py`. If you only delete the
PDF, the card stays and says "PDF missing"; its notes and scripts still open.

移进 `archive/` 需要书库位于本地 NTFS 驱动器（Windows）上：myLibrary 通过文件自身的句柄移动它，从不经过链接或联接移到书库以外，也从不覆盖任何东西。在其他驱动器上（网络共享、FAT、exFAT、ReFS）会被拒绝，什么都不改动；本身是链接或联接的项目不会被移动。移除、⟳ Refresh 合并重复条目、相同文件的副本移进 `archive/`（被拒绝时它留在原处，并有说明）和章节刷新的旧模板都是如此。移除被中断时，下次启动会完成它或报告它；在此之前这份文档不接受新的笔记。
Moving into `archive/` needs the library on a local NTFS drive (Windows): myLibrary moves each
item through its own handle, never through a link or junction to a place outside the library,
and never over anything. On other drives (network shares, FAT, exFAT, ReFS) it is refused and
nothing is changed; an item that is itself a link or junction isn't moved. This applies to
removing, to Refresh merging a repeated entry, to an identical copy going to `archive/` (when
refused, it stays where it was, with a message) and to a chapter refresh's old templates. An
interrupted removal is finished or reported at the next start; until then that document takes
no new notes.

启动时如果报告“发现一个替换操作记录（OCR 或书签事务）……原样保留，什么都没有改动”：这个版本还不执行这类记录（它们来自较新或未完成的 myLibrary），所以保留它们，不移动任何文件。不要删除 `.myLibrary/operations/` 中的记录，也不要覆盖 PDF；保留整个书库文件夹的副本，并报告这条消息。OCR 和书签目前仍按原来的方式替换 PDF。
If the start reports "a replacement operation record (an OCR or bookmarks transaction) was
found; this version doesn't carry those out yet, so it is kept as it is and nothing was
changed": this version doesn't act on such records (they come from a newer or unfinished
myLibrary), so it keeps them and moves no file. Don't delete records in `.myLibrary/operations/`
or overwrite PDFs; keep a copy of the whole library folder and report the message. OCR and
bookmarks still replace PDFs the way they did before.

如果文档信息有误（作者、年份、标题），用 [4.4](#44-从终端添加--adding-from-the-terminal) 中的 `--author/--year/--title` 重新运行；书库页面上还没有修改信息的界面。
If a document's details are wrong (author, year, title), rerun with `--author/--year/--title`
as in [4.4](#44-从终端添加--adding-from-the-terminal); there's no page for editing details yet.

### 4.10 静态页面 / The static page

```powershell
uv run scripts/library_page.py   # 写出 library.html / writes library.html
```

`library.html` 是书库页面的只读静态副本（没有按钮），不需要服务器即可打开。只在本地，不进 Git。`add_book.py` 也会重建它。
`library.html` is a static, read-only copy of the library page (no buttons) that opens without
the server. It's local only (not in git). `add_book.py` rebuilds it too.

---

## 5. 阅读器 / The reader

文档在 **PDF.js**（Mozilla 的 PDF 阅读器，就是 Firefox 内置的那个）中打开，由本地服务器提供。myLibrary 在它上面加了查词、标注保存、阅读进度和笔记面板。
Documents open in **PDF.js** (Mozilla's PDF viewer, the one inside Firefox), served by the
local server. myLibrary adds lookup, saving marks, reading progress and the notes panel on top.

<!-- 截图建议 / Screenshot suggestion: docs/images/reader-with-notes.png — a book open in the reader with the lookup popup and the notes panel in Split mode. -->

### 5.1 打开和浏览 / Opening and navigating

从书库页面打开：**Continue · p. N**、**Start reading**、章节的 **Read** 或 **PDF**（见 [3.3](#33-卡片上的按钮--on-each-card)）。PDF.js 的工具栏照常使用：
Open from the library page: **Continue · p. N**, **Start reading**, a chapter's **Read**, or
**PDF** (see [3.3](#33-卡片上的按钮--on-each-card)). PDF.js's toolbar works as usual:

| 功能 Feature | 怎么用 How |
|---|---|
| 翻页 Pages | 页码框、上一页/下一页、滚动。The page box, previous/next, scrolling. |
| 缩放 Zoom | 工具栏的缩放菜单和 +/−。The toolbar's zoom menu and +/−. |
| 文档内搜索 Search in the document | Ctrl+F（即使光标在笔记面板中也搜索 PDF）。Ctrl+F (searches the PDF even from the notes panel). |
| 目录与缩略图 Outline and thumbnails | 工具栏左侧的侧边栏按钮。The sidebar button at the left of the toolbar. |
| 章节 Chapters | 用 PDF 的目录（书签），或从书库页面打开某一章。没有书签的书可以用 `add_bookmarks.py` 添加（[4.7](#47-书签--bookmarks)）。Use the PDF's outline, or open a chapter from the library page. Books without bookmarks can get them with `add_bookmarks.py` ([4.7](#47-书签--bookmarks)). |

不经过书库页面打开的 PDF（例如直接打开文件）没有 myLibrary 的功能。
A PDF opened some other way (e.g. the file directly) has none of myLibrary's features.

### 5.2 继续阅读 / Resume reading

**位置自动保存。** 翻到新页面约 2 秒后，以及关闭或隐藏标签页时，位置写入这本书笔记 README 的 "Reading progress" 下：
**Your place is saved automatically.** About 2 seconds after you turn to a page, and when you
close or hide the tab, it's written to the book's notes README under "Reading progress":

```
Last read: page 41 (Ch 2: Design Forms), 2026-11-05
```

只是打开一章查点东西不会移动你的位置：只有翻页才会。因为它在笔记里，所以也随笔记一起备份。
Opening a chapter just to look something up doesn't move your place; only turning pages does.
Because it's in your notes, it's backed up with them.

### 5.3 搜索结果的预览标签页 / Preview tabs from search results

在查词弹窗的 **📚 在我的书中** (In my books) 中点击一个结果，会在**新标签页**中打开那一页，并用查找栏高亮这个词。这是**预览**：左下角显示 **预览：不计入阅读进度** (Preview: not counted as reading)，不保存位置也不计阅读时间。点击 **开始阅读** (Start reading) 后才开始记录。
Clicking a result under **📚 在我的书中** (In my books) in the lookup popup opens that page in a
**new tab**, with the term highlighted by the find bar. It's a **preview**: bottom left it says
**预览：不计入阅读进度** (Preview: not counted as reading), and neither your place nor reading
time is recorded. **开始阅读** (Start reading) starts recording.

### 5.4 标注 / Annotations

阅读器右上角 PDF.js 的工具（高亮、文字、画笔、图片）直接在**书本身**上做标注。myLibrary 加了：
PDF.js's tools at the top right of the reader (highlight, text, draw, image) mark **the book
itself**. myLibrary adds:

| 控件 Control | 作用 What it does |
|---|---|
| **撤销** (Undo) / **重做** (Redo) | 工具栏按钮，Ctrl+Z / Ctrl+Y（或 Ctrl+Shift+Z）。在笔记面板和文本框中不起作用。Toolbar buttons, Ctrl+Z / Ctrl+Y (or Ctrl+Shift+Z). They don't act in the notes panel or in text fields. |
| 点击一个高亮 Click a highlight | 选中它（打开高亮工具）。Delete 或 🗑 删除它。Selects it (turning on the highlight tool). Delete or 🗑 removes it. |
| Esc | 没有选中标注时退出工具。Leaves the tool when no mark is selected. |

**保存标注 / Saving marks.**

- 停止标注约 1 秒后，**书库中的 PDF 被保存**（整个文件），带上你的标注。右下角依次显示 **标注未保存** (Marks not saved yet，带 **立即保存** Save now)、**正在保存标注…** (Saving your marks…)、**标注已保存** (Marks saved)。
  About 1 second after you stop marking, **the PDF in your library is saved** (the whole file)
  with your marks. Bottom right shows **标注未保存** (Marks not saved yet, with **立即保存**
  Save now), **正在保存标注…** (Saving your marks…), then **标注已保存** (Marks saved).
- 标注写在 PDF 里，所以在任何 PDF 阅读器中都能看到。
  The marks are in the PDF, so any PDF reader shows them.
- 第一次标注前的 PDF **只保存一次**到 `archive/before-marks/`。
  The PDF as it was before your first mark is kept **once** in `archive/before-marks/`.
- 保存失败显示 **标注没保存** (Marks not saved) 和 **重试** (Retry)；3 秒后自动重试，最多 3 次。
  A failed save shows **标注没保存** (Marks not saved) with **重试** (Retry); it retries by itself
  after 3 s, up to 3 times.
- 在其他程序（例如 Acrobat）中打开着的 PDF 无法替换：先关闭它。
  A PDF open in another program (e.g. Acrobat) can't be replaced: close it there first.
- 有未保存的标注时，关闭、刷新或离开标签页会先询问。
  With unsaved marks, closing, reloading or leaving the tab asks first.

**标注冲突 / Marks conflict.** 标注只会保存到你正在看的那个 PDF 版本上。如果这个标签页打开后 PDF 在别处被改了（另一个标签页保存了标注，或 OCR），**不会覆盖它**：
Marks are saved only onto the version of the PDF you're looking at. If the PDF changed
elsewhere since this tab opened it (marks saved from another tab, or OCR), **nothing is written
over it**:

1. 状态显示 **标注冲突** (Marks conflict)，你的带标注 PDF 另存在 `archive/marks-conflicts/`，显示路径和 **复制路径** (Copy path)。
   The status says **标注冲突** (Marks conflict), and your marked PDF is kept in
   `archive/marks-conflicts/`; its path is shown with **复制路径** (Copy path).
2. **重新载入** (Reload) 显示当前的 PDF，可以重新标注。如果之后又标注了，先点 **再存一份副本** (Keep another copy)。
   **重新载入** (Reload) shows the current PDF, to mark again. If you marked more since, first
   click **再存一份副本** (Keep another copy).
3. 两个 PDF 的标注不会自动合并。冲突后不再自动保存。
   Marks from two PDFs aren't merged automatically. After a conflict, nothing is saved
   automatically.

> **注意 Caution**：在任务管理器中结束浏览器、浏览器崩溃或断电时，最后一秒内未保存的标注会丢失。
> Ending the browser in Task Manager, a crash or a power cut can lose marks made in the last
> second before they were saved.

---

## 6. 查词与学术阅读 / Looking up words and terms

### 6.1 查词方式 / Ways to look something up

| 你的操作 You do | 结果 What happens |
|---|---|
| **双击一个单词** Double-click a word | 弹窗显示它的意思。A popup opens with its meaning. |
| **拖选 1–6 个词**（最多 60 个字符，例如 *veiling glare*） Drag over 1–6 words (up to 60 characters) | 直接查询，与双击相同。Looked up at once, like a double-click. |
| **拖选更长的段落** Drag over a longer passage | 出现 **翻译** (Translate) 按钮，打开 Bing 翻译（在线）。A **翻译** (Translate) button appears; it opens Bing Translator (online). |
| **修改弹窗顶部的词**并按 **Enter** Edit the word at the top of the popup and press Enter | 查询你输入的内容。Looks up what you typed. |
| **Esc**、点击弹窗外或滚动页面 Esc, a click outside, or scrolling the page | 关闭弹窗。Closes the popup. |

拖选从单词中间开始或结束时，会扩展到整个单词（"eiling gla" → *veiling glare*），页面上的高亮显示实际查询的内容。**扫描版**中隐形的 OCR 文字可能与印刷字母略有偏移，或者 OCR 认错了字母：这时在弹窗顶部改正单词再按 Enter。
If a drag starts or ends inside a word, the whole word is taken ("eiling gla" → *veiling
glare*), and the highlight shows what was looked up. In **scanned books** the invisible OCR text
can sit slightly off the printed letters, or the OCR may have misread a letter: fix the word at
the top of the popup and press Enter.

> 限制 Limitation：行尾断开的单词（"aber-"）和词典里没有的连字符复合词（"point-spread"）查不到。
> Words split across lines ("aber-") and unknown hyphenated compounds ("point-spread") aren't
> found.

### 6.2 弹窗内容 / What the popup shows

1. **单词**、音标和 🔊（用浏览器自带的语音朗读）。
   **The word**, its phonetics and 🔊 (read aloud by the browser's built-in speech).
2. **词形还原 Base form**：复数和动词变形会还原（*aberrations* → *aberration*，*matrices* → *matrix*），并显示这一步。
   Plurals and verb forms are reduced (*aberrations* → *aberration*, *matrices* → *matrix*), and
   that step is shown.
3. **术语表释义**，排在最前，每条带术语表标签（例如 *光学 Optics*）：中文术语、简短定义，必要时提醒日常含义。例如在光学中 *stop* → 光阑 (aperture stop)，不是 停止 (to stop)。几个术语表都有时，每个学科的意思都显示。也会找到周围更长的术语：在 "the exit pupil" 中双击 *pupil*，同时显示 出瞳 (exit pupil) 和 光瞳 (pupil)。选择较长时，列出其中包含的术语。
   **Glossary meanings**, first, each tagged with its glossary's label (e.g. *光学 Optics*): the
   Chinese term, a short definition and, where needed, a warning about the everyday meaning. In
   optics, *stop* → 光阑 (aperture stop), not 停止 (to stop). If several glossaries have the term,
   you see each. Longer terms around the word are found too: double-clicking *pupil* in "the
   exit pupil" shows 出瞳 (exit pupil) as well as 光瞳 (pupil). For a longer selection, the
   glossary terms inside it are listed.
4. **词典释义**，来自 ECDICT（开源英汉词典，离线）。词典里没有的短语，逐词列出意思。
   **Dictionary meaning** from ECDICT (an open-source English–Chinese dictionary, offline). For
   a phrase it doesn't know, each word's meaning is listed.
5. **深入了解 Learn more**（见 [6.3](#63-深入了解--learn-more)）。
6. **＋ 加入术语表** (Add to glossary)：这个词或短语还不在术语表中时显示（见 [6.4](#64-加入术语表--add-to-glossary)）。
   Shown when the word or phrase isn't in a glossary yet (see
   [6.4](#64-加入术语表--add-to-glossary)).
7. **加入生词本** (Save word)，多词时还有 **整句翻译** (Translate (Bing))。
   **加入生词本** (Save word), and for several words **整句翻译** (Translate (Bing)).

### 6.3 深入了解 / Learn more

每个术语下面 / Under each term:

| 链接 Link | 作用 What it does |
|---|---|
| **📚 在我的书中** (In my books) | 你所有的书中讨论这个术语最多的页面，带一小段上下文（当前这本书排在最前；每本书最多 2 页，共 8 条）。点击在新标签页中预览那一页（[5.3](#53-搜索结果的预览标签页--preview-tabs-from-search-results)）。常常是真正理解一个术语的最好方法：看两三位作者如何解释它。The pages of all your books that discuss the term most, with a snippet (the current book first; up to 2 pages per book, 8 in all). Click one to preview that page in a new tab ([5.3](#53-搜索结果的预览标签页--preview-tabs-from-search-results)). Often the best way to really understand a term: see how two or three authors explain it. |
| **📝 主题笔记** (Topic note) | 打开或新建这个术语的主题笔记（[8.2](#82-主题笔记--topic-notes)）。Opens or starts your topic note on this term ([8.2](#82-主题笔记--topic-notes)). |
| **Wikipedia** | 英文维基百科搜索（在线）。English Wikipedia search (online). |
| **维基百科** (Chinese Wikipedia)、**百度百科** (Baidu Baike) | 只在术语表条目下显示，搜索中文术语（在线）。Shown under glossary entries only; they search the Chinese term (online). |

### 6.4 加入术语表 / Add to glossary

1. 在弹窗中点击 **＋ 加入术语表** (Add to glossary)。
   Click **＋ 加入术语表** (Add to glossary) in the popup.
2. 参考书中的解释后，填写**中文术语**（必填）和可选的**定义**（用自己的话）。
   After reading how your books explain it, type the **Chinese term** (required) and,
   optionally, a **definition** in your own words.
3. 有多个术语表时选择一个。点击 **保存** (Save)。
   If you have several glossaries, choose one. Click **保存** (Save).

默认加入 `glossaries.toml` 中的 `default` 术语表，没有则是按字母顺序的第一个；一个术语表都没有时创建 `glossaries/my-terms.csv`。已存在的术语会被拒绝。保存后弹窗会重新查询。
Terms go to the `default` glossary in `glossaries.toml`, else the first alphabetically; with no
glossary at all, `glossaries/my-terms.csv` is created. A term that's already there is refused.
After saving, the popup looks the word up again.

### 6.5 生词本 / Vocabulary

**加入生词本** (Save word) 在 `notes/<book>/vocabulary.md` 中加一行：
**加入生词本** (Save word) adds a row to `notes/<book>/vocabulary.md`:

```
| Word | Phonetic | 中文 Chinese | Page | Added |
|---|---|---|---|---|
| vignetting |  | 渐晕 | 16 | 2026-11-05 |
```

（渐晕 是 *vignetting* 的中文。）中文列优先取术语表的释义，否则取词典的前两条。每本书中每个词只保存一次（已存在时显示 **已在生词本中** Already saved）。生词用于复习卡片（[10.2](#102-复习生词--review-words)）。
(渐晕 is Chinese for *vignetting*.) The Chinese column takes the glossary meaning if there is
one, else the dictionary's first two lines. Each word is saved once per book (otherwise
**已在生词本中** Already saved). Saved words feed the review cards
([10.2](#102-复习生词--review-words)).

> 限制 Limitation：新行加在文件末尾；如果你在表格下面写了文字，新行会在表格外面。
> New rows are added at the end of the file; if you wrote text below the table, they land
> outside it.

### 6.6 在终端中查词 / Lookup from the terminal

```powershell
uv run scripts/reader.py entrance pupil      # 术语表 + 词典 / glossary + dictionary meaning
uv run scripts/book_search.py vignetting     # 你的书中哪里讨论它 / where your books discuss it
```

---

## 7. 术语表 / Glossaries

通用词典给出日常含义，而学科赋予词语特殊含义。术语表解决这个问题：`glossaries/` 中每个学科一个 CSV，**全部都会使用**。
A general dictionary gives everyday meanings; a subject gives words special ones. Glossaries fix
that: one CSV per subject in `glossaries/`, and **all of them are used**.

```
term,zh,note,definition
vignetting,渐晕,,轴外光束的一部分被孔径光阑以外的通光口径挡住，使视场边缘照度下降；...
```

（英文：*vignetting*，渐晕；"part of an off-axis beam is blocked by apertures other than the
aperture stop, so the edge of the field gets darker; ..."）

| 列 Column | 含义 Meaning |
|---|---|
| `term` | 英文术语，单数（*entrance pupil*，不是 *entrance pupils*）。English term, singular. |
| `zh` | 中文术语（必填）。Chinese term (required). |
| `note` | 可选：缩写或提醒（例如 *PSF*，或 *不是"学生"*："not 'school pupil'"）。Optional: abbreviation or a warning. |
| `definition` | 可选：简短定义。Optional: a short definition. |

`glossaries/glossaries.toml`（可选）设置每个术语表在弹窗中的标签、新术语加到哪里，并可以停用一个术语表而不删除它：
`glossaries/glossaries.toml` (optional) sets each glossary's label in the popup, which one new
terms go to, and lets you switch one off without deleting it:

```toml
default = "optics"          # ＋ 加入术语表 (Add to glossary) 加到这里 / where new terms go (else the first alphabetically)

[optics]
label = "光学 Optics"       # 弹窗中的标签（否则用文件名）/ the tag in the popup (else the file name)

[biology]
label = "生物 Biology"
# enabled = false           # 停用这个术语表 / stop using this glossary
```

**排序 / Order.** 与这本书的书架、学科或领域相符的术语表排在前面：读一本光学设计的书时，`optics` 术语表的释义先列出。
Glossaries matching the book's shelves, subject or field come first: reading a book on optical
design, the `optics` glossary's meanings are listed first.

**编辑 / Editing.** 最方便的是从弹窗添加（[6.4](#64-加入术语表--add-to-glossary)）。也可以在 VS Code 或 Excel 中编辑 CSV（保存为 UTF-8）。下次查词时生效，不用重启。
Easiest from the popup ([6.4](#64-加入术语表--add-to-glossary)). Or edit the CSV in VS Code or
Excel (save as UTF-8). Changes show at the next lookup; no restart needed.

**示例光学术语表**（`library/glossaries/optics.csv`，约 300 条：近轴光学、像差、像质、设计与公差、杂散光、镀膜、激光、光机）展示了一个好的术语表的样子。定义是简短的概括；如果与你的书不一致，以书为准并改正那一行。
**The example optics glossary** (`library/glossaries/optics.csv`, about 300 terms: paraxial
optics, aberrations, image quality, design and tolerancing, stray light, coatings, lasers,
optomechanics) shows what a good glossary looks like. Its definitions are short summaries; if
one disagrees with your books, trust the book and correct the row.

---

## 8. 搜索与发现 / Search and discovery

### 8.1 全文搜索 / Full-text search of your books

服务器启动时在后台为所有有文字层的 PDF 建立全文索引（书库的 `.cache/books.db`），新增或修改的书会重新索引。在阅读器中通过 **📚 在我的书中** (In my books) 使用（[6.3](#63-深入了解--learn-more)），或在终端中：
When the server starts, it builds a full-text index of every PDF with a text layer, in the
background (the library's `.cache/books.db`); new or changed books are re-indexed. Use it from
the reader with **📚 在我的书中** (In my books) ([6.3](#63-深入了解--learn-more)), or from the
terminal:

```powershell
uv run scripts/book_search.py vignetting   # 搜索 / search
uv run scripts/book_search.py --status     # 每个文档的索引状态 / each document's index status
```

结果按相关性排序（精确短语匹配）。扫描版要先 OCR 才能被搜索。书库页面的搜索框搜索的是书目信息和章节标题，不是全文。
Results are ranked by relevance (exact phrase match). A scan needs OCR before it can be
searched. The library page's search box searches the details and chapter titles, not the full
text.

### 8.2 主题笔记 / Topic notes

章节笔记跟着一本书；**主题笔记**跟着一个概念，横跨你所有的书，例如 `aberrations.md` 汇总 Kingslake、Fischer 和 Geary 的说法。
Chapter notes follow one book; a **topic note** follows one idea across all your books, e.g.
`aberrations.md` combining what Kingslake, Fischer and Geary say.

1. 在查词弹窗中点击 **📝 主题笔记** (Topic note)。
   Click **📝 主题笔记** (Topic note) in the lookup popup.
2. 第一次会创建 `notes/topics/<term>.md`，包含标题（*In my own words*、*Where my books explain it*、*Related terms*）和你的书中讨论这个术语最多的页面列表（只有书名和页码，没有书中原文）。已存在的文件从不覆盖。
   The first time, it creates `notes/topics/<term>.md` with headings (*In my own words*, *Where
   my books explain it*, *Related terms*) and a list of the pages in your books that discuss
   the term most (book and page only, never book text). An existing file is never overwritten.
3. 笔记在你的外部编辑器中打开（[12](#12-设置--settings)）。主题笔记目前不在阅读器的笔记面板中显示。
   The note opens in your outside editor ([12](#12-设置--settings)). Topic notes aren't shown in
   the reader's notes panel yet.

### 8.3 在线查找 / Find online

**🔎 Find online** 在网上查找书、论文和学位论文。输入任何内容：
**🔎 Find online** searches the internet for books, papers and theses. Type anything:

| 输入 You type | 搜索 Searched on |
|---|---|
| **DOI**（例如 `10.1364/AO.58.000001`） | Crossref / DataCite，以及 OpenAlex（免费副本 free copy） |
| **arXiv 编号** arXiv number | arXiv |
| **ISBN** | Open Library |
| 标题、作者或主题 Title, author or topic | OpenAlex 作品搜索、匹配的作者被引最多的作品（名字中每个词都匹配时）、Open Library 的书。OpenAlex works search, the matching author's most cited works (when every word is in the name), and Open Library books. |

每个结果显示作者、年份、期刊或大学、被引次数、**✓ In your library**（已在书库中）、**DOI** 链接，以及有合法开放获取副本时的 **Free to read**。
Each result shows the authors, year, journal or university, how often it's cited,
**✓ In your library** if you have it already, a **DOI** link and **Free to read** when there's a
legal open-access copy.

**＋ Add to library** 只在免费副本是 PDF、且书库中还没有时出现：它下载 PDF，像上传一样添加（识别、命名、归档）。链接返回的是网页而不是 PDF 时会拒绝，并提示你打开链接、手动下载 PDF 后拖到页面上；从不抓取网页，也从不使用影子图书馆。
**＋ Add to library** appears only when the free copy is a PDF and the work isn't in your
library yet: it downloads the PDF and adds it like an upload (recognised, named, filed). A link
that gives a web page instead of a PDF is refused, with a message to open it, download the PDF
there and drag it onto the page; web pages are never scraped, and shadow libraries are never
used.

**Also search on:** 同样的词一键搜索 Google Scholar、Semantic Scholar、百度学术 (Baidu Scholar)、知网 (CNKI)、arXiv、Google Books、Open Library 和 WorldCat。
The same words on Google Scholar, Semantic Scholar, 百度学术 (Baidu Scholar), 知网 (CNKI),
arXiv, Google Books, Open Library and WorldCat, in one click.

> 限制 Limitation：没有中文目录（Find online 搜不到中文图书目录）。
> There's no Chinese catalogue in Find online.

### 8.4 OpenAlex 与密钥 / OpenAlex and its key

学科分类和 🔎 Find online 使用 [OpenAlex](https://openalex.org)。没有密钥时，你网络上的所有人共享一个很小的每日额度（一次添加很多条目可能用完，学科会在以后的 ⟳ Refresh 中再查）。在 [openalex.org/settings/api-key](https://openalex.org/settings/api-key) 免费申请自己的密钥，填入 **⚙ Settings → OpenAlex key**：保存时会检查，只保存在你的设置文件中，从不放进书库，只发送给 api.openalex.org。
Subjects and 🔎 Find online use [OpenAlex](https://openalex.org). Without a key, everyone on your
network shares a small daily budget (adding many items at once can use it up; subjects are then
looked up on a later ⟳ Refresh). Get your own free key at
[openalex.org/settings/api-key](https://openalex.org/settings/api-key) and put it into
**⚙ Settings → OpenAlex key**: it's checked when you save, stays in your settings file (never in
the library) and is sent only to api.openalex.org.

---

## 9. 笔记 / Notes

### 9.1 笔记文件 / Note files

每个文档的笔记在 `notes/<name>/` 中，都是普通的 Markdown 文件：
Each document's notes are in `notes/<name>/`, all plain Markdown files:

| 文件 File | 内容 Contents |
|---|---|
| `README.md` | 文档信息、章节清单（勾选）、"Last read" 行。Details, the chapter checklist (ticks), the "Last read" line. |
| `chNN-<chapter>.md` | 每章一个：各节的标题，加上 *Key ideas*、*Equations*、*Questions*、*Check it in Python*。One per chapter: section headings, plus *Key ideas*, *Equations*, *Questions*, *Check it in Python*. |
| `notes.md` | 论文的笔记（代替章节笔记）。A paper's notes (instead of chapter notes). |
| `vocabulary.md` | 阅读时保存的生词。Words you saved while reading. |

章节模板只有标题。请**用自己的话**写笔记，不要粘贴书中原文（有版权，而且改写才是学习）。
The chapter templates hold headings only. Write the notes **in your own words**; don't paste text
from the books (they're copyrighted, and rewriting is how you learn).

### 9.2 笔记面板 / The notes panel

在阅读器中，文档的笔记显示在 PDF 旁边。
In the reader, the document's notes open beside the PDF.

| 控件 Control | 作用 What it does |
|---|---|
| **笔记** (Notes) 工具栏按钮，或 **Alt+N** | 显示或隐藏面板（任何键盘布局和输入法下都可用）。Show or hide the panel (works with any keyboard layout or IME). |
| 笔记菜单 Note menu | 选择笔记：**本书** (This document)、**章节** (Chapters)、**其他** (Other notes)。Choose a note. |
| **源码** (Source) / **预览** (Preview) / **分屏** (Split) | 视图（[9.3](#93-源码预览和分屏--source-preview-and-split)）。The view. |
| 保存状态 Save state | 例如 **已保存** (Saved)（[9.5](#95-自动保存与状态--autosave-and-status)）。E.g. **已保存** (Saved). |
| **保存** (Save) | 立即保存（Ctrl+S）。只在有未保存内容或保存失败时可用。Save now (Ctrl+S). Enabled only with unsaved text or after a failure. |
| 🔒 / 🔓 | 只读开关（[9.6](#96-只读--read-only)）。The read-only switch. |
| ↗ | 在外部编辑器中打开这条笔记（[9.9](#99-外部编辑器--outside-editor)）。Open this note in your outside editor. |
| ✕ | 收起面板。Hide the panel. |
| 分隔线 Divider | 拖动调整宽度，或聚焦后按 ←/→；双击收起。Drag to resize, or focus it and press ←/→; double-click to hide. |

**先打开哪条笔记 / Which note opens first:** 你打开的那一页所在的章节；否则是你上次在这个文档中选的笔记；否则是 `notes.md`，然后是 `README.md`。
The chapter containing the page you opened at; else the note you last chose for this document;
else `notes.md`, then `README.md`.

**还没写的章节笔记 / Chapter notes not written yet** 在菜单中显示为 "（还没有 not written yet）"。选中后显示 **这一章还没有笔记** (No notes for this chapter yet)：直接输入即可，第一次保存时才创建文件。
show as "（还没有 not written yet）" in the menu. Choosing one shows **这一章还没有笔记** (No notes
for this chapter yet): just type; the file is created when it's first saved.

**切换笔记 / Switching notes** 时，有未保存的内容会先保存；保存失败则留在当前笔记并提示先处理。
saves unsaved text first; if that fails, the panel stays on the current note and asks you to
deal with it.

**布局 / Layout.**

| 窗口宽度 Window width | 面板 Panel |
|---|---|
| ≥ 1100 px | 在 PDF 旁边；宽度和开关状态记在这个浏览器中。Beside the PDF; its width and open state are remembered in this browser. |
| 760–1099 px | 覆盖在 PDF 上（开始时关闭）。Over the PDF (closed at first). |
| < 760 px | 占满窗口（开始时关闭）。Fills the window (closed at first). |

**在面板中的按键留在面板中** / **Keys typed in the panel stay there**：空格、PageDown、方向键等滚动笔记，而不是书。Ctrl 和 Alt 组合键照常传递，所以 Ctrl+F 仍搜索 PDF。**Esc** 回到书（覆盖或全屏布局时收起面板）。
Space, PageDown, arrows and so on scroll the note, not the book. Ctrl and Alt shortcuts pass
through, so Ctrl+F still searches the PDF. **Esc** goes back to the book (in the overlay or
full layouts it hides the panel).

写笔记从不计入阅读时间，也从不移动你的阅读位置。打开或查看笔记不写入任何文件。
Writing notes never counts as reading time and never moves your place. Opening or viewing a note
writes nothing.

<!-- 截图建议 / Screenshot suggestion: docs/images/notes-panel-split.png — the notes panel in Split view beside a PDF, with the save state visible. -->

### 9.3 源码、预览和分屏 / Source, Preview and Split

| 视图 View | 显示 Shows |
|---|---|
| **源码** (Source) | 可编辑的 Markdown 文本（默认）。The editable Markdown text (the default). |
| **预览** (Preview) | 渲染后的笔记，只读。The rendered note, read-only. |
| **分屏** (Split) | 两者同时：面板宽（≥ 720 px）时左右并排，窄时上下排列；预览跟随源码滚动，停止输入后很快更新。Both: side by side on a wide panel (≥ 720 px), one above the other on a narrow one; the preview scrolls with the source and updates shortly after you stop typing. |

**Alt+P** 在源码和预览之间切换（从分屏切到预览）。选择记在这个浏览器中。预览**只是显示**笔记：`.md` 文件保持你输入的原样，切换视图不保存任何东西。没有安装预览库时，预览显示纯文本和安装方法：`uv run scripts/reader.py --setup-preview`；源码视图照常工作。
**Alt+P** switches between Source and Preview (from Split it goes to Preview). The choice is
remembered in this browser. The preview **only shows** the note: the `.md` file stays exactly as
you typed it, and switching views saves nothing. Without the preview library, the preview shows
the plain text and how to set it up: `uv run scripts/reader.py --setup-preview`; Source works
as before.

#### 格式工具栏 / Formatting toolbar

源码和分屏视图上方有一排格式按钮。它们只是替你写 Markdown：结果和你自己输入的一样，保存在 `.md` 文件中，没有隐藏的格式。
Above the source (in Source and Split) is a row of formatting buttons. They only write the
Markdown for you: the result is what you could have typed, saved in the `.md` file, with no
hidden formatting.

| 按钮 Button | 写成 Writes |
|---|---|
| 标题 Heading（菜单 menu） | `#` … `######`；"正文 Plain text" 去掉标题。`#` to `######`; "Plain text" removes it. |
| **B** / *I* / ~~S~~ | `**粗体 bold**`（Ctrl+B）、`*斜体 italic*`（Ctrl+I）、`~~删除 struck~~` |
| • / 1. / ☑ | `- 项目 item`、`1. 项目 item`、`- [ ] 任务 task` |
| ❝ | `> 引用 quote` |
| `` ` `` / ```` ``` ```` | `` `行内代码 code` `` / 代码块 a fenced code block |
| 🔗 / 🖼 | `[文字 text](https://)`、`![描述 description](assets/image.png)`（本地图片见下方 local images below） |
| ▦ | 一个两列的小表格。A small two-column table. |
| `$` / `$$` | 行内公式 `$…$` / 独立公式 `$$…$$`（见[数学公式](#数学公式--maths) see Maths） |

- 先选中文字再点按钮，就作用于选中的文字；标题、列表和引用作用于选中的每一行。没有选中时，在光标处插入标记。
  With text selected, a button works on it; headings, lists and quotes work on every selected
  line. With nothing selected, the marks go in at the caret.
- **再点一次就取消**（表格除外）：例如选中 `**粗体**` 再点 **B**。The same button again
  **takes it off** (except the table): e.g. select `**bold**` and click **B**.
- **Ctrl+Z 一次撤销一次操作**，Ctrl+Y 重做。One **Ctrl+Z undoes one action**; Ctrl+Y redoes it.
- Ctrl+B 和 Ctrl+I 只在笔记中输入时有效；在书中，它们照旧交给 PDF.js 和浏览器。Ctrl+B and Ctrl+I work only
  while typing in the note; in the book they stay PDF.js's and the browser's.
- 只读（🔒）、载入中、有草稿或冲突的决定正在处理时，或者用输入法输入一个词还没选定时，按钮不可用。The buttons wait while
  the note is read-only (🔒) or loading, a draft or conflict choice is being made, or an IME word
  isn't chosen yet.
- 有保存冲突时，你仍然可以输入和使用格式按钮：改动属于你的版本，在你选择**保留我的版本** (Keep mine) 或**载入磁盘版本** (Use the disk version) 之前不会写入文件。
  During a save conflict you can still type and use the buttons: the changes are part of your
  version and aren't written to the file until you choose **Keep mine** or **Use the disk
  version**.
- 自动保存、草稿和冲突的处理与输入时完全一样。Autosave, drafts and conflicts work exactly as for typing.

#### 显示设置 / Display settings

**Aa**（视图按钮的右边）打开显示设置：字体（系统、衬线、等宽）、字号、行距、段距（只影响预览）和宽度（整宽、宽、中、窄：文字列居中）。**恢复默认**
(Reset) 回到原来的样子。设置只保存在这个浏览器中（不同浏览器、不同电脑各自设置），从不写入笔记或书库。
**Aa** (right of the view buttons) opens the display settings: font (system, serif,
monospace), size, line height, paragraph spacing (the preview only) and width (full, wide,
medium, narrow: a centred column). **恢复默认** (Reset) goes back to the usual look. They're kept
in this browser only (each browser and computer has its own) and never written into a note or
the library.

### 9.4 Markdown 语法 / Markdown formatting

预览使用 markdown-it 15.0.3（CommonMark 加表格和删除线）。
The preview uses markdown-it 15.0.3 (CommonMark plus tables and strikethrough).

| 写法 You write | 预览显示 Preview shows |
|---|---|
| `# 标题 Heading` … `###### ` | 标题 1–6 级，可用 `#heading` 链接跳转。Headings 1–6, reachable by `#heading` links. |
| `**粗体 bold**`、`*斜体 italic*`、`~~删除 struck~~` | 粗体、斜体、删除线。Bold, italic, strikethrough. |
| `- 项目 item`、`1. 项目 item` | 列表。Lists. |
| `> 引用 quote` | 引用块。A blockquote. |
| `` `code` `` 和 ```` ``` ```` 代码块 fences | 行内代码和代码块（窄面板中可横向滚动）。Inline and fenced code (scrolls sideways in a narrow panel). |
| `\| a \| b \|` 表格 tables | 表格（窄面板中可横向滚动）。Tables (scroll sideways in a narrow panel). |
| `---` | 分隔线。A horizontal rule. |
| `[文字 text](https://…)` | 在新标签页打开的网页链接。A web link, opened in a new tab. |
| `[Ch 2](ch02-….md)` | 在面板中打开这个文档的另一条笔记。Opens another note of this document in the panel. |
| `[p. 12](/read/<id>?page=12)` | 在新标签页中打开那个文档的那一页。Opens that document at that page in a new tab. |
| `$E = mc^2$` 或 or `\(E = mc^2\)` | 行内公式（见[下面](#数学公式--maths)）。An inline formula (see [below](#数学公式--maths)). |
| `$$…$$` 或 or `\[…\]` | 单独一行居中显示的公式。A displayed formula, centred on its own line. |

**目前不支持 / Not supported yet:**

- **外部图片**：网络地址、`data:` 和文档资源文件夹以外的图片只显示占位框，不发出请求。
  **External images**: web URLs, `data:` and images outside the document's assets folder stay
  placeholders; no request is made. Local pasted images render in Preview and Split.
- **笔记中的 HTML** 显示为文本，从不执行。其他协议的链接（`javascript:`、`data:`……）不可点击。
  **HTML in a note** is shown as text, never run. Links with other schemes (`javascript:`,
  `data:`, ...) aren't clickable.
- 单个换行不会换行（空一行开始新段落）；裸露的网址不会自动变成链接；任务列表 `- [ ]` 不显示为复选框。
  A single line break doesn't break the line (leave a blank line for a new paragraph); bare URLs
  aren't turned into links; task items `- [ ]` aren't shown as checkboxes.

#### 数学公式 / Maths

预览用 KaTeX 0.19.1 显示 LaTeX 公式（离线，随阅读器组件安装，每个文件都校验 checksum）。`.md` 文件里仍然是你写的 LaTeX 源码。
The preview typesets LaTeX with KaTeX 0.19.1 (offline, installed with the reading view, every
file checksum-verified). The `.md` file keeps the LaTeX source you wrote.

| 写法 You write | 显示 Shows |
|---|---|
| `$a^2 + b^2 = c^2$`、`\(\alpha + \beta\)` | 行内公式。An inline formula. |
| `$$ … $$`、`\[ … \]`（单独几行，或在段落中 on lines of their own, or within a paragraph） | 居中显示的公式。A displayed formula, centred. |

```markdown
$$
\begin{aligned}
f(x) &= (x+1)^2 \\
     &= x^2 + 2x + 1
\end{aligned}
$$
```

分数、根号、上下标、希腊字母、积分、求和、矩阵（`pmatrix`、`bmatrix`……）和多行公式（`aligned`、`cases`……）都可以用：KaTeX 支持的命令见 <https://katex.org/docs/supported>。
Fractions, roots, indices, Greek letters, integrals, sums, matrices (`pmatrix`, `bmatrix`, …)
and multi-line equations (`aligned`, `cases`, …) all work: KaTeX's commands are listed at
<https://katex.org/docs/supported>.

**什么不是公式 / What isn't a formula:**

- **金额**："It costs $5 and $10" 原样显示：和 TeX 一样，`$` 公式在下一个 `$` 处结束，而且只有那个 `$` 前面不是空格、后面不是数字时才算；否则第一个 `$` 就是普通的美元符号。
  **Amounts**: "It costs $5 and $10" stays as written: like TeX, a `$` formula ends at the next
  `$`, and only if that one follows a non-space and isn't followed by a digit; otherwise the
  first `$` is a plain dollar sign.
- **转义**：`\$` 是美元符号；`\\(` 显示为 `\(`。**Escapes**: `\$` is a dollar sign; `\\(` shows `\(`.
- **代码**：`` `$x$` `` 和代码块中的公式符号原样显示。**Code**: inline code and code blocks are shown as written.
- **没有闭合的** `$`、`$$`、`\(`、`\[` 显示为普通文本；`$$…$$` 块不能跨空行。
  **Unclosed** `$`, `$$`, `\(` and `\[` stay plain text; a `$$…$$` block can't cross a blank line.

**出错时 / When a formula is wrong:** 只有那个公式显示为红色标记的源码，鼠标悬停（单独显示的公式则在下方）可看到原因，例如 "公式错误 Formula error: KaTeX parse error: Expected '}'…"；笔记的其余部分照常显示。
Only that formula shows its source, marked in red, with the reason on hover (below it for a
displayed one), e.g. "公式错误 Formula error: KaTeX parse error: Expected '}'…"; the rest of the
note shows as usual.

**安全和限制 / Safety and limits:** 公式不能加链接、图片、样式或 HTML（KaTeX `trust: false`）：`\href`、`\url`、`\includegraphics`、`\htmlClass` 等显示为红色文字，不会被执行或加载。一个公式最多 10,000 个字符、100 层 `{…}` 嵌套，宏展开最多 500 次（`\def` 循环会停止），尺寸最大 20 em；超出时只这个公式显示错误。
Formulas can't add links, images, styles or HTML (KaTeX `trust: false`): `\href`, `\url`,
`\includegraphics`, `\htmlClass` and the like show as red text and are never run or loaded. A
formula may have at most 10,000 characters and 100 levels of `{…}`, 500 macro expansions (a
`\def` loop stops) and sizes up to 20 em; beyond that, only that formula shows an error.

**没有 KaTeX 时 / Without KaTeX:** 公式库没有安装、缺少文件或没有通过校验时，预览按原文显示公式，并在上方说明原因和安装方法：`uv run scripts/reader.py --setup-maths`；编辑和保存照常。
If the maths library isn't installed, is missing a file or fails its check, the preview shows
the formulas as written and says why at the top, with how to set it up:
`uv run scripts/reader.py --setup-maths`; editing and saving work as always.

### 9.5 自动保存与状态 / Autosave and status

停止输入 **1.5 秒**后自动保存，或在笔记中按 **Ctrl+S** / 点击 **保存** (Save) 立即保存。（在书中，Ctrl+S 是 PDF.js 的"保存 PDF"。）
Notes are saved **1.5 seconds** after you stop typing, or at once with **Ctrl+S** (in the note)
or **保存** (Save). (In the book, Ctrl+S is PDF.js's "save the PDF".)

| 状态 Status | 意思 Meaning |
|---|---|
| **已保存** (Saved) | 文件已写入磁盘。The file is written. |
| **未保存** (Unsaved) | 有还没保存的输入。There's text not yet saved. |
| **正在保存…** (Saving…) | 正在写入。Being written. |
| **保存失败** (Save failed) | 文字仍在这里，会在 2、5、10 秒后自动重试，之后每 30 秒一次；**重试** (Retry) 立即重试。Your text is kept here and retried after 2, 5 and 10 s, then every 30 s; **重试** (Retry) tries now. |
| **服务器未连接** (Server not reachable) | 同上，服务器连不上。As above; the server can't be reached. |
| **需要重新载入** (Reload needed) | myLibrary 重启过：按 F5 重新载入标签页，你的文字保留为恢复草稿，载入后会提供恢复。myLibrary was restarted: reload the tab (F5); your text is kept as a recovery draft and offered after the reload. |
| **有冲突** (Conflict) | 见 [9.7](#97-保存冲突--save-conflicts)。See [9.7](#97-保存冲突--save-conflicts). |
| **有未保存的草稿** (Unsaved draft) | 见 [9.8](#98-恢复草稿--recovery-drafts)。See [9.8](#98-恢复草稿--recovery-drafts). |

**编辑快捷键 / Editing keys:**

| 按键 Key | 作用 What it does |
|---|---|
| Ctrl+S | 保存笔记（从不保存 PDF）。Save the note (never the PDF). |
| Ctrl+Z / Ctrl+Y | 撤销 / 重做你的输入和格式按钮的操作，每次一步（浏览器自带的撤销；PDF 标注的撤销不受影响）。Undo / redo your typing and the formatting buttons, one action at a time (the browser's own undo; the PDF marks' undo isn't affected). |
| Ctrl+B / Ctrl+I | 粗体 / 斜体（只在笔记中）。Bold / italic (in the note only). |
| Tab / Shift+Tab | 缩进 / 取消缩进（2 个空格；有选择时作用于每一行）。Indent / outdent (2 spaces; every selected line). |
| Enter | 在列表（`-`、`*`、`+`、`1.`、`- [ ]`）或引用（`>`）中继续下一项；在空项上按 Enter 结束列表。Continues a list or quote; Enter on an empty item ends it. |
| Alt+P | 源码 ↔ 预览。Source ↔ Preview. |
| Alt+N | 显示 / 隐藏面板。Show / hide the panel. |
| Esc | 回到书。Back to the book. |

保存时保留文件原有的换行符（CRLF/LF）、BOM 和末尾换行。没有变化的保存不写文件。超过 5 MB 或不是 UTF-8 的笔记不能在面板中编辑，请用外部编辑器。
Saving keeps the file's own line endings (CRLF/LF), byte-order mark and final newline. A save
that changes nothing doesn't write the file. Notes over 5 MB or not in UTF-8 can't be edited in
the panel; use your outside editor.

### 9.6 只读 / Read-only

点击 **🔒** 让笔记只读（不能输入），再点一次（显示 🔓）解锁。默认可以编辑。这个选择对这个浏览器中的所有文档都有效，并会被记住。
Click **🔒** to make notes read-only (no typing); click again (🔓) to unlock. Notes are editable
by default. The choice applies to every document in this browser and is remembered.

### 9.7 保存冲突 / Save conflicts

每次保存都带着它所基于的版本。如果笔记在别处被修改了（VS Code、另一个标签页），服务器**拒绝覆盖**。面板每 5 秒检查一次打开的笔记，切回窗口时也会检查；同一浏览器中的其他标签页会立即被通知。
Every save names the version it was based on. If the note was changed elsewhere (VS Code,
another tab), the server **refuses to overwrite it**. The panel checks the open note every
5 seconds and when you come back to the window; other tabs in the same browser are told at once.

- **没有未保存的内容**：直接显示新版本（**已从磁盘更新** Updated from disk）。
  **Nothing unsaved**: the newer version simply appears (**已从磁盘更新** Updated from disk).
- **有未保存的内容**：显示 **有冲突** (Conflict)，你来选择：
  **Unsaved text**: it shows **有冲突** (Conflict), and you choose:

| 选项 Option | 结果 Result |
|---|---|
| **保留我的版本** (Keep mine) | 磁盘上的版本先复制到 `archive/notes-conflicts/…/<name>.<时间 time>.md`，然后写入你的版本。The disk version is first copied to `archive/notes-conflicts/…/<name>.<time>.md`, then yours is written. |
| **载入磁盘版本** (Use the disk version) | 你的版本先保存为 `archive/notes-conflicts/…/<name>.<时间 time>.mine.md`，然后载入磁盘版本。Yours is first saved as `….mine.md` there, then the disk version is loaded. |
| **对比** (Compare) | 显示磁盘上的版本（只读），与你的文字对照。Shows the disk version (read-only) next to your text. |

两种选择都会先保存另一份，所以都不会丢失内容。
Both choices keep a copy of the other version first, so neither loses text.

### 9.8 恢复草稿 / Recovery drafts

从你开始输入到服务器确认保存之前，未保存的文字会作为**恢复草稿**保存在浏览器中。再次打开这条笔记时，如果草稿与文件不同，会提供：**恢复** (Restore)、**丢弃** (Discard) 或 **对比** (Compare)。选择之前不会自动保存。
From your first keystroke until the server confirms the save, unsaved text is kept in the browser
as a **recovery draft**. When you open the note again and a draft differs from the file, you're
offered **恢复** (Restore), **丢弃** (Discard) or **对比** (Compare). Nothing is autosaved until you
choose.

- 关闭或刷新有未保存内容的标签页会先询问。
  Closing or reloading a tab with unsaved text asks first.
- 草稿是这台电脑上浏览器配置文件中的纯文本，保存到笔记保存为止，30 天后删除。能使用你的 Windows 账户和浏览器的人可以读到它们（就像读到你的笔记一样）。
  Drafts are plain text in this browser's profile on this PC, kept until the note is saved, and
  deleted after 30 days. Anyone using your Windows account and browser could read them, as they
  could your notes.
- 草稿属于服务器所在的地址：换了端口启动，myLibrary 看不到旧的草稿。
  Drafts belong to the server's address: started on another port, myLibrary doesn't see the old
  drafts.
- 如果浏览器无法保存草稿，面板会警告：此时浏览器崩溃会丢失未保存的文字。
  If the browser can't store drafts, the panel warns you: a browser crash would then lose unsaved
  text.

### 9.9 外部编辑器 / Outside editor

**↗** 在你的编辑器中打开当前笔记（VS Code，或 ⚙ Settings 中选择的程序），书库页面上的 **Notes** 打开笔记的 README。还没创建的笔记不能用 ↗ 打开。
**↗** opens the current note in your editor (VS Code, or what you chose in ⚙ Settings); **Notes**
on the library page opens the notes' README. A note that doesn't exist yet can't be opened
with ↗.

**Read** 和 **Continue** 不再同时在编辑器中打开笔记：它们已经在面板中，两个编辑器同时编辑一条笔记正是冲突的来源。（阅读器不可用时，笔记仍在编辑器中打开。）同时使用两者时，面板会处理冲突（[9.7](#97-保存冲突--save-conflicts)）；而 VS Code 在保存时也会提示文件已被修改，由你选择。
**Read** and **Continue** no longer also open the notes in your editor: they're in the panel, and
two editors on one note is how conflicts start. (Without the reading view, the notes still open
in the editor.) If you do use both, the panel handles conflicts
([9.7](#97-保存冲突--save-conflicts)); VS Code, when it saves, reports that the file is newer and
lets you choose.

> **注意 Caution**：在 VS Code 中打开着的笔记，如果 myLibrary 修改了它（例如勾选章节、更新 "Last read"），VS Code 中未保存的编辑再保存时可能覆盖这些修改。保存前看清 VS Code 的提示。
> If a note is open in VS Code with unsaved edits and myLibrary changes it (ticking a chapter,
> updating "Last read"), saving in VS Code can write over that change. Read VS Code's prompt
> before saving.

### 9.10 图片与公式识别，以及后续功能 / Images, formula recognition and later features

**粘贴图片（M5d）/ Paste images:** 在可编辑的文档笔记中按 Ctrl+V。支持 PNG、JPEG、WebP，每张最多 10 MiB、
4000 万像素、每边 16,384 像素，一次最多 10 张，不支持动画。图片保存在该文档笔记的 `assets/` 中；插入相对 Markdown
链接，通过正常的自动保存保存笔记。预览和分屏显示本地图片；撤销链接不会删除图片。主题笔记暂不支持图片。
Press Ctrl+V in an editable document note. PNG, JPEG and WebP are accepted, up to 10 MiB,
40 million pixels and 16,384 pixels per side, ten images per paste; animations are refused.
Images stay in the document notes' `assets/` folder. A relative Markdown link is inserted as
one undoable edit and saved by normal autosave. Preview and Split display it. Undo removes
the link, never the saved image. Topic notes do not support image uploads.
图片的原子保存需要支持硬链接的文件系统（如 NTFS）；不支持时明确报错，不改用不完整的写入方式。
Atomic image storage requires a filesystem with hard-link support, such as NTFS;
unsupported storage is refused explicitly.

上传期间切换或修改笔记时，不自动插入到错误的位置；提示已保存的链接，点 **Insert here** 才插入。图片不会因为
保存失败、冲突或撤销而被删除。把整个书库一起移动，或用文件夹备份恢复，图片链接仍可使用。
If the note changes during upload, the saved link is offered for explicit **Insert here**
instead of inserted automatically. Failed saves, conflicts and Undo retain the image. Move
the whole library or restore its folder backup to keep relative links working.

**图片与备份 / Images and backups:**
1. **💾 文件夹备份（本地 zip）包含笔记图片。** 💾 The folder backup (a local zip) includes note images.
2. **☁ 自动 Git 备份目前暂停**（见 [11.4](#114-备份与恢复--backup-and-restore)），不会提交或推送任何内容。
   ☁ The automatic Git backup is paused for now (see 11.4): it commits and pushes nothing.
3. **只从 Git 恢复时，笔记里的图片链接会缺失**（显示"图片无法显示"）：个人笔记图片不应发布到 Git。
   Restoring from Git alone leaves the notes' image links missing (shown as "Image can't be
   shown"): personal note images aren't meant to be published to Git.
4. **要完整恢复笔记和图片，需要 💾 文件夹备份。** A complete restore of notes and images needs the
   💾 folder backup.

**识别为公式（M5e）/ Recognize as Formula:** 点击工具栏 **∑ Recognize as Formula**，粘贴公式截图；或在笔记
中按 Ctrl+Shift+V 粘贴。首次使用时明确选择下载约 120 MB 的 Pix2Text MFR 1.5 模型，文件逐一校验 SHA-256。
之后完全在本机离线识别，不需要账户、API key 或付费服务，图片不上传到云端，也不会因为识别而保存在书库中。
Click **∑ Recognize as Formula** and paste a cropped formula screenshot, or paste with
Ctrl+Shift+V in the note. The first use offers an explicit one-time download of about 120 MB
of pinned, SHA-256-verified Pix2Text MFR 1.5 weights. Afterwards recognition is entirely local
and offline, without an account, API key or paid service. Recognition sends nothing to a cloud
and does not save the screenshot in the library.

比较最多三个不同候选公式，直接编辑 LaTeX，查看实时 KaTeX 预览，选择行内或独立显示，再点 **Insert into the note**。
确认之前不修改笔记。也可以取消、重试或 **Insert as an image instead**。结果可能把 l/1/I、0/O、v/ν 等认错；
务必检查。模型评分不是准确率；界面不显示虚构的置信度。公式太复杂、模糊或识别超时应重新裁剪或手动改正。
Compare up to three distinct model hypotheses, edit the LaTeX with a live KaTeX preview,
choose inline or displayed maths, then click **Insert into the note**. Nothing changes before
confirmation. Cancel, Retry and **Insert as an image instead** are also available. Check every
result: l/1/I, 0/O and v/ν can be confused. Model scores are not accuracy; the UI invents no
confidence percentages. Crop again or correct manually if an image is blurred, complex or
times out. Handwriting and mixed text/formula pages are not reliably supported.

源码安装的命令 / Source installation commands:

```powershell
uv run scripts/formula_ocr.py --status
uv run scripts/formula_ocr.py --setup
uv run scripts/formula_ocr.py path/to/formula.png
```

模型是可选的；没有安装也能阅读、粘贴图片和编辑笔记。复用扫描 OCR 已有的 ONNX Runtime、NumPy 和 Pillow，
不额外要求 PyTorch、Transformers 或 Pix2Text Python 包。缺少运行环境时按提示修复依赖（源码安装用 `uv sync`），
不必重复下载模型。开发版模型在工具文件夹的 `.cache/formula-ocr/`，安装包中在
`%APPDATA%\myLibrary\formula-ocr\`（工具缓存，不在个人书库中；更新或重装安装包不会删除它）。
关闭 ∑ 对话框不会停止已经开始的识别：它在后台最多再运行约 30 秒，这期间新的识别会等待，可能提示"忙"。
同一时间只能有一个模型安装（网页或终端）；安装被中断（例如断电）后，下次安装、打开 ∑ 对话框或识别时，
会把旁边完整的模型副本（按固定的 SHA-256 校验）放回原处，离线即可继续使用，不必重新下载；最后一份完整副本从不被删除。
Only one model install runs at a time (from the page or the terminal). After an interrupted
install (a power cut, say), the next install, opening the ∑ dialog or a recognition puts a
whole copy of the model left beside it (checked against the pinned SHA-256) back in place, so
it works offline again with no new download; the last whole copy is never deleted.
The model is optional; reading, image pasting and editing work without it. It reuses scan
OCR's ONNX Runtime, NumPy and Pillow; no PyTorch, Transformers or Pix2Text Python package is
added. Repair missing runtime dependencies as instructed (`uv sync` for a source checkout);
do not download the model again. Development weights live in the tool's `.cache/formula-ocr/`;
the package keeps them in `%APPDATA%\myLibrary\formula-ocr\` (a tool cache, not in any
library; package updates and reinstalls leave it). Closing the ∑ dialog doesn't stop a
recognition already started: it runs on for up to about 30 s, and a new one meanwhile waits
and may say "busy". Licensing and
redistribution details: [FORMULA_OCR_LICENSES.md](FORMULA_OCR_LICENSES.md). Actual local test
status: [M5_VERIFICATION.md](M5_VERIFICATION.md); release/package acceptance is separate.

以下功能**尚未实现**，只是计划 / These are **not implemented yet**, only planned:

| 阶段 Phase | 计划 Plan |
|---|---|
| M5d / M5e | 已实现，本地验证记录见上方。Implemented; local verification linked above. |
| 以后 Later | 把截图识别成可编辑的公式或表格。Turning a screenshot into an editable equation or table. |

### 9.11 引用到笔记 / Quote to note (M6)

**已实现，本地验证，等待独立审查，尚未提交。** Implemented and verified locally; awaiting
independent review; not committed yet.

1. 在 PDF 中选中一段文字（同一页内）。选中较长的一段时，气泡中有 **引用到笔记** (Quote to note)；
   选中一两个词时，查词弹窗中也有这个按钮。也可以按 **Alt+Q**。Select a passage in the PDF (on one page).
   A longer selection's bubble has **Quote to note**; for a word or two, the lookup popup has it
   too. Or press **Alt+Q**.
2. 笔记面板中当前笔记的光标处（如果你在这条笔记中放过光标，而且之后笔记没有变化），否则在末尾，插入一个短引用和来源链接：
   A short quote and its source link go into the current note at the caret (if you placed one
   in this note and the note hasn't changed since), otherwise at the end:

   ```markdown
   > Vignetting reduces the illumination towards the edge of the field …
   > — [p. 41](http://127.0.0.1:8765/read/<document id>?page=41&ref=r…&q=Vignetting%20reduces…)
   ```

   - 可见的引用最多约 15 个词（没有空格的文字约 100 个字符），多出的部分用 “…” 表示。The visible quote is
     at most about 15 words (about 100 characters for text without spaces), then "…".
   - 完整的选区、前后文、位置和 PDF 指纹只保存在书库的 `.myLibrary/references/<文档 id>.json` 中：不进 git，
     进 💾 备份，从不写进 `notes/`。The whole selection, its context, positions and the PDF's
     fingerprint are kept only in the library's `.myLibrary/references/<document id>.json`:
     not in git, in 💾 Back up, never in `notes/`.
   - 这是普通的 Markdown：一次撤销 (Ctrl+Z) 去掉整个引用；在 VS Code 中也能读，myLibrary 运行时链接能打开那一页。
     你可以随意修改可见的引用。It is ordinary Markdown: one Undo (Ctrl+Z) removes the whole quote;
     it reads well in VS Code, and while myLibrary runs the link opens that page. You may edit
     the visible quote freely.
3. **引用此页 (Reference this page)**：笔记工具栏的 **¶↗** 按钮，或在没有文字层的页面（未 OCR 的扫描页）上不选中任何东西按
   Alt+Q：只插入一个页面链接，不编造引用文字。The **¶↗** button in the notes toolbar, or Alt+Q with
   nothing selected on a page without a text layer (a scan without OCR): a page link only, no
   invented quotation.

- 如果引用没有记录下来（服务器错误、书库的引用文件损坏），笔记中**什么都不插入**，面板显示原因和 **重试** (Retry)；重试不会重复记录。
  If the quote couldn't be recorded (a server error, a damaged references file), **nothing**
  is inserted; the panel says why and offers **Retry**, which never records it twice.
- 引用总是进入你按下按钮或 Alt+Q 那一刻的笔记，从不进入别的笔记。A quote always goes into the note
  that was open when you clicked or pressed Alt+Q, never into another one.
  - 在 PDF 一侧还在处理时换了一章：什么也不记录、不插入，面板说明原因；请重新引用。If you switch
    chapters while the PDF side is still working, nothing is recorded or inserted and the panel
    says so: quote again.
  - 记录期间换了一章或这条笔记变了：引用已记录但不插入；面板提供 **插入引用** (Insert the quote)，只对原来那条笔记有效，
    回到那条笔记再点即可。If you switch chapters or the note changes while the quote is being
    recorded, it is recorded but not inserted; the panel offers **Insert the quote**, which
    works only in the original note: go back to it and click.
  - 笔记面板关着、还没载入任何笔记时：面板打开，载入它自己会显示的那条笔记，引用插入那里；载入期间你选了别的笔记，
    或者载入失败，就什么也不插入。With the notes panel closed and no note loaded yet, the panel
    opens, loads the note it would show anyway and the quote goes there; if you choose another
    note while it loads, or loading fails, nothing is inserted.
  - 有冲突、未处理的草稿或 🔒 只读时不引用。No quote goes into a note with a conflict, an unsettled
    draft, or while it is read-only (🔒).
- 点击链接回到 PDF 中**那一段**（并标出它）是下一个里程碑 M7；现在链接打开那一页。Clicking the link back to
  **the passage** (outlined) is the next milestone, M7; for now the link opens the page.

---

### 9.12 回到原文 / Back to the passage (M7)

笔记中的来源链接（M6 写入的 [p. N](…/read/…?ref=…)）可以带你回到 PDF 中的那一段。
The source links M6 writes into a note ([p. N](…/read/…?ref=…)) take you back to that passage
in the PDF.

- **怎样跟随 / How to follow one:** 在笔记的 **预览** (Preview) 中点击链接，或在 Markdown 源文中按住 Ctrl 点击链接。
  Click the link in the note's **Preview**, or Ctrl+click it in the Markdown source.
- **同一文档 / The same document:** 阅读器就在当前标签页中移到那一段，不重新载入，不打开新标签页；那一段被黄色框标出几秒钟（只显示在屏幕上，从不写入 PDF）。
  你的笔记、光标、还没保存的文字和撤销/重做 (Undo/Redo) 都保持不变。The reader moves within this tab, without
  reloading or opening another tab; the passage is outlined in yellow for a few seconds (only on
  screen, never written into the PDF). Your note, its caret, unsaved text and Undo/Redo stay
  exactly as they were.
- **↩ 返回 (Back):** 左上角的按钮回到跟随引用之前的位置（页、滚动位置和缩放）；连续跟随几个引用时，一次回退一步。
  The button at the top left returns to where you were before following the reference (page,
  scroll position and zoom); after several references, one step at a time.
- **阅读进度 / Reading progress:** 跟随引用和返回都不会改变 "Last read"（上次读到）。想从那里继续读时，点
  **在这里继续阅读** (Continue reading here)。你在那里自己阅读的时间仍计入阅读记录。Following a reference
  and going back never change "Last read". To go on reading from there, click **Continue reading
  here**. Your own reading time there still counts in the reading log.
- **另一份文档 / Another document:** 在新标签页中以预览打开（不计入阅读进度），当前标签页和笔记不受影响。从书库页面或
  VS Code 打开的引用链接也以预览打开；点 **开始阅读** (Start reading) 从那一页开始正常阅读。Opens in a new
  tab as a preview (not counted as reading); this tab and its note are untouched. A reference
  link opened from the library page or VS Code opens as a preview too; **Start reading** reads
  normally from that page.
- **预览中可以编辑 / Editing in a preview:** 预览只是不记录阅读位置（"Last read"）和阅读时间；在预览中照常可以编辑这份文档的笔记、
  在 PDF 中做标注，它们照常保存。A preview only leaves your reading position ("Last read") and
  reading time alone; you can still edit that document's notes and mark its PDF there, and they
  are saved as usual.
- **PDF 改变了 / When the PDF changed:** 只保存了标注时，仍能准确找到。PDF 被替换后，会在整份文档中查找；只有完整查找后唯一匹配（连同前后文）
  才直接显示，并说明 PDF 已改变。有几处时列出让你选择，从不替你选择；查找没有完成时（可以点 **停止查找** (Cancel search)）
  也只列出已找到的地方或只转到那一页，并说明原因。Saved marks don't stop it finding the passage
  exactly. After a PDF was replaced, the whole document is searched; only a complete search with
  exactly one match (its context included) is shown directly, saying the PDF changed. Several
  places are listed for you to choose; one is never chosen for you. A search that didn't finish
  (**Cancel search**) also only lists what it found, or shows the page, and says why.
- **只能到页面 / Only the page:** 引用记录不在了、文件损坏、扫描页没有文字层时，转到那一页并说明原因；有链接中的开头文字时，先按它在那一页上查找。
  When the reference record is gone, the file is damaged or a scanned page has no text layer,
  the page is shown with the reason; the link's opening words are tried on that page first.
- **无效的链接 / An invalid link:** 预览中标为 "引用链接无效 (Invalid reference link)"，点击时以预览打开那一页。
  Marked "引用链接无效 (Invalid reference link)" in the preview; a click opens its page as a preview.

跟随链接不会写入任何东西（不改 PDF、笔记、引用记录或阅读进度）；书库之外的地址从不被访问。Following a link writes
nothing (no change to the PDF, notes, reference records or reading progress); no address outside
this myLibrary is contacted.

## 10. 学习与进度 / Learning and progress

### 10.1 阅读记录 / Reading log

在阅读器中打开一本书时，记录你**主动阅读**的时间（标签页可见，且最近两分钟内滚动、翻页或移动过鼠标）和看过的页面。笔记面板中的活动和预览标签页不计入。点击书库标题下的 **📈 … ›** 打开 **阅读记录** (Reading log)：
While a book is open in the reader, the time you **actively read** is counted (the tab is visible
and you scrolled, turned a page or moved in the last two minutes), along with the pages you saw.
Activity in the notes panel and preview tabs doesn't count. Click **📈 … ›** under the library's
title for **阅读记录** (Reading log):

- 连续天数（每天 5 分钟以上）、今天、本周、总计；
  the streak (days with 5+ minutes), today, this week, in all;
- 最近 26 周的日历（鼠标悬停看每天的分钟数和页数）；
  a calendar of the last 26 weeks (hover a day for its minutes and pages);
- 最近 30 天读过的书。
  the books you read in the last 30 days.

保存在 `notes/reading-log.json`，随笔记一起备份。阅读时间每分钟发送一次；浏览器崩溃或被强制关闭时，最后一分钟可能丢失。快速滚动经过的页面也会被计为看过。
It's kept in `notes/reading-log.json`, so it's backed up with your notes. Reading time is sent
every minute; after a crash or a forced close, the last minute can be lost. Pages scrolled past
quickly are counted as seen too.

### 10.2 复习生词 / Review words

**📇 Review words** 把你所有书中保存的生词做成卡片（同一个词在两本书中只算一张）。
**📇 Review words** turns the saved words of all your books into cards (the same word saved in two
books is one card).

1. 卡片显示单词和音标；🔊 或 **S** 朗读。
   A card shows the word and its phonetic; 🔊 or **S** says it.
2. **空格**（或 Enter）显示中文意思和出处（书和页码，点击打开那一页）。
   **Space** (or Enter) shows the Chinese meaning and where you met it (book and page, a link that
   opens the book there).
3. **认识** (Knew it)：**2** 或空格；**不认识** (Didn't know)：**1**。
   **认识** (Knew it): **2** or Space; **不认识** (Didn't know): **1**.

认识的词在 1、3、7、14、30、60 天后再出现；不认识的词在本轮再出现一次，明天再出现。顶部菜单可以只复习一本书的词。进度保存在 `notes/vocabulary-review.json`；生词本文件本身从不修改。
A word you knew comes back after 1, 3, 7, 14, 30, then 60 days; one you didn't comes back once
more in this round and again tomorrow. The menu at the top picks one book's words. Progress is
kept in `notes/vocabulary-review.json`; the vocabulary files themselves are never changed.

### 10.3 章节完成情况 / Chapter completion

见 [3.4](#34-进度与勾选章节--progress-and-ticking-chapters)：在书库页面 **Chapters** 中勾选读完的章节；论文用 **Mark as read**。
See [3.4](#34-进度与勾选章节--progress-and-ticking-chapters): tick finished chapters under
**Chapters** on the library page; for a paper, use **Mark as read**.

### 10.4 章节脚本 / Chapter scripts

需要开启 **⚙ Settings → Show the Python features**（从源码安装时默认开启，安装包中关闭）。
Needs **⚙ Settings → Show the Python features** (on by default when installed from source, off in
the package).

对于技术类书籍，重新计算例题是检验理解的最好方法之一。在书库页面的章节上点击 **Script**：第一次会从模板创建一个简短的 Python 脚本 `examples/<book>/chNN_<topic>.py`，并在编辑器中打开。之后 **Read** 和 **Continue** 也会打开它。
For technical books, recomputing a worked example is one of the best ways to check that you
understood it. Click **Script** next to a chapter on the library page: the first time, it creates
a short Python script `examples/<book>/chNN_<topic>.py` from a template and opens it in your
editor. After that, **Read** and **Continue** open it too.

在 `main()` 中写计算，然后用 VS Code 的 **Run** (▶) 运行，或者：
Write your calculation in `main()`, then run it with VS Code's **Run** (▶), or:

```powershell
uv run "<library>/examples/<book>/ch03_aberrations.py"   # 路径写在脚本开头 / the path is in the script's header
```

`uv sync` 为这些脚本安装 `numpy`、`scipy`、`sympy` 和 `matplotlib`（`science` 组）。思路：重新计算例题并与书中答案对比；用 `sympy` 推导公式；用 `matplotlib` 画出结果随参数的变化；用 `scipy` 拟合数据。脚本只在你需要时创建。`.py` 文件从不用系统默认程序打开（那可能会运行它）。
`uv sync` installs `numpy`, `scipy`, `sympy` and `matplotlib` (the `science` group) for these
scripts. Ideas: recompute a worked example and print it next to the book's answer; re-derive an
equation with `sympy`; plot how a result changes with a parameter (`matplotlib`); fit a model to
data with `scipy`. Scripts are created only when you ask for one. A `.py` file is never opened
with its default app (that could run it).

**你自己的代码 / Your own code (`code/`).** 在多个脚本中都有用的函数，可以移到书库的 `code/` 文件夹，按学科分组（例如 `code/optics/paraxial.py`）。章节脚本可以直接导入（`from optics.paraxial import thin_lens`）：模板把 `code/` 加到了导入路径。在 `code/tests/` 中加测试，用书中的结果检验；`uv run pytest` 会和工具的测试一起运行它们。
When a function proves useful in more than one script, move it into your library's `code/`
folder, grouped by subject (e.g. `code/optics/paraxial.py`). Chapter scripts can import it
directly (`from optics.paraxial import thin_lens`): the template puts `code/` on the import
path. Add tests in `code/tests/`, checked against results from a book; `uv run pytest` runs them
along with the tool's tests.

---

## 11. 数据存储与安全 / Your data and keeping it safe

### 11.1 文件存放在哪里 / Where things are stored

本仓库分两部分：**工具**，以及它所处理的**书库**。
There are two parts: **the tool**, and **a library** it works on.

```
myLibrary/                   工具（本仓库）/ the tool (this repository)
├── scripts/                 工具本身 / the tool itself
├── tests/                   工具的测试 / the tool's tests (tests/browser/: in Edge)
├── local.toml               这台电脑打开哪个书库，以及设置（仅本地）/ which library this computer opens, and settings (local only)
├── .cache/reader/           PDF 阅读器、词典、预览库，所有书库共用（仅本地）/ viewer, dictionary, preview library, shared (local only)
└── library/                 作者的书库，作为示例 / the author's library, as an example

<your library>/              例如 / e.g. Documents/myLibrary Library
├── library.toml             书库名称和书架标签 / its name, and your shelf labels
├── catalog.csv              每个文档一行：id、名称、标题、作者、年份…… / one row per document: id, name, title, authors, year, ...
├── retired-documents.json   已合并或移除的文档 id / ids of documents merged or removed
├── books/<name>.pdf         书（从不进 Git）/ books (never in git)
├── papers/<name>.pdf        论文 / papers
├── theses/<name>.pdf        学位论文 / theses
├── notes/<name>/            每个文档：笔记、勾选、上次阅读、生词 / per document: notes, ticks, last read, vocabulary
├── notes/topics/            主题笔记 / topic notes
├── notes/vocabulary-review.json   复习进度 / review progress
├── notes/reading-log.json   阅读记录 / reading log
├── glossaries/              术语表 *.csv 和 glossaries.toml / glossaries and glossaries.toml
├── examples/<name>/         章节脚本 / chapter scripts
├── code/                    你的可复用代码和测试 / your reusable code and its tests
├── library.html             书库页面的静态副本（仅本地）/ static copy of the library page (local only)
├── archive/                 移除的文档、原始扫描件、标注前的原件、冲突副本（仅本地）/ removed items, original scans, pre-mark originals, conflict copies (local only)
├── .myLibrary/              工具的记录：迁移备份、操作日志（仅本地）/ the tool's records: migration backups, operation journals (local only)
└── .cache/                  搜索索引、章节页、OCR 结果（仅本地）/ search index, chapter pages, OCR results (local only)
```

| 内容 What | 位置 Where |
|---|---|
| PDF（含你的标注）PDFs (with your marks) | `books/`、`papers/`、`theses/` |
| Markdown 笔记 Markdown notes | `notes/<name>/*.md`、`notes/topics/*.md` |
| 图片 Images | 文档笔记 `assets/` 中的 PNG/JPEG/WebP 用相对链接显示；移动和文件夹备份时一起保留。PNG/JPEG/WebP in a document note's `assets/` render through relative links; keep them with notes when moving or backing up. |
| 设置 Settings | 工具文件夹的 `local.toml`；安装包中是 `%APPDATA%\myLibrary\settings.toml`。`local.toml` in the tool's folder; in the package, `%APPDATA%\myLibrary\settings.toml`. |
| 恢复草稿和界面偏好 Recovery drafts and view preferences | 浏览器的本地存储（这台电脑、这个浏览器、这个端口）。The browser's local storage (this PC, this browser, this port). |

**书从不进 Git**（有版权）：`.gitignore` 排除所有 PDF。Git 不会备份它们，请在别处（外部硬盘或私人云盘）保存一份 PDF。
**The books are never in git** (they're copyrighted): `.gitignore` excludes every PDF. Git doesn't
back them up, so keep a copy of your PDFs somewhere else (an external drive or a private cloud
folder).

### 11.2 哪些操作会修改 PDF / Which actions change your PDFs

| 操作 Action | 对 PDF 的影响 What happens to the PDF | 原件 The original |
|---|---|---|
| 添加 Adding | 改名为它的名称；上传的文件复制到书库，识别为论文或学位论文时移动到对应文件夹。Renamed to its name; uploads are copied in, and moved to `papers/` or `theses/` when recognised. | — |
| 标注 Marks | 整个 PDF 带标注重写。The whole PDF is rewritten with your marks. | 第一次标注前的版本保存**一次**在 `archive/before-marks/`。The version before your first mark is kept **once** in `archive/before-marks/`. |
| OCR | 加入隐形文字层后替换。Replaced with one that has an invisible text layer. | `archive/books/` |
| `add_bookmarks.py` | 加入书签（只对没有书签的书）。Bookmarks added (only to books without any). | `archive/books/` |
| 更好的重复副本 A better repeat | 新副本替换 PDF。The new copy replaces the PDF. | `archive/` |
| 阅读、查词、笔记、搜索 Reading, lookup, notes, search | 不修改。Never changed. | — |

### 11.3 哪些操作会删除数据 / Which operations can delete data

大多数操作是**移动到 `archive/`** 而不是删除。会真正删除数据的只有：
Most operations **move things to `archive/`** rather than delete them. These are the ones that
really delete:

| 操作 Operation | 删除什么 What it deletes | 保留什么 What it keeps |
|---|---|---|
| **⚙ Settings → Clear archive**（先询问，无法撤销 asks first, can't be undone） | `archive/` 中的文档（移除和重复的 PDF、原始扫描件、**标注前的原件**）和还没写过的笔记模板。Documents in `archive/` (removed and repeated PDFs, original scans, **pre-mark originals**) and note templates still exactly as generated. | 你的笔记、README、脚本、图片、`notes-conflicts/`、`marks-conflicts/` 以及其他文件，并列出来。Your notes, READMEs, scripts, images, `notes-conflicts/`, `marks-conflicts/` and other files, listed for you. |
| **💾 Back up** | 备份文件夹中超过 30 个的旧 zip（只删它自己的 zip，按名字识别；只在备份完全成功后，任何备份日期在将来时不删）。Zips beyond the newest 30 in the backup folder (only its own zips, by name; only after a fully successful backup, and none while any backup's date is in the future). | 最新 30 个 zip，以及 `PDFs/` 中的所有 PDF（从不删除）。The newest 30 zips, and every PDF in `PDFs/` (never deleted there). |
| 标注、OCR 保存 Saving marks, OCR | 覆盖书库中的 PDF（见 [11.2](#112-哪些操作会修改-pdf--which-actions-change-your-pdfs)）。Overwrite the library's PDF (see [11.2](#112-哪些操作会修改-pdf--which-actions-change-your-pdfs)). | 只保留第一次标注前的原件；之后的中间版本不保留。Only the original from before the first mark; later intermediate versions aren't kept. |
| **保留我的版本** (Keep mine) | 覆盖磁盘上的笔记。Overwrites the note on disk. | 被覆盖的版本先复制到 `archive/notes-conflicts/`。The overwritten version is copied to `archive/notes-conflicts/` first. |
| 恢复草稿 Recovery drafts | 保存后或 30 天后删除。Deleted once saved, or after 30 days. | — |

> **注意 Caution**：Clear archive 会删除标注前的原件和 OCR 前的原始扫描件，而这可能是它们**唯一**的未修改副本。如果你想保留未标注的原始 PDF，清理前先把它们复制到别处。
> Clear archive deletes the pre-mark originals and the pre-OCR scans, which may be your **only**
> unmodified copies. If you want to keep unmarked originals, copy them elsewhere before
> clearing.

> **注意 Caution**：两个书库名称相近（例如 "My library" 和 "My library 2"）且使用同一个备份文件夹时，💾 Back up 可能把对方的 zip 也算进 30 个并删除。每个书库请用单独的备份文件夹。
> If two libraries with similar names (e.g. "My library" and "My library 2") share one backup
> folder, 💾 Back up can count, and prune, each other's zips. Give each library its own backup
> folder.

### 11.4 备份与恢复 / Backup and restore

**💾 Back up（备份到文件夹 / to a folder）.** 在 **⚙ Settings** 中选择一个备份文件夹（OneDrive、U 盘、另一块硬盘），然后点击 **💾 Back up**：
Choose a backup folder in **⚙ Settings** (OneDrive, a USB stick, another disk), then click
**💾 Back up**:

- 生成一个带日期的 zip（`<书库名 library name> 2026-11-06 1530.zip`），包含笔记、阅读进度、生词和复习进度、主题笔记、术语表、书目、书架、脚本和代码；保留最新 30 个（按名称中的日期）。旧 zip 只在一次备份完全成功后才删除，刚做的从不删除；任何一个备份的日期在将来（例如电脑时钟错了）时，这次不删除任何旧 zip。
  It makes a dated zip (`<library name> 2026-11-06 1530.zip`) with your notes, reading progress,
  vocabulary and review progress, topic notes, glossaries, catalog, shelves, scripts and code;
  the newest 30 are kept (by the date in their names). Old zips are deleted only after a backup
  has fully succeeded, never the one just made; while any backup has a date in the future (a
  wrong clock, say), no old zip is deleted.
- zip **不包含** PDF、`archive/`（包括冲突副本）、`.cache/` 和 `library.html`。
  The zip **leaves out** PDFs, `archive/` (including conflict copies), `.cache/` and
  `library.html`.
- 勾选 **Also keep a copy of the PDFs**（安装包中默认开启）时，PDF 复制到 zip 旁边的 `PDFs/` 中，以后只复制新的或修改过的；从书库移除的 PDF 在那里保留。
  With **Also keep a copy of the PDFs** (on in the package), the PDFs are copied into `PDFs/` next
  to the zips, and later only new or changed ones; a PDF removed from the library stays there.
- 设置了备份文件夹后，myLibrary 每天启动时自动备份一次（距上次超过 20 小时，且有改动时）。
  With a folder set, myLibrary also backs up by itself when it starts, once a day (more than
  20 hours since the last zip, and only if something changed).
- “修改过”按内容判断，不看文件的时间或大小：每次备份都把 PDF 与它的备份副本、把笔记等文件与上一个 zip 逐字节比较，所以删除或重命名的文件、保存标注后大小和时间都不变的 PDF 也会被备份。因此有 PDF 副本时，每次备份都要读一遍书库和备份文件夹中的全部 PDF（在 U 盘上可能要几分钟）。备份失败（例如磁盘已满、PDF 正被其他程序占用）时会显示出来。在写出新的 zip 之前失败时，上一次的备份保持不变；只有部分 PDF 复制失败时，那些 PDF 之前的备份副本保持不变，成功复制的 PDF 副本可能已经更新，这次不删除任何较早的 zip。
  "Changed" is decided by the content, never by a file's time or size: each backup compares
  every PDF with its backup copy, and your notes and other files with the last zip, byte for
  byte. So deleted or renamed files, and a PDF whose marks were saved without changing its size
  or time, are backed up too. With the PDF copies on, each backup therefore reads all the PDFs in
  the library and in the backup folder (on a USB stick this can take minutes). A backup that
  fails (a full disk, a PDF open in another program) says so. If it fails before the new zip
  is written, the previous backup stays as it was; if only some PDF copies fail, the earlier
  backup copies of those PDFs stay unchanged, PDFs copied successfully may have been updated,
  and no earlier zip is deleted that time.
- 上一个 zip 如果读不完整（损坏、被截断），不会被当作“没有改变”：会做一个新的 zip，消息说明原因，损坏的 zip 保持原样留着。路径超过 260 个字符的笔记和 PDF 也照常备份。
  A last zip that can't be read in full (damaged, cut short) is never taken as "nothing
  changed": a new zip is made, the message says why, and the damaged one is left as it is. Notes
  and PDFs with paths longer than 260 characters are backed up as usual.
- 书库中读不了的文件或文件夹（例如没有权限、指向不存在位置的链接）会使备份失败并说出是哪个，而不是悄悄漏掉。同一个备份文件夹一次只做一个备份：另一个正在进行时，手动备份最多等一分钟，自动备份跳过（两台电脑经由网络共享备份到同一文件夹时，这一点未经测试）。书库顶层有自己的 `RESTORE.txt` 时，zip 中的说明文件改名为 `RESTORE1.TXT`。
  A file or folder in the library that can't be read (no permission, a link to something that
  isn't there) fails the backup and names it, rather than being left out silently. One backup
  at a time works in a backup folder: while another runs, a manual backup waits up to a minute
  and the automatic one skips (for two computers backing up to one network-share folder this is
  untested). If your library has its own `RESTORE.txt` at the top, the zip's
  instructions are named `RESTORE1.TXT` instead.
- 有些名字在 Windows 上无法原样恢复，备份会拒绝并说出是哪个文件，请改名后再备份（备份从不替你改名，之前的备份保持不变）：以点或空格结尾的名字（在资源管理器中可能改不了，可在终端中用 `ren "\\?\<完整路径>" "<新名字>"`）、Windows 的设备名（如 `CON`、`NUL`、`COM1`，带扩展名也算）、Windows 不允许的字符、形如短名的名字（如 `NOTES~1.MD`），以及同一文件夹中只差大小写的两个名字。
  Some names can't be restored as they are on Windows; the backup refuses them and names the
  file, so rename it and back up again (the backup never renames anything for you, and the
  earlier backups stay as they were): a name ending in a dot or space (File Explorer may not
  rename it; in a terminal: `ren "\\?\<full path>" "<new name>"`), a Windows device name (like
  `CON`, `NUL`, `COM1`, with an extension too), a character Windows doesn't allow, a name shaped
  like a short name (like `NOTES~1.MD`), and two names in one folder that differ only in case.
- 书库文件夹或备份文件夹自身的路径中有以点或空格结尾、设备名或不允许字符的文件夹名（如 `lib.`）时，备份也会拒绝：Windows 会把它当作另一个文件夹，可能是另一个书库。请给那个文件夹改名，在 ⚙ Settings 中重新选择，然后再备份。开启 PDF 副本时，所有 PDF 的名字都在备份开始写入之前检查：一个有问题的 PDF 名字（如 `NUL.pdf`）使这次备份完全不进行，之前的 zip 和 PDF 副本都保持不变。之后才失败的复制（例如磁盘已满）会让新 zip 留下，但会说明哪些 PDF 没有备份（它们之前的副本保持不变，已成功复制的副本可能已更新），并且这次不删除旧的 zip。
  The backup also refuses when the library folder's or the backup folder's own path has a
  folder name ending in a dot or space, a device name or a disallowed character (like
  `lib.`): Windows would take it for another folder, possibly another library. Rename that
  folder, choose it again in ⚙ Settings, and back up again. With PDF copies on, every PDF's
  name is checked before the backup writes anything: one PDF name that can't be kept (like
  `NUL.pdf`) stops the whole backup, and the earlier zips and PDF copies stay as they were. A
  copy that fails later (a full disk, say) leaves the new zip in place but says which PDFs
  weren't backed up (their earlier copies stay unchanged; copies that succeeded may have been
  updated), and no old zip is deleted that time.

```powershell
uv run scripts/folder_backup.py                    # 同 💾 Back up / like 💾 Back up
uv run scripts/folder_backup.py --to "D:\Backup" --pdfs
```

**从 zip 恢复 / Restoring from a zip**（每个 zip 中的 `RESTORE.txt`，或书库有自己的同名文件时的 `RESTORE1.TXT`，
也有说明 / also explained in each zip's `RESTORE.txt`, or `RESTORE1.TXT` when the library has its
own file of that name）:

1. 点击 **Quit** 停止 myLibrary。
   Stop myLibrary with **Quit**.
2. 把 zip 解压到书库文件夹（⚙ Settings 中的 Library folder）。
   Unzip it into your library folder (⚙ Settings, Library folder).
3. 把 `PDFs/` 中的 `books`、`papers`、`theses` 复制回书库文件夹。
   Copy `books`, `papers` and `theses` from the `PDFs/` folder back into the library folder.
4. 启动 myLibrary，在书库页面点击 **⟳ Refresh**。
   Start myLibrary and click **⟳ Refresh** on the library page.

解压会覆盖书库中同名的文件：如果书库中有比备份更新的内容，先把整个书库文件夹复制一份。
Unzipping overwrites files of the same name in the library: if the library holds anything newer
than the backup, copy the whole library folder somewhere first.

**☁ Back up（自动 Git 备份 / automatic Git backup）：目前暂停 / paused for now.** 为了安全，自动 Git 备份在本版本中暂停，等待安全方面的重新设计：按钮显示为 **☁ Back up (paused)**，点击后只说明原因，**不提交、不推送**，也不改动 Git 的暂存区（staged）、分支或任何引用；以前备份留下的恢复记录只会被报告，不会被执行或删除。你自己用 Git（提交、推送、VS Code 的 Git 功能）完全不受影响。笔记和图片的备份请用 **💾 Back up**（本地 zip，含笔记图片；暂停期间即使还没有选备份文件夹也会显示）。
For safety, the automatic Git backup is paused in this release, pending a security redesign:
the button shows as **☁ Back up (paused)**, and clicking it only says why. It **commits and
pushes nothing**, and leaves git's staging area, branches and every ref alone; a recovery
record left by an earlier backup is only reported, never replayed or deleted. Your own use of
git (commits, pushes, VS Code's git features) is entirely unaffected. Back up notes and images
with **💾 Back up** (a local zip that includes note images; shown during the pause even before
a backup folder is chosen).

```powershell
uv run scripts/backup.py   # 同 ☁ Back up：目前只说明暂停 / like ☁ Back up: says it is paused
```

为什么暂停 Why paused：独立审查在自动提交和推送中仍发现高严重度的问题（发布内容、暂存区和中断后的恢复），
这些问题没有修复，留给单独的重新设计（路线图 L29）。The independent review still found high-severity
issues in the automatic commit and push (what gets published, git's staging area, recovery
after an interruption); they are not fixed and await a separate redesign (ROADMAP L29).

### 11.5 移动或恢复书库之前 / Before moving or restoring a library

1. 在所有标签页中保存笔记（状态为 **已保存** Saved），等待标注显示 **标注已保存** (Marks saved)。恢复草稿属于浏览器和端口，不会随书库移动。
   Save your notes in every tab (status **已保存** Saved) and wait for **标注已保存** (Marks
   saved). Recovery drafts belong to the browser and port; they don't move with the library.
2. 关闭在外部编辑器中打开的笔记，然后点击 **Quit**。
   Close notes open in your outside editor, then click **Quit**.
3. 做一次完整备份：💾 Back up 加上 PDF，或者直接复制整个书库文件夹。
   Make a full backup: 💾 Back up with the PDFs, or simply copy the whole library folder.
4. 移动**整个**文件夹，包括隐藏的 `.myLibrary/`、`catalog.csv` 和 `retired-documents.json`。
   Move the **whole** folder, including the hidden `.myLibrary/`, `catalog.csv` and
   `retired-documents.json`.
5. 在 **⚙ Settings → Library folder** 中选择新位置（或编辑 `local.toml`，或用 `--library`）。在 Settings 中选择另一个文件夹会打开那里的书库（或新建一个空书库），**不会移动**当前书库的文件。
   Choose the new place in **⚙ Settings → Library folder** (or edit `local.toml`, or use
   `--library`). Choosing another folder in Settings opens the library there (or starts a new,
   empty one); it **doesn't move** the current library's files.
6. 启动后检查几本书，点击 **⟳ Refresh**。
   After starting, check a few books and click **⟳ Refresh**.

### 11.6 永久 id 与旧书库迁移 / Permanent ids and migrating an old library

myLibrary 0.2 之前（没有 id）的书库会被拒绝打开，从不悄悄升级。由你自己转换一次：
A library from before ids (myLibrary 0.2) is refused, never upgraded silently. Convert it once,
yourself:

```powershell
uv run scripts/migrate_ids.py --library "<folder>"            # 试运行：显示每一处修改 / dry run: shows every change
uv run scripts/migrate_ids.py --library "<folder>" --apply    # 执行（先退出 myLibrary）/ do it (quit myLibrary first)
uv run scripts/migrate_ids.py --library "<folder>" --check    # 确认 id 正确 / confirm the ids are in order
```

它给每个条目一个 id，把阅读记录改为按 id 存储，保留所有数值。PDF、文件名、笔记、生词和标注保持不变。原文件保存在书库的 `.myLibrary/migrations/`。如果被中断，`--resume` 完成它，`--rollback` 恢复原文件；在此之前 myLibrary 不会打开这个书库。
It gives every entry an id and moves your reading log to ids, keeping every value. PDFs, file
names, notes, words and marks stay as they are. The originals are kept in the library's
`.myLibrary/migrations/`. If it's interrupted, `--resume` finishes it and `--rollback` puts the
old files back; until then myLibrary won't open the library.

### 11.7 可以安全删除的缓存 / Caches that are safe to delete

| 内容 What | 位置 Where | 由谁重建 Rebuilt by |
|---|---|---|
| PDF 阅读器、词典、预览库 Viewer, dictionary, preview library | 工具的 `.cache/reader/` / the tool's `.cache/reader/` | 服务器启动时，或 `uv run scripts/reader.py --setup`。The server on start, or `uv run scripts/reader.py --setup`. |
| 全文索引 Full-text index | 书库的 `.cache/books.db` / the library's `.cache/books.db` | 服务器启动时。The server on start. |
| 章节起始页 Chapter start pages | 书库的 `.cache/chapter_pages.json` | 服务器，第一次使用时。The server, on first use. |
| OCR 结果 OCR results | 书库的 `.cache/ocr/` | `ocr_pdf.py` / `add_book.py`（慢：重新 OCR / slow: re-runs OCR） |

**你自己的成果**（请备份，不要删除）：书库的 `notes/`、`examples/`、`code/`、`glossaries/`、`catalog.csv`、`library.toml`，以及 PDF 中的标注。可以用 Git 在单独的仓库（私有或公开）中管理它们。
**Your own work** (back it up, never delete it): the library's `notes/`, `examples/`, `code/`,
`glossaries/`, `catalog.csv` and `library.toml`, and the marks in your PDFs. You can version
them with git in their own repository (private or public).

---

## 12. 设置 / Settings

点击书库页面顶部的 **⚙ Settings**：
Click **⚙ Settings** at the top of the library page:

| 设置 Setting | 作用 What it does |
|---|---|
| **Library folder** | 书和笔记保存的位置。**Choose…** 打开 Windows 文件夹对话框。选择另一个文件夹会打开那里的书库（或新建一个空书库），当前书库保持不动；服务器自动重启。Where your books and notes are kept. **Choose…** opens Windows' folder dialog. Another folder opens the library there (or starts a new, empty one); the current library stays where it is; the server restarts by itself. |
| **Open notes with** | 用什么程序打开笔记：`.md` 文件的默认程序（例如 Typora、Obsidian）、Notepad、VS Code，或 **My own command…**（`{file}` 代表笔记路径）。Which program opens notes: the app set for `.md` files (e.g. Typora, Obsidian), Notepad, VS Code, or **My own command…** (`{file}` stands for the note's path). |
| **Show the Python features** | 每章的 **Script** 按钮（[10.4](#104-章节脚本--chapter-scripts)）。The **Script** button per chapter. |
| **💾 Backup folder** + **Choose…** | 💾 Back up 的 zip 保存位置（必须是完整路径）。Where 💾 Back up puts its zips (an absolute path). |
| **Also keep a copy of the PDFs** | 同时把 PDF 复制到备份文件夹（[11.4](#114-备份与恢复--backup-and-restore)）。Also copy the PDFs into the backup folder. |
| **OpenAlex key (optional)** | 你自己的 OpenAlex 密钥（[8.4](#84-openalex-与密钥--openalex-and-its-key)）。Your own OpenAlex key. |
| **Archive** → **Clear archive** | 显示 `archive/` 的大小，永久删除其中的文档（[11.3](#113-哪些操作会删除数据--which-operations-can-delete-data)）。Shows how much `archive/` holds and deletes its documents for good. |

设置保存在工具文件夹的 `local.toml` 中（安装包中是 `%APPDATA%\myLibrary\settings.toml`）。例如：
Settings are saved in `local.toml` in the tool's folder (in the package:
`%APPDATA%\myLibrary\settings.toml`). For example:

```toml
library = "D:/Study/My Library"    # 相对路径相对于工具文件夹 / a relative path is relative to the tool's folder
editor = "custom"                  # vscode / notepad / system / custom
editor_command = "notepad++ {file}"
python_features = true
backup_folder = "D:/Backup/myLibrary"
backup_pdfs = true
```

设置文件无法读取时，myLibrary 会停止并说明哪一行有问题，而不是用默认值打开另一个书库（用 `--library` 或 `MYLIBRARY_LIBRARY` 选择书库时也一样）。
If the settings file can't be read, myLibrary stops and says which line is wrong, rather than
opening another library with default settings (also when `--library` or `MYLIBRARY_LIBRARY`
chooses the library).

**保存设置 / Saving settings.** Save 只保存你在对话框中改动的设置，所以在另一个标签页或窗口中打开的旧对话框不会撤销别人刚保存的设置；两处改动同一个设置时，后保存的为准。只改动的设置的值被写入文件：你手动加的注释和其他内容保持原样。保存进行中对话框不能关闭；保存失败时对话框保持打开，你的改动还在，可以再点 Save。可能的提示：
Save saves only the settings you changed in the dialog, so an old dialog left open in another tab
or window never undoes a setting saved meanwhile; when two places change the same setting, the
later save wins. Only the changed values are written: your own comments and anything else in the
file stay as they are. While a save is on its way the dialog can't be closed; if it fails, the
dialog stays open with your changes, ready for Save again. Messages you may see:

- “The settings are being saved by another myLibrary window” / “…was blocked because the settings file was in use”：什么都没改，稍后再试。Nothing was changed; try again in a moment.
- “… isn't true or false; correct it by hand”：设置文件中手工写的值类型不对（如 `backup_pdfs = 1`），myLibrary 不会替你改，请在文本编辑器中改成 `true` 或 `false`。A value typed by hand has the wrong type; myLibrary doesn't guess, fix it in a text editor.
- “… treats upper and lower case …”：设置文件所在的文件夹被设置为区分大小写（Windows 的按文件夹设置），或无法确认，myLibrary 不在那里保存设置；用 `MYLIBRARY_SETTINGS` 指定这样的文件时，启动就会停止。The settings folder is set to tell upper and lower case apart (or that can't be confirmed); myLibrary won't save settings there, and a file chosen with `MYLIBRARY_SETTINGS` there stops the start.
- “… Windows could take it for another file”：设置文件的路径中有以点或空格结尾的名字、设备名等，Windows 可能把它当作另一个文件。请改名或选择别的设置文件；什么都没改。The settings path has a name ending in a dot or a space, a device name or similar, which Windows could take for another file. Rename it or choose another settings file; nothing was changed.
- 用 `MYLIBRARY_SETTINGS` 指定设置文件时，设置文件旁边的 `.myLibrary-local`（myLibrary 的本地数据文件夹：除了设置锁，还可能有书库登记、日志、Test & Demo 副本等）有问题，启动会停止，myLibrary 不改动它。With a settings file chosen by `MYLIBRARY_SETTINGS`, a problem with the `.myLibrary-local` folder next to it (myLibrary's local-data folder: besides the settings lock it can hold the library registry, logs, Test & Demo copies and more) stops the start; myLibrary changes nothing there. 保存设置时遇到同样的问题，会以同样的说明拒绝保存，设置不变。A save that meets the same problem is refused with the same explanation, and the settings stay as they were. **不要删除这个文件夹。Don't delete this folder.**
  - “… can't safely look at its local-data folder”：无法查看这个文件夹。请检查它所在的驱动器是否可用、你的账户是否有读取权限，再启动。The folder can't be looked at: check that its drive is available and that your account may read it, then start again.
  - “… isn't a folder”：那里有一个同名的文件或其他东西。先看看它是什么，保留其中需要的内容，再自行决定如何处理。Something other than a folder has that name: look at what it is and keep anything you need from it before deciding what to do.
  - “… is a link or junction”：`.myLibrary-local` 是指向别处的链接或联接点，不受支持。如果要去掉它，只删除链接本身，绝不删除它指向的文件夹或其中的内容，也不要用递归删除。A link or junction there isn't supported. If you remove it, remove only the link itself, never the folder it points to or anything in it, and never with a recursive delete.
- “… marked read-only”：设置文件被标为只读，请取消只读后再保存。The settings file is marked read-only; clear that and save again.
- 以 “Couldn't save the settings” 开头的消息会说明设置文件现在的内容（未改变、已是新设置，或无法确认）。A message starting “Couldn't save the settings” says what the settings file holds now.

**打开哪个书库 / Which library opens**, in this order:

1. 任何命令的 `--library <folder>` / `--library <folder>` on any command;
2. 环境变量 `MYLIBRARY_LIBRARY` / the `MYLIBRARY_LIBRARY` environment variable;
3. 设置文件中的 `library` / `library` in the settings file;
4. 都没有：首次启动创建 `Documents\myLibrary Library` 并写入设置。
   None of these: the first start creates `Documents\myLibrary Library` and saves it.

环境变量 `MYLIBRARY_SETTINGS` 可以指定另一个设置文件（文件必须存在，运行中被删除也会报错，而不是改用默认设置；浏览器测试用它）。设置了 `MYLIBRARY_LIBRARY` 时，在 Settings 中更换书库不会生效（服务器重启后仍是旧书库）。
The `MYLIBRARY_SETTINGS` environment variable names another settings file instead (it must
exist, and if it disappears while myLibrary runs that is an error, never the default settings;
the browser tests use it). With `MYLIBRARY_LIBRARY` set, changing the library in Settings
doesn't take effect (the server restarts into the old library).

---

## 13. 命令参考 / Command reference

在工具文件夹中运行（PowerShell、终端或 VS Code 终端）。每个命令都作用于你的书库；加 `--library <folder>` 使用另一个书库（`migrate_ids.py` 必须指定它）。
Run these in the tool's folder (PowerShell, a terminal or the VS Code terminal). Every command
works on your library; add `--library <folder>` to use another one (`migrate_ids.py` requires
it).

| 命令 Command | 作用 What it does |
|---|---|
| `uv run scripts/library_server.py` | 启动书库（同快捷方式）；`--port 8766` 换端口，`--no-browser` 不打开标签页，`--no-download` 启动时从不下载阅读器或词典。Start the library (like the shortcut); `--port 8766` another port, `--no-browser` no new tab, `--no-download` never fetch the viewer or dictionary at start. |
| `uv run scripts/make_shortcut.py` | （重新）创建桌面和开始菜单快捷方式（Windows）。(Re)create the Desktop and Start menu shortcuts (Windows). |
| `uv run scripts/add_book.py --dry-run` / 无参数 no flag | 预览 / 登记新文档（[4.4](#44-从终端添加--adding-from-the-terminal)）。Preview / register new documents. |
| `uv run scripts/add_book.py <file> --author .. --year .. --title ..` | 指定信息添加一个文件。Add one file with given details. |
| `uv run scripts/add_book.py --refresh-chapters` | 重新读取章节列表（保留笔记）。Re-read chapter lists (keeps your notes). |
| `uv run scripts/add_book.py --refresh-keywords` | 补充论文和学位论文的关键词。Fill in keywords for papers and theses. |
| `uv run scripts/add_book.py --remove <name or id>` | 把文档移到 `archive/`（`--dry-run` 预览，`--yes` 不询问）。Move a document to `archive/` (`--dry-run` to preview, `--yes` not to ask). |
| `uv run scripts/add_book.py --offline` | 不查询 Open Library。Skip the Open Library lookup. |
| `uv run scripts/ocr_pdf.py <pdf>` | 为扫描件添加 OCR 文字层（`--yes` 不询问）。Add an OCR text layer to a scan (`--yes` not to ask). |
| `uv run scripts/add_bookmarks.py [pdf]` | 为没有书签的书添加书签（`--dry-run`、`--yes`）。Add bookmarks to books without any. |
| `uv run scripts/reader.py <word or phrase>` | 在终端中查词。Look up a word in the terminal. |
| `uv run scripts/reader.py --setup` | 下载 PDF 阅读器、词典、预览库和公式库。Download the PDF viewer, dictionary, preview library and maths library. |
| `uv run scripts/reader.py --setup-viewer` | 只下载 PDF 阅读器（PDF.js，固定版本，校验 checksum）。Only the PDF viewer (PDF.js, pinned, checksum-verified). |
| `uv run scripts/reader.py --setup-preview` | 只下载笔记预览库（markdown-it，固定版本，校验 checksum）。Only the notes' preview (markdown-it, pinned, checksum-verified). |
| `uv run scripts/reader.py --setup-maths` | 只下载预览中的公式库（KaTeX，固定版本，每个文件校验 checksum；损坏时重新安装）。Only the maths in the preview (KaTeX, pinned, every file checksum-verified; a damaged copy is replaced). |
| `uv run scripts/book_search.py <term>` | 在所有书中搜索（`--status` 显示索引状态）。Search all books (`--status` for the index status). |
| `uv run scripts/subjects.py [--apply]` | 显示 / 记录学科（[3.5](#35-学科与书架--subjects-and-shelves)）。Show / record subjects. |
| `uv run scripts/shelves.py [--apply]` | 显示 / 应用书架建议。Show / apply shelf suggestions. |
| `uv run scripts/library_page.py` | 写出静态的 `library.html`。Write the static `library.html`. |
| `uv run scripts/folder_backup.py [--to FOLDER] [--pdfs]` | 备份到文件夹（同 💾 Back up）。Back up to a folder (like 💾 Back up). |
| `uv run scripts/backup.py` | 同 ☁ Back up：目前暂停，只说明原因。Like ☁ Back up: paused for now, it only says why. |
| `uv run scripts/migrate_ids.py --library <folder> [--apply \| --resume \| --rollback \| --check]` | 转换 0.2 之前的书库（[11.6](#116-永久-id-与旧书库迁移--permanent-ids-and-migrating-an-old-library)）。Convert a pre-0.2 library. |
| `uv run scripts/build_package.py` | 构建安装包 `dist/myLibrary-<version>-win64.zip`。Build the package. |
| `uv run "<library>/examples/<book>/chNN_<topic>.py"` | 运行章节脚本。Run a chapter script. |
| `uv sync` | 创建或更新 Python 环境（`--group optics` 加入光学包）。Create or update the Python environment (`--group optics` adds the optics packages). |
| `uv add <package>` | 添加一个 Python 包。Add a Python package. |

书库的 `catalog.csv` 也可以用 Excel 打开，或在终端中搜索：
Your library's `catalog.csv` also opens in Excel, or search it from the terminal:

```powershell
Select-String -Path "<library>/catalog.csv" -Pattern aberration
```

---

## 14. 常见问题 / Troubleshooting and FAQ

**更新后看不到新功能。** 服务器可能还在运行旧代码：关闭它的最小化窗口（或点击 Quit）再启动。弹窗的改动只需刷新书的标签页（F5）。
**Something new doesn't show up after an update.** The server may still be running old code:
close its minimized window (or click Quit) and start it again. Changes to the popup only need a
reload of the book tab (F5).

**双击没有反应 / 书打开时没有弹窗。** 首次启动时阅读器和词典可能还在下载（看服务器窗口），或者书是从别处以普通 PDF 打开的。请从书库页面打开。
**Double-clicking does nothing / books open without the popup.** The viewer and dictionary may
still be downloading on first start (see the server window), or the book was opened as a plain
PDF from somewhere else. Open it from the library page.

**"Port 8765 is used by another program"。** 其他程序占用了这个端口：`uv run scripts/library_server.py --port 8766`。
Something else uses that port: start with `uv run scripts/library_server.py --port 8766`.

**"Another myLibrary is running … with a different library"。** 另一个 myLibrary 正在用别的书库运行：在它的页面上点 Quit，或用另一个端口启动。
Another myLibrary is running with a different library: Quit it from its page, or start this one
on another port.

**笔记显示 需要重新载入 (Reload needed)。** myLibrary 重启过。按 F5；你的文字会作为恢复草稿提供。
**The notes say 需要重新载入 (Reload needed).** myLibrary was restarted. Press F5; your text is
offered as a recovery draft.

**标注显示 标注没保存 (Marks not saved)。** 通常是 PDF 在别的程序中打开着：关闭它，然后点 **重试** (Retry)。
**Marks say 标注没保存 (Marks not saved).** Usually the PDF is open in another program: close it
there, then click **重试** (Retry).

**预览只显示纯文本。** 预览库还没安装：`uv run scripts/reader.py --setup-preview`，然后刷新标签页。
**The preview shows only plain text.** The preview library isn't installed:
`uv run scripts/reader.py --setup-preview`, then reload the tab.

**预览中的公式按原文显示，上方有"公式无法显示"。** 公式库（KaTeX）没有安装、缺少文件或没有通过校验：`uv run scripts/reader.py --setup-maths`（会替换损坏的副本），然后刷新标签页。在安装包中：重新解压安装包。
**Formulas show as written, with "Maths can't be shown" above them.** The maths library (KaTeX)
isn't installed, is missing a file or failed its check: `uv run scripts/reader.py --setup-maths`
(replaces a damaged copy), then reload the tab. In the package: unzip the package again.

**一个公式显示为红色的源码。** KaTeX 读不懂它：把鼠标停在上面看原因（[数学公式](#数学公式--maths)）。
**One formula shows as red source.** KaTeX can't read it: hover over it for the reason
([Maths](#数学公式--maths)).

**图片在预览中没有显示。** 检查链接是否是 `assets/<文件名>`，文件是否随笔记一起保留，以及是否为有效的 PNG/JPEG/WebP。
**Images don't show in the preview.** Check that the link is `assets/<filename>`, that the
file was kept with the note, and that it is a valid PNG/JPEG/WebP. External image URLs are
deliberately shown as placeholders.

**Continue 或 Read 打开了错误的页面或章节。** 章节起始页只查找一次并缓存。从书库的 `.cache/chapter_pages.json` 中删除这本书的条目（或整个文件）并重启服务器；如果章节**列表**本身错了，运行 `uv run scripts/add_book.py --refresh-chapters`。
**Continue or Read opens the wrong page or chapter.** Chapter start pages are found once and
cached. Delete the book's entry from the library's `.cache/chapter_pages.json` (or the whole
file) and restart the server; if the chapter *list* itself is wrong, run
`uv run scripts/add_book.py --refresh-chapters`.

**扫描版中选中了错误的字母。** OCR 文字的正常现象：在弹窗顶部改正单词并按 Enter（[6.1](#61-查词方式--ways-to-look-something-up)）。
**The selection in a scanned book catches the wrong letters.** Expected with OCR text: edit the
word at the top of the popup and press Enter ([6.1](#61-查词方式--ways-to-look-something-up)).

**词典给出日常含义，而不是学科含义。** 把这个术语加入术语表（**＋ 加入术语表** Add to glossary），填写你在书中看到的中文术语。
**The dictionary gives the everyday meaning, not my subject's.** Add the term to your glossary
(**＋ 加入术语表**, Add to glossary) with the Chinese term you found in your books.

**在我的书中 (In my books) 说索引还在建立。** 服务器启动时在后台为新的或修改过的书建立索引；几秒后再试。
**在我的书中 (In my books) says the index is still being built.** The server indexes new or
changed books in the background when it starts; try again in a few seconds.

**学科没有出现。** OpenAlex 的免费共享额度可能用完了：稍后点 ⟳ Refresh，或在 Settings 中填入自己的 OpenAlex 密钥（[8.4](#84-openalex-与密钥--openalex-and-its-key)）。
**Subjects don't appear.** OpenAlex's shared free budget may be used up: click ⟳ Refresh later,
or add your own OpenAlex key in Settings ([8.4](#84-openalex-与密钥--openalex-and-its-key)).

**`uv sync` 删除了光学包。** 它们是可选组：`uv sync --group optics`。
**`uv sync` removed the optics packages.** They're an optional group: `uv sync --group optics`.

**会通过网络发送什么？** 见 [1.7](#17-离线使用与需要联网的功能--offline-use-and-what-needs-the-internet)。查词、书中搜索、笔记和其他一切都在你的电脑上运行。
**Is anything sent over the internet?** See
[1.7](#17-离线使用与需要联网的功能--offline-use-and-what-needs-the-internet). Word lookups, book
search, notes and everything else run on your computer.

**其他语言？** 词典是英译中（ECDICT）。术语表适用于任何学科，但释义用中文写（`zh` 列）。
**Other languages?** The dictionary is English → Chinese (ECDICT). Glossaries work for any
subject, but their meanings are written in Chinese (the `zh` column).

---

## 15. 功能状态：已实现、已验证、计划中 / Feature status: implemented, verified, planned

"自动测试"指每次推送时在 Windows CI 上运行的测试。
"Automated tests" means the tests CI runs on Windows for every push.

| 功能 Feature | 状态 Status |
|---|---|
| 阅读器：查词、标注保存与冲突、阅读进度、预览标签页 Reader: lookup, saving marks and conflicts, reading progress, preview tabs | 已实现；Python 测试和 Microsoft Edge 中的浏览器测试（CI）。Implemented; Python tests and browser tests in Microsoft Edge (CI). |
| 笔记面板：编辑、自动保存、冲突、恢复草稿、只读、布局 Notes panel: editing, autosave, conflicts, drafts, read-only, layout | 已实现；浏览器测试（CI）。Implemented; browser tests (CI). |
| 笔记预览：源码 / 预览 / 分屏（M5a）Notes preview: Source / Preview / Split (M5a) | 已实现；有 Python 和浏览器测试。安装包中已包含预览库，但还没有在安装包中做过浏览器离线测试。Implemented; Python and browser tests. The package includes the preview library, but the preview hasn't been browser-tested offline inside the package. |
| 添加、识别、重复、移除、重命名恢复、OCR、备份脚本、id 迁移 Adding, identification, repeats, removing, rename recovery, OCR, backup scripts, id migration | 已实现；Python 测试（CI）。Implemented; Python tests (CI). |
| 书库页面的 JavaScript（按钮、对话框、筛选、复习卡片）Library page JavaScript (buttons, dialogs, filters, review cards) | 已实现；"切换书库"对话框和 ⚙ Settings 的保存（只发送改动、两个标签页、保存进行中不能关闭；M7.1 S3，已通过 CI）有浏览器测试，其余在浏览器中手动检查。Implemented; the Switch library dialog and saving ⚙ Settings (only changes sent, two tabs, no closing while saving; M7.1 S3, CI-verified) have browser tests, the rest is checked by hand in the browser. |
| 多个书库、测试/示例书库、可迁移书库（[LIBRARIES.md](LIBRARIES.md)）Several libraries, Test & Demo library, portable libraries | 已实现；Python 测试（含并发启动、复制和移动书库）和浏览器测试（CI）。Implemented; Python tests (incl. concurrent launches, copying and moving libraries) and browser tests (CI). |
| 章节脚本和 `code/`（可执行学习）Chapter scripts and `code/` (executable learning) | 已实现；Python 测试。来源与代码之间的链接等扩展计划中（ROADMAP 第 6 节）。Implemented; Python tests. Extensions such as links between sources and code are planned (ROADMAP section 6). |
| 现成安装包 The ready-to-use package | 可以构建；**没有自动测试**，在干净的环境中手动测试启动和退出。Builds; **no automated tests**, start and quit checked by hand in a clean environment. |
| 阅读状态与按进度排序（RS1）Reading status and progress sorting (RS1) | 已提交、推送，CI 通过（`e4c6d11`，运行 43061713059）。Committed, pushed and CI-verified (`e4c6d11`, run 43061713059). |
| macOS / Linux | 未测试。Not tested. |
| M5b 预览中的数学公式 Maths in the preview (KaTeX) | 已实现；Python 测试和 Edge 浏览器测试（CI）；安装包中的离线检查在本地做过。Implemented; Python and Edge browser tests (CI); an offline check in a built package done locally. |
| M5c 格式工具栏和显示设置 Formatting toolbar and display settings | 已实现；Edge 浏览器测试（CI）。Implemented; Edge browser tests (CI). |
| M5d 粘贴截图和图片 Pasted screenshots and images | 已提交、推送，CI 通过（`4e4abce`）；安装包已通过自动化验收，公开测试版尚未发布（[记录](M5_VERIFICATION.md)）。Committed, pushed and CI-verified (`4e4abce`); the package passed its automated acceptance; the public Beta isn't released yet (see the record). |
| M5e 截图识别为可编辑公式 Screenshots into editable equations | 已提交、推送，CI 通过（`4e4abce`）；模型可选，用户同意后下载，之后本机离线识别；公开测试版尚未发布。Committed, pushed and CI-verified (`4e4abce`); the model is optional, downloaded with the user's consent, then recognition runs locally offline; the public Beta isn't released yet. |
| M6 引用到笔记、引用此页 Quote to note, Reference this page | 已提交、推送，CI 通过（`37a2604`，运行 43884196100）（[9.11](#911-引用到笔记--quote-to-note-m6)）。Committed, pushed and CI-verified (`37a2604`, run 43884196100). |
| M7 回到原文 Back to the passage | 已提交、推送，CI 通过：功能提交 `4a69511`，在 `f18faa0` 通过 CI（运行 44282194019）（[9.12](#912-回到原文--back-to-the-passage-m7)）。Committed, pushed and CI-verified: feature commit `4a69511`, CI-verified at `f18faa0` (run 44282194019). |
| 以后：截图识别为表格 Later: screenshots into editable tables | **计划中，未实现。** Planned, not implemented. |

更多计划（修正书目信息和章节、桌面应用）见 [ROADMAP.md](../ROADMAP.md)；产品目标和原则见 [DEVELOPMENT_SPEC.md](../DEVELOPMENT_SPEC.md)。
More plans (back from a note to the passage, correcting details and chapters, a
desktop app) are in [ROADMAP.md](../ROADMAP.md); the product goals and principles are in
[DEVELOPMENT_SPEC.md](../DEVELOPMENT_SPEC.md).

---

## 16. 用于你自己的学科 / Use it for your own subject

1. **书架：** 不需要做什么。每个条目添加时都会放到它的学科书架上（[3.5](#35-学科与书架--subjects-and-shelves)）。可以在书库的 `library.toml` 中给书架起中文名，或用 **Shelves** 按钮添加你自己的书架。
   **Shelves:** nothing to do. Every item gets its subject's shelf when it's added
   ([3.5](#35-学科与书架--subjects-and-shelves)); give a shelf a Chinese name in your library's
   `library.toml` if you like, or add your own with the **Shelves** button.
2. **术语表：** 为你的学科建一个，例如书库中的 `glossaries/biology.csv`，第一行是 `term,zh,note,definition`（[第 7 节](#7-术语表--glossaries)）。或者直接开始阅读：第一次从弹窗加入术语时会创建 `glossaries/my-terms.csv`。示例可以复制本仓库的 `library/glossaries/optics.csv`。
   **Glossaries:** create one for your subject, e.g. `glossaries/biology.csv` in your library,
   starting with the line `term,zh,note,definition` ([section 7](#7-术语表--glossaries)). Or just
   start reading: the first term you add from the popup creates `glossaries/my-terms.csv`. For
   an example, copy `library/glossaries/optics.csv` from this repository.
3. **Python 包：** 用 `uv add <package>` 添加章节脚本需要的包。
   **Packages:** add the Python packages your chapter scripts need with `uv add <package>`.

本仓库的 `library/` 是作者的书库（光学设计），作为真实示例：看看一个用了很久的书库是什么样子。请保持原样；你的书库在单独的文件夹中，所以 `git pull` 从不会把两者混在一起。
This repository's `library/` is the author's library (optical design), included as a real
example: browse it to see what a well-used library looks like. Leave it as it is; your library
lives in its own folder, so `git pull` never mixes the two.

---

## 17. 开发与测试 / Development and testing

```powershell
uv sync                          # Python + 包 / packages (dev and science groups)
uv run pytest                    # 测试（不含浏览器测试）/ the tests (not the browser tests)
uv run ruff check .              # 代码检查 / lint
uv run ruff format --check .     # 格式检查 / format check (uv run ruff format . to fix)
```

浏览器测试在 Microsoft Edge 中运行阅读器，每个测试使用自己的临时书库、设置和服务器：
The browser tests run the reader in Microsoft Edge, each test on its own temporary library,
settings and server:

```powershell
uv sync --group browser
uv run scripts/reader.py --setup-viewer
uv run scripts/reader.py --setup-preview
uv run scripts/reader.py --setup-maths
uv run pytest tests/browser                   # --headed 观看 / to watch
uv run pytest tests/browser --notes-closed    # 笔记面板关闭时 / with the notes panel closed
uv run pytest tests/browser --tracing retain-on-failure   # 失败时的追踪在 test-results/ / traces in test-results/
```

- CI（`.github/workflows/tests.yml`）在 Windows 上对每次推送和拉取请求运行代码检查、格式检查、测试和浏览器测试。浏览器测试分在四个运行器上：按整个测试文件分成三份（`--shard 1/3`、`--shard 2/3`、`--shard 3/3`，见 `tests/browser/shards.py`；运行前检查三份正好覆盖全部测试），加上关闭笔记面板时的阅读、标注和保存测试。The browser tests run on four runners: the suite in three shards of whole test files (`--shard 1/3`, `--shard 2/3`, `--shard 3/3`, see `tests/browser/shards.py`; checked to cover every test exactly once before they run), plus the reading, marks and saving tests with the notes panel closed.
  CI (`.github/workflows/tests.yml`) runs lint, format, tests and the browser tests on Windows
  for every push and pull request.
- 测试从不使用真实书库：见 `tests/conftest.py`。
  Tests never use a real library: see `tests/conftest.py`.
- 书库页面的 JavaScript 还没有测试：修改后用 `uv run scripts/library_server.py --port 8766` 在浏览器中试一试，并说明你检查了什么。
  The library page's JavaScript has no tests yet: after changing it, try it in the browser with
  `uv run scripts/library_server.py --port 8766` and say what you checked.
- 项目规则（中文必须配英文、工具保持学科中立、不提交书籍、通过 `safe_io` 写文件）见 [CONTRIBUTING.md](../CONTRIBUTING.md) 和 [CLAUDE.md](../CLAUDE.md)。
  Project rules (Chinese always with English, the tool stays subject-neutral, never commit books,
  write files through `safe_io`) are in [CONTRIBUTING.md](../CONTRIBUTING.md) and
  [CLAUDE.md](../CLAUDE.md).

---

## 18. 许可、贡献与安装包 / License, contributing and the package

**许可：[PolyForm Noncommercial 1.0.0](../LICENSE)。** 简单地说（以许可证原文为准）：
**License: [PolyForm Noncommercial 1.0.0](../LICENSE).** In plain words (the license text is what
counts):

- **可以**：为任何**非商业**目的阅读、使用、修改和分享 myLibrary：个人学习、业余项目、研究、教学，或学校、慈善机构和公共机构使用。
  **You may** read, use, change and share myLibrary for any **non-commercial** purpose: personal
  study, hobby projects, research, teaching, or use by schools, charities and public
  institutions.
- **不可以**：用于商业目的，例如出售它或修改后的版本，或在付费产品或服务中使用。商业用途需要作者的书面许可。
  **You may not** use it for commercial purposes: for example, selling it or a modified version,
  or using it in a paid product or service. Commercial use needs written permission from the
  author.
- 分享时请附上 [LICENSE](../LICENSE) 文件（包括其中的 "Required Notice" 一行）。
  If you share it, include the [LICENSE](../LICENSE) file (with its "Required Notice" line).

**现成安装包（9.9 元人民币）。** 按上面的说明自己安装，非商业用途免费。安装包省去安装步骤：解压后双击即可；包含 Python、PDF 阅读器、词典和预览库（首次启动即可离线使用），不需要命令行。它有阅读和学习的全部功能（添加、OCR、查词、术语表、书架、笔记、进度、备份），但没有 Python 章节脚本。获取方式：即将推出。
**Ready-to-use package (9.9 RMB).** Setting myLibrary up yourself, as described above, is free
for non-commercial use. The package saves you the setup: unzip it and double-click; Python, the
PDF viewer, the dictionary and the preview library are included (it works offline from the
first start), and there's no command line. It has everything for reading and studying (adding,
OCR, lookup, glossaries, shelves, notes, progress, backup) but not the Python chapter scripts.
Where to get it: coming soon.

构建（Windows）：`uv run scripts/build_package.py` 用 `package/`（启动器、双语说明、许可证）和本仓库生成 `dist/myLibrary-<version>-win64.zip`（约 170 MB）；安装包用 `package.toml` 标记自己。
Building it (Windows): `uv run scripts/build_package.py` makes
`dist/myLibrary-<version>-win64.zip` (about 170 MB) from `package/` (launcher, bilingual guide,
licenses) and this repository; the package marks itself with a `package.toml`.

**贡献。** 欢迎任何人帮忙：报告问题、提出想法、修复、添加功能，或为新学科添加术语表。Fork 本仓库，在分支上修改，然后提交拉取请求；[CONTRIBUTING.md](../CONTRIBUTING.md) 说明了步骤、项目规则和贡献者条款（贡献按本项目的许可授权，另加一项允许作者把它们包含在付费安装包中的许可）。
**Contributing.** Everyone is welcome to help: report bugs, suggest ideas, fix things, add
features or glossaries for new subjects. Fork the repository, make your change on a branch, and
open a pull request; [CONTRIBUTING.md](../CONTRIBUTING.md) explains the steps, the project rules
and the contributor terms (contributions are licensed like the project, plus a license that lets
the author include them in the paid package).

---

## 19. 使用的组件 / Built with

- **[PDF.js](https://mozilla.github.io/pdf.js/)**（Mozilla）：PDF 阅读器 / the PDF viewer
- **[ECDICT](https://github.com/skywind3000/ECDICT)**：离线英汉词典 / the offline English–Chinese dictionary
- **[markdown-it](https://github.com/markdown-it/markdown-it)**：笔记预览 / the notes' preview
- **[KaTeX](https://katex.org/)**：预览中的数学公式 / maths in the notes' preview
- **numpy / scipy / sympy / matplotlib**（`science` 组 group）：章节脚本中的数值计算、符号运算和绘图 / numerics, symbolic maths and plots in chapter scripts
- **pypdf / pypdfium2 / rapidocr / onnxruntime / reportlab / cryptography**：读取 PDF、扫描件 OCR、写入文字层、打开加密的出版社 PDF / reading PDFs, OCR for scans, writing text layers, opening encrypted publisher PDFs
- **optiland / rayoptics**（可选 `optics` 组 optional group）：光学示例的镜头设计 / lens design for the optics example

所有第三方组件及其许可证：[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
All third-party components and their licenses: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
