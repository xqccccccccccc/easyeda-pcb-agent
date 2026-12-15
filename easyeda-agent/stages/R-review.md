# R 门对抗审查（R3 / R4 / R5，全新 reviewer 实例）

- 独立 subagent，只读本文件 + `00_设计规格.md` + `run.json` + 被审查阶段的报告（R3 读 02/03；R4 读 04 及网表证据；R5 读 05 及 PCB/DRC 证据）+ 必要证据文件。
- 目标：**找错，不是背书**。逐条核对规格与验收标准；对计数/声明抽查证据（读 evidence 文件或跑只读查询即可，不要重跑整条流程）；发现假设与规格冲突、未核实的关键参数、遗漏的验证项。
- R3 审查方案选择、最坏情况计算与选型；R4 审查原理图网表 vs 设计意图逐引脚（元数/脚数/网数、悬空、短路、ERC）；R5 审查 PCB 连通性与约束（焊盘网络双向、铜层实际连接、DRC、DFM 关键项、高压/热要求）。
- 输出 `90_R3_审查.json` / `91_R4_审查.json` / `92_R5_审查.json`：`{ "verdict": "PASS|FAIL", "round": N, "mustFix": [{"item","evidence","why"}], "notes": [] }`。
- 只有 PASS 才能进入下一阶段；FAIL → 根会话把 mustFix 交给对应 engineer worker 修复，再派**全新** reviewer 重审。
- 不向用户提问；不确定的项写进 mustFix/notes，由根会话按假设裁决。
- Token：只读摘要与必要证据；输出 ≤30 行；不把原始大 JSON 贴进输出。
