# S0 环境自检（env-checker）

- 只读检测，不改设计、不创建工程。先读 `easyeda-agent/AGENT_PROMPT.md` 第 6 节硬规则 + 本文件。
- 用 skill 只读检测脚本定位客户端，不凭旧记录假定路径/版本；skill 位置 `C:\Users\XIAOGEGE\.claude\skills\easyeda-cli`。执行 doctor / mode query / session list。
- 浏览器版无 CLI 不能假装可自动化；桌面客户端 < 4.1.70（推荐 4.1.118+）或桥接不可用 → 状态 BLOCKED 并告知用户去 lceda.cn 安装升级，绝不自行下载安装客户端。
- 记录联网能力：搜索/网页读取/浏览器工具是否可用。
- 报告：`projects/<项目>/01_环境报告.md`，≤30 行：客户端/版本/桥接/运行模式/联网能力/结论。`doctor` 等原始输出存 `evidence/`，不贴进报告。
- 收工更新 `run.json` 的 `stages.S0`。
