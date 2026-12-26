# 学术汇报的逐页证据与原生编辑

参赛 Skill 名为 `academic-slide-evidence`，版本 1.1.0。加载 [SKILL.md](SKILL.md)，按 [GUIDE.md](GUIDE.md) 选择建页、局部编辑或换模板。文中示例全部为合成材料。仓库不含正式案例、白板或正式答案。

## 好任务

汇报人常要把同一份研究改成不同长度和面向不同听众的版本。一次很小的编辑也会断开图、脚注和原始读数之间的联系。例如，表格里的负温差若在转图或导出时丢掉负号，讲者就可能把结论讲反。另一个问题是换模板时误删限制条件，听众因此把一次观测理解成可推广的结果。

这套工具把需要复核的对象缩小到每页、每个图文对象和每处改动。使用者能从演示稿追到原图或原始行，也能从必留材料反查最终去向。

## 好作品

**输入与分工。** Agent 先读工单、论文、数据和旧稿，核对事实、取舍顺序、解释图表并写讲稿。程序从真实文件索引证据、编译计划、导出并检查。素材不足时标注边界。没有论文内容的示例接口不能生成真实科研结论。

正式运行时，技能目录为 `/skills/weekly-skill`。以 `/input/case.json`、task.md、material.json、artifacts/slide-workorder.json、target-template.pptx 和需要时的 starting-deck.pptx 为准。目录可覆盖。命令在技能根目录执行。

```sh
python3 -B scripts/inspect_case.py --input /input --work /app/work
# 阅读原材料和索引，按 SKILL.md 写 /app/work/plan.json
python3 -B scripts/build.py --input /input --work /app/work --out /app/output
```

1. **双向查证。** 以文件、原始定位和文字生成证据 id，保留文件哈希、原文片段及文字哈希。引用可以细到块和引文。数字匹配保留精度、百分号、负号和不等式。将数值格绑定到原始单元格或短引文，另绑单位，能发现整页数值都存在、却被填到另一组的情况。要求逐字保留的信息可指定原文和页码，检查实际页文或讲稿是否出现，并确认该页确实引用了来源。对必须保留的数据用 required、required_paths 或 required_prefixes 明示范围，逐项回查。对原稿各页记录目标页、保留或改写理由及正文与备注差异。
2. **模板与编辑。** 从目标 PPTX 的实际关系表读取母版和布局，按占位符 idx 绑定原生形状。目标母版、布局和主题按字节复用并回读检查。局部替换可指定原页、形状、原生表格单元格及唯一字符串。未改的备注正文、样式和页码字段默认保留。跨尺寸改编则显式选择目标槽位和原稿去向。原图等比例置入，表格原生可编辑。图表由同一份矩阵生成缓存和内嵌 XLSX，显式设置负值柱的反色选项。写盘后按形状 id 和真实引用，独立核对新图表的类别、系列、公式区域、数值缓存和工作簿，再核对原生表格及图片。
3. **导出与回退。** 以临时配置运行 LibreOffice Impress，渲染真实演示稿，检查页数、文本覆盖、可疑数字、空白字形、边界及重叠。PyMuPDF 缺失时用 Poppler，降级后须目视复查。另检查工单中的嵌套页数、时限、受众和常见输出字段类型。原始输入不改动，旧输出保存在 work/history。脚本校验后还须核对学术结论、讲稿时长、图内标注、模板细节和全部原始输出契约。

**可复用产物。** presentation.pptx、presentation.pdf、previews/page-NNN.png 和可选 contact.png 供演示与查看。result.json 保留原始根字段及 case_id。content_map.json 是逐页主张、来源、对象及备注，coverage.json 反向列出材料去向。plan.json、notes.md、timing.json、changes.json、checks.json、version.json 和 run.json 支持复算和回退。时间、页数、配色、字号由任务决定。无内置固定页数。

### 环境与最小示例

- 原生构建、索引和变更比较以 Python 3.9+ 标准库实现。模板和科学素材来自使用方。本包脚本为本作品代码，不内嵌第三方模板、字体、数据或可执行文件。只处理有权使用的本地文件。
- Linux 可从系统包安装 LibreOffice Impress、Poppler、字体发现工具和中文字体。通过系统 PATH 调用 soffice 或 libreoffice。PyMuPDF 用于 PDF 文本、图片裁取、逐页几何和像素检查，Pillow 用于联系表。离线环境先检查现有工具，不要求联网安装。仅合成示例需要 python-pptx 创建输入和独立读回。
- 本地实测 Python 3.12、python-pptx 1.0.2、PyMuPDF 2.3、Pillow 13.0.0 和 LibreOfficeDev 26.8。以下给出有安装权限时的示例，在虚拟环境中运行即可。

