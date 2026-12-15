# easyeda-agent

嘉立创EDA 许愿式开发 Agent 的工作目录与运行档案。启动提示词见 [AGENT_PROMPT.md](AGENT_PROMPT.md)(触发词 `/pcb`)。

## 环境现状(2026-12-14 核对)

- easyeda-cli skill 已安装:`C:\Users\XIAOGEGE\.claude\skills\easyeda-cli`
- 本机为嘉立创EDA 专业版桌面客户端,CLI 桥接可用;具体版本以 worker 执行 `doctor` 输出为准,新建、恢复或涉及 EDA 操作的任务在 S0 重新检测,纯文档修改不重复检测
- 校验工具:`tools/pcb_release_check.py`(确定性发布门:ERC/DRC 0 错误、原理图↔PCB↔intent 逐引脚双向一致、实际铜连接、板框、7 层 Gerber、同版本与必需文档;涉及固件时另核构建/测试/GPIO/接口/安全启动及源码包和二进制哈希,退出码 0 才 PASS);`tools/test_pcb_release_check.py`(其单元测试)。S6 必须跑该脚本,`READY_FOR_PROTOTYPE` 唯一机器判据;换模型不降低此门槛。
- 高压门:`tools/hv_geometry_check.py` + `tools/test_hv_geometry_check.py`。所有项目必须声明适用性及实际理由；适用时由当前项目规则、全网络分类和最终几何逐配对复算 clearance/creepage，报告须与放行时复算一致。工具不含任何项目电压/间距基准，manifest/设计意图/全部审计的项目名与版本一致，最终 PCB 源、派生几何与规则包 SHA256 绑定；需要 `tools/requirements-hv.txt` 中的 Shapely 依赖，缺失时高压项目阻断而非跳过。

## 目录约定

- `projects/<项目名>/run.json` —— 运行清单(单一事实源),`/pcb continue` 的恢复依据
- `projects/<项目名>/changes/<id>/change_impact.json` —— 局部修改的影响域、基线、运行/复用/失效清单;未生成前不得派发修改 worker
- `projects/<项目名>/` —— 各阶段 REPORT、`scripts/`(复用脚本)、`notes/`(API/器件速记)、`evidence/`(原始大数据)、`backups/` 版本备份
- `stages/C-change.md` + `stages/S0-env.md` … `stages/S7-deliver.md` + `stages/F-firmware.md` + `stages/HV-safety.md` + `stages/R-review.md` —— 变更分流与分阶段清单,worker 按需只读自己那份
- `WORKER_TEMPLATE.md` —— 根会话派发 worker 的填空模板(≤30 行,prompt 只给路径)
- `deliveries/<项目名>/<版本>/` —— 最终交付物
- `.eda_tmp/` —— 临时脚本,可随时清理,不放任何交付物

## Token 纪律(v3,摘要)

- 大结果落盘不进上下文;脚本只打印 ≤30 行摘要;报告 ≤100 行含计数表+证据路径
- worker 只读阶段文件+`AGENT_PROMPT.md` 第 6 节+`run.json`+输入物,不通读全量提示
- 复用 `scripts/` 与 `notes/`;模型分级(计算/审查/验证用强模型,机械执行可用便宜模型)
- 详见 `AGENT_PROMPT.md` 第 7 节。省 token 不得跳过验证或证据。

## 历史项目

- **NE555-BLINK-VALIDATION**:流程验证项目,Rev.A 已交付。
- **IN12-CLOCK**:2026-12 session-e45b5885 遗留,**不可下单使用**。复盘结论:该会话在根会话内联执行全部 EDA 操作(1200+ 工具调用、31 次上下文压缩、40 轮 goal),原理图密脚区经 7 轮"手术"改坏网表;PCB 焊盘从直排改圆周排列后未重新布线,铜走线仍连旧焊盘,用户判定整板不可用。教训已固化为 `AGENT_PROMPT.md` v2:第 2 节编排铁律(根会话只指挥)、第 6 节硬禁令(密脚改动/写入即验网表/pad 变更整板重布/PAD_NET≠铜连接/备份强制)。该项目的 deliveries 仅作反面教材留存,重做时新建 Rev.F+ 或全新工程。
