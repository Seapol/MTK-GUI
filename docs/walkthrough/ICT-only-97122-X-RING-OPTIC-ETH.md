# ICT-only YAML 实跑记录 · 97122（X-RING-OPTIC-ETH，中等复杂）

> 环境：macOS，mtk-gui `develop`，Virtual mode。
> 输入：`projects/97122/NET-97122_A.net`、`BOM-750-97122.xlsx`、`spf-97122_A.pdf`、
> `97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx`（传统 ICT 表，人工模板，含微调）。
> 产物：`projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml`、`..._B_...yaml`、
> `97122_route_ab_comparison.md` / `.json`。

## 0. 结论

| 路线 | 行数 | R-GND / 电压 / 时钟 / op | 有判据行 | TBD 行 | Virtual 结果 |
|---|---|---|---|---|---|
| A（网表） | 135 | 64 / 64 / 0 / 7 | 95 | 40（40 电压） | 95 PASS · 40 TBD · 段判 FAIL |
| B（电源树 + 传统表） | 142 | 67 / 67 / 1 / 7 | 137 | 0 | 137 PASS · 段判 PASS |

A 的 40 条 TBD 全部来自"表里没给 nominal/限值"，按你的裁决**保持 TBD、不阻断 Lock & Next**。

> M213 起，时钟先看频率再分通道：A 路线的 4 条 clock net（`CLKOUT_LPRUN`、`CLK_IN`、`EXTAL`、`XTAL`）名字里没有频率，BOM 也只给晶振型号、无法映射到 net，因此 04 不给通道，05 不生成 Clock 行。等你在 04 填入 kHz 标称值（或确认 32.768 kHz 的 TP 归属）后，它们会自动按量程分到 TOT/CTR。

## 1. 传统 ICT 表的适配（你补的 97122 revA2）

- 表结构允许人工微调，主体没变：Power 段、Impedance 段、Clock 段。
- 阻抗块 64 条、电压块 64 条，**不是一一对应**：电压块多出 12 个 power net。
  按你的口径做**最小公共集**：只导入两边都有的 net，多出来的 12 条不导入、也不进 Other。
- SW 版本填 `A`（不是 `Rev A`）——release 文件名省字：`..._HW-A_SW-A_rev-1.0.0.yaml`。
- RTC 类时钟：A 路线的 4 条 clock net 目前没有可证频率，按 M213 不分配通道（见上）；B 路线保留 1 条带频率的时钟。

## 2. A / B 对比（scripts/compare_routes.py 输出）

- 同名 net 共 61 条：标称值 / 限值 / 类型 **0 处差异**。
- 只在 A：74 条；只在 B：81 条（A 的 135 = 61 同名 + 74 独有）。
- 差异的**本质是命名体系**：A 用网表名（`P3V3_TJA1120A`、`VCC_RX_SFP8`），B 用电源树名（`FS25_BUCK12`、`FS25_LDO1_OUT`、`P0V8_JK`）；只有约 30 个 net 天然同名，所以覆盖率不能直接比。

| 维度 | Route A | Route B |
|---|---|---|
| 可追溯性 | 强（网表名，改板跟着改） | 弱（名字不在网表，改板要手工同步） |
| 标称/限值覆盖率 | 低（40 条无值） | 高（0 条 TBD） |
| 可读性 | 一般（网表名长） | 强（电源树语义） |
| 时钟 | 0 条（频率不可证，未分配通道） | 1 条 |

**工程建议**：新板先跑 A 拿到全集与真实 net 名，再用 B 补标称值和限值；不要拿 B 当唯一基线。

## 3. 逐节点操作

1. **01 Design Input**：Part `X-RING-OPTIC-ETH`、Core `97122`、Batch `EVT (Proto-1)`、HW `A`、SW `A`；ICT 开、FCT 关。
2. **02 Parse nets**：Route A 选 NET/BOM/SPF；Route B 不读 NET，按电源树录入。
3. **04 Station Resources**：确认 64 条电压通道分配到 DAQM908A（80 点 2 线），PSU = N5747A（12 V / 3 A）。
4. **05 Build ICT**：生成顺序 `Init → R-GND 全 PASS → 上电 12 轨时序 → 电压 ±0.1% → 3 时钟 → Power Off → Reset`。
5. **06/07**：FCT 关闭，直接 Release。

## 4. 复现

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 97122 --part X-RING-OPTIC-ETH --route a \
  --out projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 97122 --part X-RING-OPTIC-ETH --route b \
  --out projects/97122/X-RING-OPTIC-ETH_97122_B_rev-1.0.0.yaml
.venv/bin/python scripts/compare_routes.py \
  projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml \
  projects/97122/X-RING-OPTIC-ETH_97122_B_rev-1.0.0.yaml
```

## 5. 遗留

- A 的 3 条时钟里 2 条（`CODEC_SYS_MCLK` 类）没有 nominal → TBD；要真正测，需要在传统表里补频率与容差。
- 电压块多出的 12 个 net 目前无判据；如果产线要测，需在 BOM/SPF 里补 nominal。
