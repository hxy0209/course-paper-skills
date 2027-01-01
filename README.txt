课程论文工作流 Windows V2.2.0
2027-01-01  |  当前用户安装  |  支持从 V2.0.0 或 V2.1.0 升级

建议将 CoursePaperSkills-Windows-v2.2.0.zip 放到 本地独立工具目录 ，单独解压。已有论文、课程模板、文献和旧版安装包保留原位置。完整升级包同时支持新装。

怎样开始

1. 交给本地 Codex 时，发送 01-Install-with-Codex.txt 的安装指令。手动安装也可以，完整解压后进入含 manage.py 的目录，双击 Install.cmd，核对计划后按 Y。Windows 原生 Python 3.10 或更高版本即可运行离线安装器。
2. 阅读 02-Use-in-Codex.txt 选择日常调用方式。新建对话可核实五个入口是否已识别。若界面缓存了旧项目，请刷新技能列表并核对实际路径。
3. 正式仿真图需要独立的 EditaPlot 和本机 Origin/OriginPro。03-Origin-Setup.txt 含单独的接入步骤，不需要安装第二套课程模块。04-Figure-Test.txt 含联调指令。先复制样例到独立目录，禁止在安装包里直接绘图或改表。
4. 如果本轮只升级规则，执行第一项即可。对桌面软件的检测、真实制图、论文排版和最终复审要分别报告。

五个模块安装到 %USERPROFILE%\.agents\skills\ 的同名子目录

course-paper-standards   统一 S07A 期刊图与中文 SVG、S07B 仿真图与工程证据
course-paper-research    查原文和图注、核改绘条件、中文绘图、计算与数据交接
format-course-paper      本地调度 EditaPlot，按模板处理 SVG、Word、MathType 和 PDF
course-paper-review      只读核图源、数据、可编辑工程和最终页栏
course-paper-workflow    统一分派和接收结果，提供只读图件清点工具

默认高效研究模式，可切换深度讨论。独立审稿保持只读。旧稿只改授权位置，不会因升级自动重画或重排。
网页版与 Windows 使用同一套规则正文。为了本地菜单兼容，安装器仅在 agents/openai.yaml 中去掉 API 这一产品标记。清单同时校验原件和适配文件。

离线安装及校验

在解压后包含 manage.py 的目录打开 PowerShell，依次运行下列命令。每条成功后再运行下一条。没有 py 启动器时可换成已验证版本的 python。

py -3 -I -B -X utf8 .\manage.py plan
py -3 -I -B -X utf8 .\manage.py install
py -3 -I -B -X utf8 .\manage.py verify
py -3 -I -B -X utf8 .\manage.py doctor

plan 仅读取清单、校验安装包和检查冲突。install 按目录更新并备份。verify 应显示 48/48、5/5、4/4。doctor 仅清点可见的程序、工具和注册项。当前 Python 缺模块不代表排版或绘图的专用环境缺模块。请分别核实。
共享规范 references/standards.md 的 SHA-256
cfc5041c4d5b7256c10e43c56598323978addadccd572d52bd8be51f205e8314
图件规则 references/figures.md 的 SHA-256
f70fec1a9f6fcd6d18e4eca8f6a4a5f56d9731bf634430e00890fbc072095a78

备份与恢复

已知的原版会先备份到 %USERPROFILE%\.course-paper-skills\backups\ 下的独立目录，再替换。内容一致时跳过。自定义修改、同名副本或校验冲突会保留原件并报告。不要在 skills 内保留另一套可触发的未停用副本。安装器不修改其他技能、论文、软件、系统环境或注册表。
如明确要撤销本次安装，在本版本解压根目录运行以下命令，将“本次备份编号”替换为本次实际编号。请勿照抄旧安装的编号。

py -3 -I -B -X utf8 .\manage.py restore 本次备份编号

仅在备份与当前内容均符合记录时恢复。恢复后本次备份编号不能重复使用。还原范围限本安装器管理的模块，与外部 EditaPlot 和 Origin 无关。

内容边界

压缩包内含五模块的48份资源、离线安装器、说明、清单和两组可复算样例。未捆绑论文全文、第三方程序、Origin 工程、字体或许可。使用其他课程的模板时按本课要求重新适配。V2.0.0 曾做过的 Word 测试不等于 V2.2.0 已在本机完成实测。
