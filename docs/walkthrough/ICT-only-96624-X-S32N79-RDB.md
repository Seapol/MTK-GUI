# ICT-only YAML 实跑记录 · 96624（X-S32N79-RDB，复杂板）

> 环境：macOS，mtk-gui `develop`，Virtual mode。
> 输入：`projects/96624/NET-96624_A.net`、`BoM-750-96624.xlsx`、`SPF-96624_A.pdf`、
> `94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx`（传统 ICT 表，RevB2，人工模板）。
> 产物：`projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml` + `.timing.json`。

## 0. 结论

| 路线 | 行数 | R-GND / 电压 / 时钟 / op | Virtual 结果 |
|---|---|---|---|
| A（NET+BoM+SPF） | 168 | 80 / 80 / 1 / 7 | 144 PASS · 24 TBD · 0 ERROR |

板级仍判 FAIL：24 条 TBD 来自传统表/BoM 没给 nominal 与限值。按你的裁决，**缺限值记 TBD、不阻断 Lock & Next**。

## 1. 只走 Route A

96624 的 NET 有 2100+ 条 net，Route B（电源树人工录入）在这个规模上不划算，按你的安排只做 A。传统表 RevB2 只用来核对"哪些 net 属于阻抗/电压块"，不作为解析输入。

## 2. 时钟：02 按信号分类，04 按仪器能力分配

解析出 **20 条单端时钟**，全部归 **SE Clock**（M213：02 不看频率，>6 MHz 也不归 Other）。到 04 只有 1 条真正分到通道：

| net | 测试点 | 通道 | nominal |
|---|---|---|---|
| SXOSC_EXTAL | C820.1 | DAQM907A TOT（0~100 kHz） | 32.768 kHz（BOM QZ1 + 名称 SXOSC） |

其余 19 条保持 SE Clock 行、**不分配任何通道**（`out of range` 或不分配），因此不进 05 序列：

| net | 频率证据 | 为什么不分 |
|---|---|---|
| CLK_40M / R_CLK_40M | 名字 40M | 40 MHz > 6 MHz 计数器上限 |
| R_CLK_OSC_125M / DUT_AUXCLKIN | 名字 125M、BOM Y2 = 125 MHz OSC | 125 MHz，超量程 |
| R_OSC_CLK_12P288M / CODEC_SYS_MCLK | 名字 12P288M；BOM U148 codec 8–27 MHz | 12.288 MHz，超量程 |
| XTAL / EXTAL / SXOSC_XTAL 等 | 名字不带频率 | 无法证明落在哪档量程 |

这一版把"归类"和"分配"彻底拆开了：02 不会因为频率高就把时钟丢进 Other，04 也不会为了凑满 3 个通道把 40 MHz 塞进 100 kHz 的 TOT。

### 2.1 依据

- `confidence.clock_freq_hz` 从 net 名补频率（`CLK_40M`、`R_OSC_CLK_12P288M`、`SXOSC`→32768），Route A 的 SE Clock 行不再全是 `—`。
- `map_clock_resource`：≤100 kHz→TOT，≤6 MHz→CTR0/CTR1，>6 MHz→`out of range`。
- `allocated_testable()` 把 `out of range` 与空资源一并视为 Do-Not-Test，05 不生成 Clock 行。

## 3. 逐节点操作

1. **01 Design Input**：Part `X-S32N79-RDB`、Core `96624`、Batch `EVT (Proto-1)`、HW `A`、SW `A`；ICT 开、FCT 关。
2. **02 Parse nets**：Route A，选 NET / BoM / SPF。解析计数：power 82、clock 20、gnd 4、other 2124。
3. **04 Station Resources**：80 条电压 → 2×DAQM908A（80 点 2 线）；12 条 rail 走 DAQM907A AO；PSU = N5747A（12 V / 3 A）。
4. **05 Build ICT**：80 R-GND → 上电 12 轨时序 → 80 电压 ±0.1% → 1 时钟（SXOSC_EXTAL）→ Power Off → Reset，共 168 条。
5. **06/07**：FCT 关闭，直接 Release，文件名 `X-S32N79-RDB_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`。

## 4. 24 条 TBD 的构成

- 电压块 **24 条**：`VBAT_SENSE`、`VCC_OSC_AUXCLKIN`、`VDD2_LP5X*`、`VDD_A2B_*`、`VDD_SOC*`、`VDD_UFS*` 等，BoM/SPF 没有 nominal。
- 时钟 0 条：SXOSC_EXTAL 的 32.768 kHz 有名称+BOM 证据，限值已自动填。
- 合计 24 条，与运行记录逐条对齐。

这些行在 Virtual 下读得到值、判定为黄色 TBD；Test Work Flow 与报告都按 TBD 渲染，不伪装成 PASS。

## 5. 复现

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 96624 --part X-S32N79-RDB --route a \
  --out projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml
```

不再需要 `--drop-net CLK_40M`：40 MHz 仍是 SE Clock 行，只是拿不到通道，不会 ERROR。

## 6. 遗留 / 建议

1. `CLK_40M` / `R_CLK_OSC_125M` 若要测，只能加分频器或换带对应计数能力的仪器；当前机架做不到。
2. `CODEC_SYS_MCLK` 实际频率按 BOM codec 区间 8–27 MHz、网表疑似 12.288 MHz，均超 6 MHz，已按不测处理。
3. 时钟阈值已统一为 **kHz**（M214）：YAML 行是 `unit: kHz`、`32.766~32.770`，报表同单位；只有仪表驱动边界才乘 1000 换回 Hz。
4. 27 条 TBD 要转 PASS，唯一途径是在传统表或 BoM 补 nominal 与容差；工具不会替你编数。
