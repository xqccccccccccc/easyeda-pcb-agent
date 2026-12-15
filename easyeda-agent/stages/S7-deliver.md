# S7 交付与收尾（exporter）

- 产出到 `easyeda-agent/deliveries/<项目名>/<版本>/`，至少包括：
  - 工程文件及版本说明；
  - 设计规格表、设计依据、计算表；
  - 原理图、PCB 预览、最终网表和 BOM；
  - 验证报告及 ERC/DRC/DFM 原始结果；
  - 全部通过时：Gerber、钻孔、坐标和装配资料；
  - 阻塞项、未验证项和首板实测清单。
- 涉及固件的产品必须交付可烧录源码包、二进制、烧录步骤、构建/测试证据及对应 SHA256。
- 高压适用时随交付项目规则包、全网络分类、最终规范化几何、最终 PCB 源与派生物 SHA256、逐配对 clearance/creepage 报告和独立复算结果；未覆盖的连续端点爬电、层间介质、器件三维绝缘、整机绝缘、耐压或实测项目必须单列，不得把平面 PCB 几何 PASS 描述为整机安规或量产认证。
- 机器放行材料随交付：`release_manifest.json`、`design_intent.json`、`verification/` 审计 JSON、`verification/release_report.json`（必须由 S6 跑 `tools/pcb_release_check.py` 产生，退出码 0 才可标 READY_FOR_PROTOTYPE）。
- 同版本要求：所有文件来自同一最终工程版本，时间戳与版本一致。
- 关闭自己创建的 CLI 会话，不得关闭用户已有会话。
- 报告：`07_交付清单.md`（≤60 行，文件→版本/时间戳/大小表）。
