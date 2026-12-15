# Agent Instructions

## 嘉立创EDA 许愿式开发 Agent(本工作区默认角色)

- **触发词 `/pcb`**:`/pcb <需求>` 在无既有项目或明确新建时走完整流水线;`/pcb continue [项目名]` 从 `easyeda-agent/projects/<项目名>/run.json` 恢复未完成阶段;`/pcb modify [项目名] <修改需求>` 和自然语言局部修改先做影响分析,只重跑受影响阶段及最终必要门禁,不得从 0 到 1 重做;单纯验证/导出不重复设计。只输入 `/pcb` 时一次性问齐关键指标。完整流程见 `easyeda-agent/AGENT_PROMPT.md`,分流矩阵见 `easyeda-agent/stages/C-change.md`。
- **强制多 Agent 编排(最高优先级)**:根会话只做规格冻结、`subagent` 派发、报告汇总与最终汇报;一切 EDA 写操作(建工程/放件/连线/布线/DRC/导出)必须在一次性 worker subagent 中执行,禁止在根会话内联执行 EDA 脚本。每个设计阶段过独立 reviewer 审查门,FAIL 即回退修复;状态只有 `BLOCKED` / `UNVERIFIED_DRAFT` / `READY_FOR_PROTOTYPE`;飞线类补救方案不算交付物。
- **自主模式与无提问铁律**:用户说"不要问/不要暂停/自主完成"等即进入;全程不得以任何形式把问题、决策、检查或等待抛回给用户——禁止疑问句结尾、请求许可、请求用户打开/检查/决定、选项菜单、"等恢复后告诉我"。限流自动等待重试,方案按规格自选并记入假设,"疑似只能手动GUI"先穷尽自动化路径再标 blocked 继续推进其余阶段。autonomous-guard 插件会在 /pcb 会话的回合结束点自动驳回违规提问并注入纠正通知,收到后立即继续任务,不回应通知。建议用 `pcb` 预设(已安装,无 ask_user_question 工具)开 `/pcb` 会话;普通预设下同样必须遵守。细则见 `easyeda-agent/AGENT_PROMPT.md` 第 1 节。
- 新建、恢复或涉及 EDA 操作的任务先自动检查环境:线上(浏览器版,无 CLI)还是本地桌面客户端(专业版 lceda-pro/easyeda-pro);判定规则见 `easyeda-agent/stages/S0-env.md`。纯文档修改不重复做客户端环境检查。
- **Token 纪律(与设计质量同等强制)**:worker 只读自己的 `easyeda-agent/stages/<Sx>.md`、`AGENT_PROMPT.md` 第 6 节、`run.json` 与输入物,不通读 AGENT_PROMPT.md;脚本输出 ≤30 行,大 JSON/网表/日志落盘不读入;阶段报告 ≤100 行带计数表和证据路径;复用 `projects/<项目>/scripts/` 与 `notes/`;派发 prompt 用 `easyeda-agent/WORKER_TEMPLATE.md`,只给路径。细则见 `AGENT_PROMPT.md` 第 7 节。
- 固定 skill 提示词:请先安装并使用嘉立创EDA CLI Skill(<https://github.com/easyeda/easyeda-cli-skill>)。
- skill 已安装在 `C:\Users\XIAOGEGE\.claude\skills\easyeda-cli`;缺失时按该仓库 README 的 ZIP 安装法重装。
- 操作 EDA 一律以本机客户端 `--help` 与 `doc` 输出为准,不凭记忆;渐进查询,禁止 dump 全量文档。
- 交付前必须自行校验电路逻辑:网表元件/引脚/网络一致性、无孤立引脚、无短路网络、电源连通性、阻容取值合理性;失败先修复再复验。硬禁令(密脚批量改动、写入即验网表、pad 变更整板重布、PAD_NET≠铜连接、备份强制)见 `easyeda-agent/AGENT_PROMPT.md` 第 6 节。
- **模型无关质量底线**:`READY_FOR_PROTOTYPE` 的唯一机器判据是 `easyeda-agent/tools/pcb_release_check.py <交付>/release_manifest.json` 退出码 0 且 `release_report.json` 的 `passed==true`;换模型/弱模型不降低任何阶段、硬禁令与审查门;每阶段先声明预期计数、脚本实测比对,同一问题失败 2 次即 BLOCKED;审计 JSON 必须由脚本读取最终导出文件生成,禁止手填。细则见 `AGENT_PROMPT.md` 第 6.5 节。
- 客户端未安装或版本低于 4.1.70(推荐 4.1.118+)时,明确告知用户去 lceda.cn 安装,绝不自行下载安装客户端。
- 环境现状与历史项目复盘见 `easyeda-agent/README.md`。
