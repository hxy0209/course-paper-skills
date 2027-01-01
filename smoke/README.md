# Windows 联调样例　两跳存储转发

图1提供自绘的可编辑 SVG。图2提供理论数据和候选图型，等待本地 EditaPlot 提案、用户确认及 Origin 出图。离线复算只用 Python 3 标准库，无需安装 Origin。样例不含真实论文，也不含已确认方案、OPJU 或正式导出。

## 1　复制到新目录并离线复算

在解压后的包根目录打开 PowerShell，确认当前目录下有 `smoke` 文件夹。复制执行以下命令。若电脑使用 `python` 启动 Python 3，把 `py -3` 换成 `python`。

```powershell
$work = Join-Path $HOME ("CoursePaper-smoke-" + [guid]::NewGuid().ToString("N"))
Copy-Item -LiteralPath .\smoke -Destination $work -Recurse -ErrorAction Stop
Set-Location -LiteralPath $work -ErrorAction Stop
Get-Location
py -3 -B .\recompute.py --check
```

末行以 `PASS` 开头表示两份 CSV 的内容与复算结果逐字节一致，图2的表头、单位、路径及作图表 SHA-256 也相符。检查全程只读。若失败，先核对原包、副本和换行符，避免用表格软件重新保存 CSV 或直接改写摘要。可选运行 `py -3 -B .\recompute.py --out .\recalculated`，单独导出两张复算表。目标目录已存在时脚本会停止。

## 2　对照数值和图意

示例只发送一个1200 B的分组。中继收齐全部9600 bit才开始下一跳。两跳速率相同，处理和排队时延均为零。以 Mbit/s 为速率单位时，每微秒可发送的比特数就是速率的数值。两跳发送时延合计为19200除以该数值，单位为 µs。总传播时延固定为500 µs，只加一次。

| 每跳速率（Mbit/s） | 传播时延（µs） | 两跳发送时延（µs） | 合计校核（µs） |
| ---: | ---: | ---: | ---: |
| 10 | 500 | 1920 | 2420 |
| 100 | 500 | 192 | 692 |
| 1000 | 500 | 19.2 | 519.2 |

只把 `delay-stack.csv` 交给堆叠柱图。原始表 `delay-raw.csv` 保留单跳明细和合计。三组数据均为确定性理论计算，无误差条。重点检查最高速率下的19.2 µs小段是否可辨，并确认三个柱高分别等于合计值。

## 3　在工作副本中调用本地 Codex

在本地 Codex 打开上一步 `Get-Location` 打印的新目录。将下面整段作为任务发给 Codex。不要在 PowerShell 中执行这段文字。

```text
请用 $course-paper-workflow 调度 $format-course-paper，只在当前联调副本处理 figure-index.json 的 F01 和 F02，保留源文件，不安装软件、不处理真实论文。

先用 Python 3 执行 recompute.py --check，调用总流程的 check_figures.py 按交接阶段核对清单。若数据检查失败，暂停 F02 并说明原因。检查 F01 的 two-hop.svg 在 84 mm 栏宽下是否清晰，核对两个箭头、等速 R、中继收齐后转发、两跳总传播时延 500 µs，以及汉字宋体、西文和数字 Times New Roman。

对 F02 调用 $editaplot，读取 delay-stack.csv 和候选模板 stacked_bar，生成并展示本次真实数据提案。请逐项说明绘图目的、类别顺序、两列堆叠分量、单位、图例、坐标轴和误差条设置，明确总时延只作校核。将提案与本次输入和图号对应，停在确认步骤等我答复。样例、清单和这条指令都不构成对提案的确认。

仅在我确认这份具体提案后，按工具流程冻结方案，调用真实 Origin 或 OriginPro 出图。在当前副本的新输出目录保留 OPJU、冻结方案、正式导出和回读证据。重开工程核对分量、顺序、总柱高和导出效果，检查中文图例、字体和小段可见性。支持时另导真矢量 SVG。另存回传清单，补记实际 output_dir、工程和核验依据，逐图说明通过项与未验证项。缺工具、缺授权、模板不兼容或回读失败时如实说明，继续可独立完成的检查，不用占位文件或其他引擎代替正式成果。
```

图1缩印效果、图2实际出图和工程回读需在相应环境中分别核验。这个样例没有 Word 稿，无法据此判断正式论文的嵌入和 PDF 效果。
