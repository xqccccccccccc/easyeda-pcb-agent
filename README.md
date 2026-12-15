# 嘉立创EDA 许愿式开发 Agent（/pcb）

把电路需求交给一组 DSH Agent 自主完成：联网调研 → 计算 → 原理图 → PCB → ERC/DRC/DFM → 生产文件与交付。
内建多 Agent 编排、无提问铁律、确定性放行门与 Token 纪律。

## 目录

| 路径 | 说明 |
|---|---|
| `AGENTS.md` | 工作区入口指令（复制到工作区根目录） |
| `easyeda-agent/AGENT_PROMPT.md` | `/pcb` 启动提示词：触发、编排、硬规则、质量底线、Token 纪律 |
| `easyeda-agent/stages/` | 分流与分阶段清单（C0 增量路由、S0–S7、F 固件、HV 高压、R 审查门），worker 只读自己那份 |
| `easyeda-agent/WORKER_TEMPLATE.md` | 根会话派发 worker 的填空模板 |
| `easyeda-agent/tools/pcb_release_check.py` | **确定性放行门**：`READY_FOR_PROTOTYPE` 的唯一机器判据 |
| `easyeda-agent/tools/test_pcb_release_check.py` | 放行门单元测试 |
| `easyeda-agent/tools/hv_geometry_check.py` | 项目规则驱动的高压 clearance/creepage 独立检查器 |
| `easyeda-agent/tools/test_hv_geometry_check.py` | 高压几何、漏网与防篡改回归测试 |
| `easyeda-agent/projects/`、`deliveries/` | 运行产物目录（默认不入库） |
| `dsh-plugins/dsh-pcb-preset` | DSH 预设「PCB 自主开发」= standard 去掉 `ask_user_question` |
| `dsh-plugins/dsh-autonomous-guard` | 宿主插件：/pcb 会话以提问收尾时在 turn-stop 边界强制继续 |
| `examples/NE555-BLINK-VALIDATION/RevA` | 通过放行门的完整示例交付 |

## 环境要求

- 嘉立创EDA 专业版桌面客户端（>= 4.1.70，推荐 4.1.118+）
- easyeda-cli skill：<https://github.com/easyeda/easyeda-cli-skill>
  （提示词中示例路径 `C:\Users\XIAOGEGE\.claude\skills\easyeda-cli`，按本机实际调整）
- DeepSeek Harness（DSH）及 `subagent` 能力

## 安装

1. 把 `AGENTS.md` 放到工作区根目录；把 `easyeda-agent/` 整个放到工作区。
2. 安装两个 DSH 插件（Plugins → Add plugin，或 `plugin_manager` `install_bundle`）：
   - `dsh-plugins/dsh-pcb-preset` —— 新会话选「PCB 自主开发」预设
   - `dsh-plugins/dsh-autonomous-guard` —— 本机先在该目录 `pnpm install`（提供 `@deepseek-ai/dsh-llm` 运行时依赖）
3. 新开会话选择「PCB 自主开发」预设，按任务发送 `/pcb <电路需求>`（NEW）、`/pcb continue <项目名>`（RESUME）、`/pcb modify <项目名> <修改需求>`（CHANGE）或 `/pcb verify <项目名> [范围]`（VERIFY）。局部修改先按 `stages/C-change.md` 生成 `change_impact.json`，只重跑受影响阶段；最终必要门禁不得省略。

## 质量底线（模型无关）

`READY_FOR_PROTOTYPE` 只有一条路——在交付目录生成 `release_manifest.json`、`design_intent.json`、`verification/{schematic,pcb,drc}.json` 后运行：

```bash
python easyeda-agent/tools/pcb_release_check.py <交付目录>/release_manifest.json --output <交付目录>/verification
```

**退出码 0 且 `verification/release_report.json` 中 `passed == true`** 才算通过。放行门检查：

- ERC 零错误；DRC `completed` 且零错误（`totalCount=0`、`failedItems=0`、`violations=[]`）
- 原理图、PCB 焊盘网络与 `design_intent` 逐引脚**双向一致**
- 基于实际铜图形的连通性：`unconnected=0`、`shorts=0`、`tracks>0`（禁止用 PAD_NET 标签代替）
- 板框闭合、外形尺寸符合规格（±0.15mm）
- Gerber/钻孔 7 层齐全非空（GTL/GBL/GTS/GBS/GTO/GKO/DRL）
- 涉及固件时构建、测试、GPIO/接口与安全启动证据通过，源码/二进制哈希一致
- 所有项目声明高压适用性；适用时按当前项目规则复算 clearance/creepage，并绑定最终 PCB、几何、规则包和审计哈希
- 所有文件同版本；manifest 必需文档与产物齐全非空

验证：

```bash
python -B -m unittest discover -s easyeda-agent/tools -p "test_*.py"
python easyeda-agent/tools/pcb_release_check.py examples/NE555-BLINK-VALIDATION/RevA/release_manifest.json --output /tmp/ne555_verify
```

（示例排除了 2.2MB 数据手册 PDF；manifest 未引用该文件，不影响放行检查。）

## 约束与机制

- **多 Agent 编排**：根会话只指挥（规格、派发、汇总），一切 EDA 写操作在一次性 worker 中执行；阶段审查门 R3/R4/R5；同一问题失败 2 次即停并上报；同一门 3 轮 FAIL → `BLOCKED`
- **无提问铁律**：/pcb 会话不得以提问/请求许可/请求用户操作收尾；`autonomous-guard` 在回合结束点自动驳回并注入纠正继续执行
- **硬禁令**：密脚区批量改动连续 2 败即整页重建；写入即验网表；pad/封装几何变更 ⇒ 整板重布；PAD_NET ≠ 铜连接；批量操作前强制备份
- **Token 纪律**：worker 只读自己的阶段文件；脚本输出 ≤30 行；大 JSON/网表/日志落盘；报告 ≤100 行带计数表；复用 `projects/<项目>/scripts/` 与 `notes/`；模型分级（机械阶段可用便宜模型，计算/审查/验证优先强模型）
- **模型无关质量底线**：换模型不降低流程、硬禁令与审查门；每阶段先声明预期计数、脚本实测比对；审计 JSON 必须由脚本读最终导出文件生成，禁止手填
- **增量流程**：按影响分析复用未变化的有效证据；工程、固件或制造输出变化后仍重跑受影响审查与最终机器门，不能以“小改动”跳过安全要求

细则见 [`easyeda-agent/AGENT_PROMPT.md`](easyeda-agent/AGENT_PROMPT.md) 与 [`easyeda-agent/stages/`](easyeda-agent/stages)。
