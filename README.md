# Course Paper Skills · 课程论文工作流

> **💬 作者的碎碎念**
>
> 你有没有遇到过这样的情况？一门与你未来研究方向几乎毫无关联的课程，却需要你花费大量时间完成一篇像模像样的课程报告。
>
> 直接让 AI 生成吧，从内容到排版都透露着一股浓浓的“AI 味”。自己从头开始写吧，又觉得实在没有必要在一门水课上投入这么多时间和精力。
>
> 于是，便有了这套专门为工科水课撰写完整课程报告的 Skills 工作流。
>
> **尤其适用于那种上课才公布题目、要求当堂完成、下课前就得交报告的情况（别问，问就是亲身经历）。**
>
> 说来也有点好笑，为了能够少花一些时间写水课报告，作者反而花了大量时间研究如何让 AI 写好一篇水课报告，甚至一度纠结于表格里的一个分式为什么比旁边的数字大了一圈。
>
> 作者深知，随着 AI 能力的不断提升，这套 Skills 迟早也会被 AI 本身所淘汰。或许在不久的将来，只需要一句简单的提示词，就能完成这个项目目前所做的全部工作。
>
> 不过，既然现阶段还做不到，那就先给自己图个方便吧。
>
> **毕竟，AGI 可以慢慢等，水课的 DDL 可不会等人。**
---

**Windows V2.2.0** · 5 个核心技能 · 48 份资源 · Python 3.10+

适合从课程题目、已有稿件或教师模板出发，做文献核实、推导检查、双栏排版、科研制图和独立复验。支持综述、理论分析、仿真和实验报告。每门课单独指定模板和验收要求，不沿用其他课程的页数、身份信息或实验设置。

## 模块与入口

|入口|职责|
|---|---|
| `$course-paper-workflow` | 按实际任务调度四个模块，保存交接和待确认事项 |
| `$course-paper-standards` | 共享规范 S01–S09、图件来源和项目记录 |
| `$course-paper-research` | 英文原始资料、主张与证据、推导、复算及写作 |
| `$format-course-paper` | Word 模板、MathType、题注、引用与正式导出 |
| `$course-paper-review` | 按课程要求独立、只读、深度复核 |

```mermaid
flowchart LR
 A[课程要求和模板] --> B[检索与原文核实] --> C[推导及数据验证]
 C --> D[图件和 Word 副本] --> E[PDF 与结构检查] --> F[独立审稿]
 F -->|发现问题| D
 F -->|证据齐全| G[交付和摘要校验]
```

## 安装和验证

从私有仓库的 Releases 获取同版本安装 ZIP 和 .sha256，或检出正式标签。使用 Windows 原生 Python 3.10 以上。推荐给排版和绘图分别配置环境。完整解压后在含 manage.py 的根目录运行，也可双击 Install.cmd。

```powershell
$zip = 'CoursePaperSkills-Windows-v2.2.0.zip'
if ((Get-FileHash $zip).Hash -ne ((Get-Content "$zip.sha256" -Raw).Trim() -split '\s+')[0]) { throw '摘要不符' }
Expand-Archive -LiteralPath $zip -DestinationPath .\new-install
Set-Location .\new-install\CoursePaperSkills-2.2.0
py -3 -I -B -X utf8 tools/check_versions.py
py -3 -I -B -X utf8 manage.py plan
py -3 -I -B -X utf8 manage.py install
py -3 -I -B -X utf8 manage.py verify
py -3 -I -B -X utf8 manage.py doctor
py -3 -I -B -X utf8 tools/regression.py
```

若 py 不可用可替换成 Python 可执行文件。离线安装器只用标准库。安装至当前用户 `%USERPROFILE%\.agents\skills`，不会安装商业软件或更改全局配置。本地菜单配置按清单适配。核对 48/48、入口 5/5、模块连接 4/4。新开 Codex 对话，通过技能选择器查看名称并核对实际读取位置。源码目录不是第二个有效安装。安装前未发现入口属于预期。

需要完整检查时在专用解释器中准备 PyMuPDF、numpy、python-docx、lxml、olefile、PyYAML。来稿转换另需 Pandoc。运行 `tools/regression.py --assets` 增测图框和书签。测试在新临时用户目录执行，终端打印其位置。专用目录只用于本次测试，检查完可送回收站。两组教学数据与脚本在 smoke 和 simulation，详见 04-Figure-Test.txt。缺少正式 Origin 工程时 --returned 应报错。

## 更新、卸载和恢复

在独立目录获取下一正式版本，先运行 `tools/check_versions.py --online`，再按 plan、install、verify、doctor 顺序执行。只识别已登记快照，自定义或更新的副本要先对照文件清单。不要强制替换。保留每次安装打印的编号。安装记录在 `%USERPROFILE%\.course-paper-skills\backups`。

在执行那次安装的同版本目录运行 `py -3 -I -B -X utf8 manage.py restore 备份编号`。全新安装的回滚等同卸载，升级的回滚将恢复上版。仅在当前安装、备份、记录都匹配时执行，编号不可重复使用。若备份已清理或有个人修改，请先归档现状，在新目录获取需要的正式标签，逐项比对后再处理。不得删除技能父目录。

