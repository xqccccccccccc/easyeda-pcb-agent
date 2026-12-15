# Worker 派发模板（根会话填空用）

根会话派发 worker 时按此模板填空，prompt 保持 ≤30 行；只引用文件路径，不粘贴文件内容。

```
【角色】<Sx 阶段/角色>
【任务】<一句话目标 + 边界：只做本阶段>
【先读】easyeda-agent/stages/<Sx>.md、easyeda-agent/AGENT_PROMPT.md 第 6 节（硬规则）、run.json、<输入物路径，按需>
【高压】适用或疑似适用时另读 easyeda-agent/stages/HV-safety.md；只使用当前项目规则与最终几何，不引用其他项目限值
【变更边界】局部任务另读 changes/<id>/change_impact.json；只做计划分配给本阶段的修改与复验；漏项写入 scopeExpansion，由 orchestrator 更新计划，不自行扩展为完整流水线
【环境】工作目录 D:\AIidea\easyeda-pcb-agent；工程文件 <绝对路径>；项目目录 easyeda-agent/projects/<项目名>/；skill: C:\Users\XIAOGEGE\.claude\skills\easyeda-cli
【产物】REPORT：<路径>（≤100 行，含计数表+证据路径）；证据文件：<路径>；收工更新 run.json 的 stages.<Sx>
【Token纪律】脚本输出 ≤30 行；大 JSON/网表/日志落盘不读入；不重读无关报告；复用 scripts/ 与 notes/
【禁止】不向用户提问；不改写历史阶段；不删除用户工程/走线（备份除外）；同一问题失败 2 次即停并写 blockers 上报
【返回】≤40 行摘要：状态 PASS/FAIL、产物路径、关键计数、阻塞项
```
