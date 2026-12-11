# Yaml Build 全链路实跑 · 索引

原来这份是三个项目合并的流水账，里面的"待拍板"三条与"没有时钟项不能导出"已经过时。
现在按项目拆开，各自独立成篇：

| 文档 | 覆盖内容 |
|---|---|
| [ICT-only-96317-FRDM-IMXRT700.md](ICT-only-96317-FRDM-IMXRT700.md) | 简单板，Route A / B / C 三条路线 + 往返一致性 |
| [ICT-only-97122-X-RING-OPTIC-ETH.md](ICT-only-97122-X-RING-OPTIC-ETH.md) | 中等复杂板，Route A / B + A/B 逐条对比 |
| [ICT-only-96624-X-S32N79-RDB.md](ICT-only-96624-X-S32N79-RDB.md) | 复杂板，只走 Route A；20 条时钟按能力只分 1 条通道 |
| [FCT-only-FRDM-IMX93.md](FCT-only-FRDM-IMX93.md) | FRDM-IMX93 FCT-only 41 步 → Release（接板前停在这里） |

## 七条已拍板的规则（2026-12-11 更新）

1. **缺限值仍记 TBD**：测得值但无判据 → 黄色 TBD → 板级 Pending，行不伪装 PASS，也不阻断 Lock & Next。
2. **允许没有时钟项的计划导出 MTK sheet**：`export_mtk_sheet` 不再因 Clock 表为空而抛错，空表可被 `parse_mtk_sheet` 回读。
3. **02 归类型、04 配通道**（M213，取代旧的"超频归 Other"）：
   - 02 只看信号类型：单端时钟一律 **SE Clock**，40 MHz / 125 MHz 也不丢进 Other；
   - 04 只看仪器能力：≤100 kHz → DAQM907A TOT，≤6 MHz → U2355A CTR0/CTR1，>6 MHz → `out of range`；
   - 分不上通道的时钟保持 SE Clock 行、不进 05 序列，**绝不把高频时钟塞进低量程通道**。
4. **频率必须有证据**：net 名带频率（`CLK_40M`、`R_OSC_CLK_12P288M`、`SXOSC`→32.768 kHz）才自动分通道；名字不带的留在 04 等人工填 kHz 标称。
5. **时钟对外全 kHz**（M214）：YAML、表格、报表都是 `unit: kHz`（24 MHz→`24000.000`，32.768 kHz→`32.766~32.770`）；只有仪表驱动边界乘 1000 换 Hz 判定。
6. **FCT Deploy 行按配置派生**（M215）：`serial_deploy` 开且有文件，就自动生成一行 `Deploy test assets to DUT`，落在建目录行之后；手写行优先、不重复；配置为空给黄条。
7. **FCT 台架前置内置、BT 三态可判**（M216）：`iperf3.exe` + `cygwin1.dll` 随 Windows 包内置，机台不装；BT L2CAP 行输出 `BT_L2CAP_TOOL_MISSING` / `BT_L2CAP_UNCONFIGURED` / `BT_L2CAP_OK|FAIL`，前两者同时带 `BT_L2CAP_FAIL` 立即判失败，首片板按日志决定正式计划是否保留该行。

## 统一环境

- macOS，`develop` 分支，`QT_QPA_PLATFORM=offscreen` 跑无头脚本；GUI 用 Virtual mode。
- 三台虚拟仪器（DAQ973A / U2355A / N5747A）先在 Equipment 页点亮，再进 Yaml Build。
- 单位口径：阻抗 Ω、电压 V（三位小数）、频率 kHz（含时钟阈值；驱动边界才换 Hz）。
- 脚本入口：`scripts/walkthrough_build.py`（ICT）、`scripts/route_c_roundtrip.py`（往返）、`scripts/compare_routes.py`（A/B 对比）、`scripts/build_fct_only_plan.py`（FCT）。

## 一个已知的自动化限制

node 04 的 Clocks 表在 macOS 辅助功能客户端存在时会触发 Qt 段错误（`QAccessibleTable::cellAt: invalid index`）。这是自动化侧（AX 树 dump）的问题，人手点不触发，按你的裁决**不改代码适配自动化**，脚本改为调用同一套库函数，产物与 GUI 一致。