```sh
# Debian / Ubuntu，已有对应工具可跳过
sudo apt-get install libreoffice-impress poppler-utils fontconfig fonts-noto-cjk
python3 -m pip install "python-pptx==1.0.2" "PyMuPDF>=1.23" "Pillow>=10"
python3 -B examples/demo.py
python3 -B examples/demo.py --test
```

**示例输入**在 [examples/demo.py](examples/demo.py) 中构造。两页、60 秒，包含 −0.0123 mV 和 0.0600 mV 的合成残差、各条件仅一次读数的限制。脚本在新的临时目录创建输入、模板与页计划，调用真实生成器，回读演示稿并打印输出目录。

**示意输出节选**仅解释接口，完整输出由脚本现场生成。

```json
{"case_id":"SYN-DRIFT","status":"ok","slide_count":2,"total_seconds":60,"editable_source":"presentation.pptx","export_artifact":"presentation.pdf"}
```

## 好效果

以下均为本地合成回归验证，不代表平台固定案例的成绩。未在本地运行平台基础 Agent 和正式对照，也不推断节省工时。公开脚本的 `--test` 以相同模板、材料和计划为起点，每次改变一个条件，验证检查能否发现错误。

### 同一输入下的版本对照

将本版与本仓库 [1.0.0 的固定提交](https://github.com/hg1048596-pixel/academic-slide-evidence/tree/0ccceabfebd3b30cd089b537d9786af975cf9221) 分开存放，同一台机器用下面的命令重跑。旧版本目录应来自可信来源。程序针对每组核对输入文件与计划的 SHA-256，在临时目录保存两份真实 PPTX、PDF、预览和 comparison.json。

```sh
python3 -B examples/demo.py --compare ../academic-slide-evidence-v1.0
```

同一份两页合成报告，两版在无故障时都通过检查。再分别注入下列六种错误，保留相同的输入、模板、计划和导出环境供两版运行。以系统能否明确指出对应问题为判据。旧版六次均返回 ok，本版六次均返回 partial，保留产物并定位待改项。

| 单项变化 | 1.1.0 给出的具体线索 |
|---|---|
| 交换静态与负载两组读数 | 对应 B2、B3 与原始短引文不符 |
| 把 mV 改成 V | 图表缺少绑定的 mV 单位 |
| 把工单的 60 秒充当样本量 | 备注中的 60 缺少科研材料支持 |
| 工单在 constraints 中改为 3 页 | 计划仍为 2 页 |
| 契约指定 content_map 应是对象 | 实际为数组，指出字段路径 |
| 从图注删除必留的 Table A，保留引用 | 指定页缺少原文 |

以上是针对已知问题设计的回归测试。精确绑定需要作者标出原始值、单位和必留内容。不能从这六项推断其他错误的检出率、科学解释的正确率、平台得分或相对基础 Agent 的制作效率。

### 其他合成检查

| 本地检查 | 观察结果 |
|---|---|
| 示例重建与六种单项错误 | 页数错、时间超出、改写小数位分别标为部分完成。无来源、引文不匹配、重复占用槽位分别拒绝构建。恢复计划后 PPTX 哈希一致。 |
| 局部改字 | 将合成旧稿的 0.500 V 纠正为 0.0050 V，原字串样式、原图、图表和工作簿保留，未改页及其备注 XML 逐字节一致。实际 PDF 显示更正值。 |
| 中文换模板 | 4∶3 改为 16∶9，3 页共 120 秒。逐页核对 24 项必留定位、原图字节、页脚、可编辑表格与复算均值。未将板面温差外推到全年节电。 |
| 导出差异 | 测试中遇到中文可提取但预览缺字、带负号的柱形图在特定导入设置下显示失真。增加像素检查和明确负值设置后，复查实际 PDF、工作簿与图表缓存。另在内存中分别改动图表缓存、原生表格、公式和工作簿等共九处，逐次触发回读异常。 |

**适用边界。** 文字匹配不能证明统计解释、引用方向或跨图因果关系。未标记为强制的条目须人工复核，图像中不可读的数字不能还原。公式、动画、超链接、缺失字体、过密表格和复杂分组需核查，不能承诺跨软件逐像素一致。本地测试环境没有 fc-match，中文样例 PDF 实际使用替代字体，按页面渲染复查。报告缺图、证据冲突和运行失败时分别说明影响与仍可用的文件。程序自检通过后仍应查看最终 PDF 和原始演示稿。