```powershell
gh repo clone hxy0209/course-paper-skills restored-paper-skills
Set-Location restored-paper-skills
git switch --detach v2.2.0
py -3 -I -B -X utf8 tools/check_versions.py
py -3 -I -B -X utf8 manage.py plan
```

## 在 Codex 中调用

- `$course-paper-workflow 使用本课模板，高效研究模式，从选题、证据核实到排版复验。`
- `$course-paper-research 深度讨论模式，先核对资料，再讨论研究问题和指标。`
- `$format-course-paper 只处理指定排版问题，保留原件及有效公式，重新导出并逐栏对照。`
- `$course-paper-review 独立只读审稿，按页栏列出证据、风险和未验证项。`
- `$editaplot 对已核实的 CSV 生成提案，集中确认后使用 Origin 实机绘图。`

默认高效研究模式按已有授权连续推进，遇到证据缺失、科学含义冲突或必须确认的方案再集中讨论。深度讨论模式按选题、材料、推导与方案等节点交流。综述不强加仿真。先读英文原文并核对 DOI、版本、页码及支撑关系，兼顾近期研究和奠基工作。区分仿真与实测，写作采用连贯论证，按本课要求设置摘要、关键词和书目体例。

## 正式制作

1. 识别本课 Word 模板及章节、分节、页眉页脚和双栏。保存基线摘要，在副本上排版。保持图题同栏同页、跨栏表靠页首或页尾、书目按模板悬挂缩进。先核对引文与条目，再检查书签、域及实际点击落点。
2. 用桌面 Word 和可用的 MathType 对代表性样稿验证。审核映射后才批量转为 Equation.DSMT4。保留既有对象，检查独立、行内及表内分式尺寸、上下标、右侧编号、对象流与实际编辑重开。结构通过不等于编辑可用。
3. 结构图按原文图号和许可改绘或独立绘制，保留中文宋体、西文 Times New Roman 及可编辑矢量分组。题注采用规定的上标和英文标题大小写。禁止以截图封装 SVG。
4. 对结果图核实 CSV 和统计口径，EditaPlot 分析实际数据，多幅提案集中确认一次。逐项冻结、独立 Origin 冒烟、能力探测、正式制图和验证。保留 OPJU 和 PNG、PDF、TIF，另核 SVG 支持。关闭后在副本独立重开工程，验证对象、数据联动和重新导出。详见 03-Origin-Setup.txt 和各模块 references。
5. 核验 WINWORD.EXE，按打印质量导出。用 inspect_docx.py、check_references.py、compare_docx.py 及 scan_pdf.py 在新目录检查。再用新增脚本按图框检测，逐页逐栏查看，并归档源文件、输出及摘要。详见 [验收示例](docs/verification.md)。

## 外部依赖和许可

以下是核对时的官方 main 快照，两个项目均未见非预发布的稳定 Release。分支状态会改变，不自动覆盖已验证的独立安装。

- [word-mathtype-docx](https://github.com/Sun-Lebs-For-DeepOM/word-mathtype-docx/tree/0998f70abaa95efd734b47f1e3a35156619dbf0b) · 0998f70abaa95efd734b47f1e3a35156619dbf0b · MIT。按 INSTALL.md 在专用 Python 3.11+ 环境核实 Word、MathType、MCP 根目录及辅助工具。本地适配器可能独立提供转换接口，先核对再升级。
- [EditaPlot](https://github.com/hang-jin/editaplot/tree/3ecf98224454342c7e4951ac031c6acc1d58852d) · 3ecf98224454342c7e4951ac031c6acc1d58852d · runtime 0.1.0，Apache-2.0，另核资产声明。使用完整项目、Windows x64、独立 CPython 3.11/3.12 及授权 Origin。按官方要求运行 setup、doctor。Origin 2027 需逐项能力探测，不能只依赖版本号或冒烟结果。

本项目不分发上述仓库、环境、商业软件、字体或许可，不为自有代码新增开源授权。

## 常见问题

- 本机版本与官方快照不同怎么办？先比较入口、脚本、Git 记录和适配器。EXTERNAL_UNVERIFIED 表示入口不能直接证明提交身份。不要自动替换。
- 导出后图模糊怎么办？核实内嵌 SVG 和兼容预览，不全局删除 VML，避免损伤公式。对照 Word 重开前后和 PDF 实际图框。
- Word 默认关联到其他软件怎么办？显式启动 Microsoft Word 的独立进程，核实进程身份，保持现有系统关联。
- 为什么安装校验失败？检查是否完整解压、是否混用版本或改写换行。不要关闭校验。新增版本需同步资源、安装适配摘要、旧版指纹和发布清单。

## 版本记录

V2.2.0 新增插图、公式尺寸与书签检查，兼容已识别的 V2.1.0 和更早快照。参阅 [变更记录](CHANGELOG.md)。
