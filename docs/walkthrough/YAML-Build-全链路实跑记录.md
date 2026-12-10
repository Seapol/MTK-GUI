# Yaml Build 全链路实跑 · 索引

原来这份是三个项目合并的流水账，里面的"待拍板"三条与"没有时钟项不能导出"已经过时。
现在按项目拆开，各自独立成篇：

| 文档 | 覆盖内容 |
|---|---|
| [ICT-only-96317-FRDM-IMXRT700.md](ICT-only-96317-FRDM-IMXRT700.md) | 简单板，Route A / B / C 三条路线 + 往返一致性 |
| [ICT-only-97122-X-RING-OPTIC-ETH.md](ICT-only-97122-X-RING-OPTIC-ETH.md) | 中等复杂板，Route A / B + A/B 逐条对比 |
| [ICT-only-96624-X-S32N79-RDB.md](ICT-only-96624-X-S32N79-RDB.md) | 复杂板，只走 Route A；20 时钟取 3 通道的落地与 `CLK_40M` 量程问题 |
| [FCT-only-FRDM-IMX93.md](FCT-only-FRDM-IMX93.md) | FRDM-IMX93 FCT-only 41 步 → Release（接板前停在这里） |

## 三条已拍板的规则（2026-12-10）

1. **缺限值仍记 TBD**：测得值但无判据 → 黄色 TBD → 板级 Pending，行不伪装 PASS，也不阻断 Lock & Next。
2. **允许没有时钟项的计划导出 MTK sheet**：`export_mtk_sheet` 不再因 Clock 表为空而抛错，空表可被 `parse_mtk_sheet` 回读。
3. **时钟只留 3 路**：超出机架可测能力（DAQM907A TOT 0~100 kHz、U2355A ≤6 MHz）的一律归 Other 不测。

## 统一环境

- macOS，`develop` 分支，`QT_QPA_PLATFORM=offscreen` 跑无头脚本；GUI 用 Virtual mode。
- 三台虚拟仪器（DAQ973A / U2355A / N5747A）先在 Equipment 页点亮，再进 Yaml Build。
- 单位口径：阻抗 Ω、电压 V（三位小数）、频率 kHz。
- 脚本入口：`scripts/walkthrough_build.py`（ICT）、`scripts/route_c_roundtrip.py`（往返）、`scripts/compare_routes.py`（A/B 对比）、`scripts/build_fct_only_plan.py`（FCT）。

## 一个已知的自动化限制

node 04 的 Clocks 表在 macOS 辅助功能客户端存在时会触发 Qt 段错误（`QAccessibleTable::cellAt: invalid index`）。这是自动化侧（AX 树 dump）的问题，人手点不触发，按你的裁决**不改代码适配自动化**，脚本改为调用同一套库函数，产物与 GUI 一致。
