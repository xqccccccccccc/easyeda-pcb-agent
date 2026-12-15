# S6 G1–G6 硬校验门（verifier，独立于建造者）

任何一项失败 → 必改清单回退；修复后从头复验受影响链路。每项结果写入《验证报告》并附原始输出或文件路径。verifier 必须独立读取最终导出文件复核，不能只信前阶段报告。
局部变更另读 `change_impact.json`：实际工程、固件或制造输出变化后必须针对最终版本重跑机器放行门，但不重复派发未受影响的 S0–S5 worker；verifier 可复核哈希后复用未变化的原始证据。纯文档文字修正不触发 EDA 与 S6，若属于冻结交付包则只重做文件一致性及哈希记录，不改变原设计验证结论。

- **G1 规格、资料和计算**：规格表、设计依据、计算表完整；关键参数均有来源；无未核实关键器件、未解决手册冲突或安全阻塞项。
- **G2 原理图与 ERC**：从最终保存文件重新导出网表，与"设计意图引脚-网络矩阵"逐引脚比较；元件数、引脚数、网络数一致；无意外悬空、单端网络、短路、漏接电源或错误 No-Connect；ERC 错误 0，警告均有处置。
- **G3 封装与 PCB 连通性**：四列引脚映射全部通过；MPN 与 BOM、符号、封装一致；从最终 `.epcb2`/PCB 网表读取**所有焊盘网络**，与最终原理图网表双向比较（不能只查"出现过"的焊盘）；未连接 0、意外短路 0、器件全部位于板框与机械约束内；不能用 PAD_NET 标签代替实际铜连接检查——必须同时检查走线、过孔、铺铜连接和孤岛。
- **G4 DRC 与设计约束**：DRC 达到明确完成状态且错误 0；`state: failed`、`totalCount > 0`、结果为空或中断都不能因 `failedItems: 0` 判通过；另行检查高压/大电流/热/返回路径/天线等通用 DRC 无法证明的设计约束。
- **G4-HV 高压（按项目适用性）**：另读 `stages/HV-safety.md`。所有项目必须有 `safety.high_voltage.applicable` 及项目实际理由；适用时独立复算最终几何的逐配对 clearance/creepage，分类、规则、对象、板面、最终 PCB 源或派生哈希不完整均为 FAIL/BLOCKED，DRC=0、AI 审查或手填报告不能替代。
- **G5 DFM、Gerber 与钻孔**：按目标板厂规则 DFM（线宽/线距、环宽、孔到铜、孔到孔、板边间距、阻焊桥、丝印）；重新导出最终 Gerber/钻孔，确认非空、时间戳、版本正确；独立查看铜层/阻焊/丝印/板框/钻孔，核对板框闭合、孔数量/孔径、槽孔、极性与 1 脚标记；检查铺铜孤岛、未连接铜皮、意外热焊盘隔离；生产文件不能只用 EDA 截图替代。
- **G6 同版本交付与可复验性**：原理图、PCB、BOM、网表、Gerber、钻孔、坐标、装配图同一最终版本；BOM 每个采购件有 MPN/立创编号、封装、关键额定值，替代料单独复核；全部自动步骤完成（仍需用户在 GUI 手动改线/加器件/同步则不得过 G6）；提供首板 bring-up 顺序、限流/防护、测试点、预期测量值；实物未测明确写"待首板实测"。
- **G6-FW 固件（适用时）**：最终 GPIO 与网表无差异，接口时序、上电/复位/掉电与安全启动检查通过；固件构建成功且测试 `total>0 / failed=0`；源码包、二进制、构建和测试证据与最终版本绑定，SHA256 一致。GPIO 不变但功耗、热、EMC 或安全控制行为变化时必须扩围硬件验证。
- 报告：`06_验证报告.md`（≤120 行，逐门 PASS/FAIL + 计数/差异摘要 + 证据路径）；原始输出存 `evidence/`。
- 收工更新 `run.json` 的 `stages.S6`。

## 机器放行门（唯一 READY 通道，任何模型不可绕过）

1. 在 `deliveries/<项目>/<版本>/` 下由**脚本**生成（读取最终导出文件，禁止手填估算）：
   - `design_intent.json`：`{"project","version","components":{"<位号>":{"pins":{"<引脚号>":"<网络名>"}}},"manufacturing":{"board_width_mm":..,"board_height_mm":..},"safety":{"high_voltage":{"applicable":true|false,"reason":"当前项目依据",...}}}`；适用时完整字段见 `stages/HV-safety.md`，所有限值来自当前项目规则，checker 无默认间距。
   - `verification/schematic.json`：`{"project","version","components":{...同上 pins...},"erc":{"state":"completed","errors":[],"warnings":[]}}`
   - `verification/pcb.json`：`{"project","version","components":{...},"copper_connectivity":{"method":"eda_copper_graph" 或 "eda_drc_and_copper_graph","unconnected":0,"shorts":0,"tracks":N},"mechanical":{"width_mm":..,"height_mm":..,"outline_closed":true}}`
   - `verification/drc.json`：`{"project","version","state":"completed","totalCount":0,"failedItems":0,"violations":[]}`；所有审计的 `project/version` 必须与 manifest 和设计意图完全一致。
   - 涉及固件时，`design_intent.json` 增加 `firmware:{required:true,source_artifact,binary_artifact,source_sha256,binary_sha256}`，`audits` 增加 `firmware`，并由实际构建/测试输出生成 `verification/firmware.json`：`{project,version,state,source_sha256,binary_sha256,build:{state,errors:[]},tests:{state,total>0,failed:0},checks:{gpio_netlist:{state,differences:[]},interface_timing:{state,violations:[]},safe_startup:{state,violations:[]}}}`。
   - 高压适用时，从最终 PCB 生成规范化几何，分别记录最终源与派生几何 SHA256 并互相绑定，运行 `python <workspace>/easyeda-agent/tools/hv_geometry_check.py <交付>/design_intent.json --output <交付>/verification/high_voltage.json`，再将 `audits.high_voltage` 加入 manifest。只有工具报告 `status==PASS` 才能继续；FAIL/BLOCKED 均不得放行。
   - `release_manifest.json`：`{"project","version","design_intent":"design_intent.json","audits":{"schematic":"verification/schematic.json","pcb":"verification/pcb.json","drc":"verification/drc.json"},"gerber_dir":"gerber","required_docs":[...],"required_artifacts":[...]}`
   - `gerber/`：GTL/GBL/GTS/GBS/GTO/GKO/DRL 七个非空文件。
2. 运行 `python <workspace>\easyeda-agent\tools\pcb_release_check.py <交付目录>\release_manifest.json --output <交付目录>\verification`，记录退出码；`<workspace>` 由当前会话实际工作目录解析，不得误用其他检出中的脚本。
3. 通过标准：**退出码 0** 且 `verification/release_report.json` 中 `passed == true`、`status == "READY_FOR_PROTOTYPE"`。高压适用时放行脚本会再次独立复算并要求审计与复算完全一致，不能只添加一个 `high_voltage` 附件或 `passed` 字段。结果路径写入 `06_验证报告.md`，并更新 `run.json` 的 `gates.S6`（state/exitCode/report）。
4. 不通过 → 按 report 的 `errors` 清单回退对应阶段修复后重新复验；禁止绕过脚本自行判定通过（模型口头确认无效）。审计 JSON 若与原始证据/脚本输出不一致，按 FAIL 处理。
