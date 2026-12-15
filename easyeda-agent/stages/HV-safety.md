# HV 高压安全校验（按项目实际规则启用）

适用于市电、高压、危险能量、浮动高压、隔离边界及 S1–S6 中新发现的类似风险。不得用网络名或单一电压阈值猜测适用性；依据当前电路的正常、启动、瞬态、故障和可触及状态判定。无法确认时按疑似高压推进调查，放行前仍缺少必需资料即 `BLOCKED`。

## 项目输入

- 非高压项目也必须在 `design_intent.json` 的 `safety.high_voltage` 写明 `applicable:false` 和本项目 `reason`；缺字段、空理由或把未知当低压均不能放行。
- 高压项目必须填写 `applicable:true`、`reason`、`ruleset`、`classes`、`nets`、`pair_rules` 和 `geometry`。规则由 S3 根据当前项目计算，R3/R4 审查来源与完整性，checker 不提供默认电压、间距或爬电限值。
- `ruleset` 必须含 `id/version/conditions/sources`。`conditions` 记录实际适用的绝缘类型、工作/瞬态条件、污染、材料、海拔、层叠、涂覆等项目参数；只填写与所采用标准或计算有关的字段，不套模板凑数。
- 所有原理图和几何网络必须归入已定义 class；每个 class 明确 `hazardous:true|false`，每个 net 用 `basis` 记录本项目正常、启动、瞬态、故障和参考域的分类依据。任一 hazardous 网络与其他网络的组合都必须有唯一 `pair_rules`，包括其他高压、浮动网络、低压、地、机壳/可触及或机械边界等项目定义对象。GND 不自动等于安全低压。
- 每条配对规则包含 `net_a/net_b`、`max_potential_difference`、独立的 `clearance` 与 `creepage` 数值和单位，以及 `basis.source/rationale`。可选 `layers` 是完整性声明，必须覆盖该配对在几何中的全部共同层，不能用来排除违规层。限值必须来自当前项目的最大可能电位差、适用标准条款/计算及工程约束，取所有适用要求中的严格者；禁止从历史项目、示例或网络名继承。完整规则包会计算 SHA256，任何分类、依据或限值变化都必须重新生成报告。

## 最终几何

- 从最终保存的 PCB 导出规范化几何，不得手填距离。文件包含 `schema_version:1`、`source_path/source_sha256`、`units`、`curve_tolerance`、`surfaces` 和 `objects`；`safety.high_voltage.geometry` 同时记录规范化几何及最终 PCB 源的相对路径与 SHA256，三者必须一致。放行时分别读取实际文件验哈希，局部改板后沿用旧几何或旧审计会失败。
- `objects` 按实际铜箔/机械对象给出唯一 `id`、`net`、`layers` 和 `shape`；支持 polygon、segment/polyline、circle、ellipse、rect，线段 cap/join 按实际导出。旋转、退化线段、过孔、铺铜、板边、槽孔和可触及导体必须转换为真实边界；`boundary_only` 与 `obstacle` 按实际物理意义设置且必须为布尔值。
- 每个被检层的 `surfaces.<layer>` 必须有精确 polygon 板框及实际 cutouts。直达爬电按实际边界距离判定；需要绕行时目前仅对点—点端点使用多边形可视图最短路，非点端点的连续边投影/可见区间尚未实现，必须 `BLOCKED`，不得把顶点图上界当成最短爬电。不同层不会被当作同一空气/表面路径。
- `curve_tolerance` 是导出几何的最大曲线离散误差，不是安全间距裕量。圆弧/椭圆按保守外扩处理；未知形状、非法单位、无效几何、无对象配对、无板面定义或无连续路径一律 `BLOCKED`。

## 执行与放行

1. S5 用相同规则设置 EDA 约束并做布局预检；预检不替代 S6 对最终导出的独立复算。
2. 运行 `python <workspace>/easyeda-agent/tools/hv_geometry_check.py <交付>/design_intent.json --output <交付>/verification/high_voltage.json`。工具退出码：0=PASS、1=FAIL、2=BLOCKED/执行错误。
3. `release_manifest.json` 的 `audits.high_voltage` 指向该报告，再运行 `pcb_release_check.py`。manifest、设计意图与全部审计的 `project/version` 必须完全一致。放行门会重新读取最终源和几何并复算，报告被篡改、任一哈希变化、规则/配对缺失或任一 clearance/creepage 非 PASS 都阻断。
4. FAIL 回退到规则错误的 S3 或实现错误的 S5；任何工程、规则或几何变化都重新生成哈希和报告。不得修改阈值、删除对象或跳过不支持形状来取得 PASS。

本工具证明的是其输入范围内的 PCB 同层平面铜箔/板面几何结论，不自动证明不同层介质与耐压、器件三维绝缘、连接器/外壳整机绝缘、耐压、EMC、实物功能或量产合规；这些项目必须按当前产品适用要求另行验证。
