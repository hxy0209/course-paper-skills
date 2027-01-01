# 专项验收

在仓库根目录用配好依赖的解释器运行。只读可信输入，输出目录必须是新路径。

    python -I -B -X utf8 skills/format-course-paper/scripts/check_assets.py new.docx results --baseline old.docx --pdf new.pdf --regions regions.json
    python -I -B -X utf8 skills/format-course-paper/scripts/inspect_docx.py new.docx inventory.json
    python -I -B -X utf8 tools/regression.py --assets

regions.json 示例为 [{"page":1,"rect":[60,100,270,225]}]。一基页码、未旋转 PDF 左上角原点、单位磅。仅圈选图框。分栏留白检查使用 scan_pdf.py 自己的区域格式，不能混用。

## 如何判断

- NO_FLAGS 仅表示自动检查没有触发提示。REVIEW 返回 1，请结合课程模板核图层、像素、图形内部栅格和编号。异常中止必须排查。未提供 PDF 时没有 PDF 结论。
- 主文档行内 SVG 与 PNG 预览逐图核对。预览低于 300 PPI、内嵌位图、可疑 VML、书签缺失或公式高度异常均需复查。英文字母、中文和数学符号需结合图形查看实际字体。
- --max-height 仅用于提示行内和表内对象的外框高度，默认 25 磅，不是强行缩小字号的门槛。用本课独立、行内、表内的同一分式小样对比显示尺寸。若某一类偏大，核查模板、字号定义、对象缩放和预览基线。按授权调整副本，重开再验。
- 审稿先独立核对来源与式号，再查看机器报告。结构、PDF 显示和桌面可编辑性分别记录 PASS、FAIL、NOT_VERIFIED 或 N/A。包含字体对象、路径或工程文件不能单独证明可编辑。
- 版本维护时从已核实的上一版清单提取原件和安装适配两套摘要，核对更新范围，再更新 manifest.json、manage.py 及 SHA256SUMS.txt。使用独立克隆和下载包复验，不上传验收工作目录。

从已校验的标签在无同名产物的目录运行 python -I -B -X utf8 tools/build_release.py。按清单白名单、排序和固定时间生成 ZIP 及 SHA-256，不打包工作目录或本机扩展。
