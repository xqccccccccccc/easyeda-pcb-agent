# F 固件实现与专项验证（firmware-engineer，适用时执行）

- 先读 `run.json`、`change_impact.json`（局部任务）、最终原理图引脚-网络证据和项目固件资料；只修改计划内功能，不顺手改硬件。
- 修改前备份源码并声明预期 GPIO、构建产物和测试计数；涉及批量重写时保留可重跑脚本。
- 完成实际构建与测试，测试必须 `total>0 / failed=0`；保存构建日志、测试日志、源码包和二进制，不虚构无法运行的测试。
- 核对最终 GPIO ↔ 网表差异、接口电平/时序、上电默认态、复位、掉电、看门狗与安全启动；发现硬件影响只写 `scopeExpansion`，由 orchestrator 扩围。
- 用脚本从实际产物生成源码包/二进制 SHA256 与 `verification/firmware.json`，字段及通过条件见 `stages/S6-verify.md`；禁止手填测试或哈希。
- 报告：`05F_固件报告.md`（≤100 行，含构建、测试、GPIO 差异、接口/安全启动计数和证据路径），收工更新 `run.json` 的 `stages.F`。
