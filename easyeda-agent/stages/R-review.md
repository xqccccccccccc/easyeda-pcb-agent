# R 门对抗审查（R3 / R4 / R5，全新 reviewer 实例）

- 独立 subagent，只读本文件 + `00_设计规格.md` + `run.json` + 被审查阶段的报告（R3 读 02/03；R4 读 04 及网表证据；R5 读 05 及 PCB/DRC 证据）+ 必要证据文件。
- 局部变更另读 `change_impact.json`，只重跑受影响的 R 门并核对“运行/复用/失效”划分；发现漏判影响时写入 `scopeExpansion`，由 orchestrator 更新计划并失效下游后再派全新 reviewer。未受影响且证据有效的 R 门不重派背书。
- 目标：**找错，不是背书**。逐条核对规格与验收标准；对计数/声明抽查证据（读 evidence 文件或跑只读查询即可，不要重跑整条流程）；发现假设与规格冲突、未核实的关键参数、遗漏的验证项。
- R3 审查方案选择、最坏情况计算与选型；R4 审查原理图网表 vs 设计意图逐引脚（元数/脚数/网数、悬空、短路、ERC）；R5 审查 PCB 连通性与约束（焊盘网络双向、铜层实际连接、DRC、DFM 关键项、高压/热要求）。
- 高压适用时另读 `stages/HV-safety.md`：R3 核对项目环境、绝缘条件、最大电位差、规则来源及 hazardous 配对完整性，禁止套用其他项目限值；R4 核对原理图/几何全网络分类和实际电路与计算一致；R5 核对最终几何对象、板面/槽孔、单位、导出误差及独立 clearance/creepage 结果。reviewer 意见不能替代检查器复算。
- 输出 `90_R3_审查.json` / `91_R4_审查.json` / `92_R5_审查.json`：`{ "verdict": "PASS|FAIL", "round": N, "mustFix": [{"item","evidence","why"}], "scopeExpansion": [{"stage","reason","invalidateDownstream":true}], "notes": [] }`。
- 只有 PASS 才能进入下一阶段；FAIL → 根会话把 mustFix 交给对应 engineer worker 修复，再派**全新** reviewer 重审。
- 不向用户提问；不确定的项写进 mustFix/notes，由根会话按假设裁决。
- Token：只读摘要与必要证据；输出 ≤30 行；不把原始大 JSON 贴进输出。
