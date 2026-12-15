# S7 交付与收尾（exporter）

- 产出到 `easyeda-agent/deliveries/<项目名>/<版本>/`，至少包括：
  - 工程文件及版本说明；
  - 设计规格表、设计依据、计算表；
  - 原理图、PCB 预览、最终网表和 BOM；
  - 验证报告及 ERC/DRC/DFM 原始结果；
  - 全部通过时：Gerber、钻孔、坐标和装配资料；
  - 阻塞项、未验证项和首板实测清单。
- 涉及固件的产品必须交付可烧录固件源码与烧录步骤。
- 机器放行材料随交付：`release_manifest.json`、`design_intent.json`、`verification/` 审计 JSON、`verification/release_report.json`（必须由 S6 跑 `tools/pcb_release_check.py` 产生，退出码 0 才可标 READY_FOR_PROTOTYPE）。
- 同版本要求：所有文件来自同一最终工程版本，时间戳与版本一致。
- 关闭自己创建的 CLI 会话，不得关闭用户已有会话。
- 报告：`07_交付清单.md`（≤60 行，文件→版本/时间戳/大小表）。
