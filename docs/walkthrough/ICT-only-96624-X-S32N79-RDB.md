# ICT-only YAML 实跑记录 · 96624（X-S32N79-RDB，复杂板）

> 环境：macOS，mtk-gui `develop`，Virtual mode。
> 输入：`projects/96624/NET-96624_A.net`、`BoM-750-96624.xlsx`、`SPF-96624_A.pdf`、
> `94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx`（传统 ICT 表，RevB2，人工模板）。
> 产物：`projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml` + `.timing.json`。

## 0. 结论

| 路线 | 行数 | R-GND / 电压 / 时钟 / op | Virtual 结果 |
|---|---|---|---|
| A（NET+BoM+SPF） | 170 | 80 / 80 / 3 / 7 | 137 PASS · 27 TBD · 0 ERROR |

板级仍判 FAIL：27 条 TBD 来自传统表/BoM 没给 nominal 与限值。按你的裁决，**缺限值记 TBD、不阻断 Lock & Next**。

## 1. 只走 Route A

96624 的 NET 有 2100+ 条 net，Route B（电源树人工录入）在这个规模上不划算，按你的安排只做 A。传统表 RevB2 只用来核对"哪些 net 属于阻抗/电压块"，不作为解析输入。

## 2. 时钟：20 个候选 → 3 个通道

解析出 20 条带测试点的 clock net，机架只有 3 个时钟通道（DAQM907A TOT 0~100 kHz、U2355A CTR0/CTR1 0.1 Hz~6 MHz）。按你的裁决：**只留 3 条，其余归 Other 不测**。

本次实际落地的 3 条：

| net | 测试点 | 通道 | 量程 | nominal |
|---|---|---|---|---|
| CODEC_SYS_MCLK | J44.2 | DAQM907A TOT | 0 ~ 100 kHz | 缺（TBD） |
| DUT_AUXCLKIN | R79.1 | U2355A CTR0 | 0.1 Hz ~ 6 MHz | 缺（TBD） |
| DUT_AUXCLKOUT1 | R161.2 | U2355A CTR1 | 0.1 Hz ~ 6 MHz | 缺（TBD） |

### 2.1 原先的 `CLK_40M` 为什么被拿掉

第一次跑出过一条 `Clock Hz - CLK_40M (R923.2)` 的 **ERROR**。根因不是代码崩溃，是**量程不匹配**：

- 该 net 是 40 MHz（阈值为 39,998,000–40,002,000 Hz，即 ±50 ppm）；
- 它被分配到 DAQM907A 的 TOT 口，量程只有 **0 ~ 100 kHz**；
- 换到 U2355A 也不行——计数器上限 **6 MHz**。

按你定的规则"频率超出可测能力就归 Other 不测"，本次重建用 `--drop-net CLK_40M` 把它移出测试序列，空出的通道自动给了下一条 `DUT_AUXCLKOUT1`。重建后 **0 ERROR**，总行数仍是 170。

> ⚠️ 待你确认：`CODEC_SYS_MCLK` 现在挂在 0~100 kHz 的 TOT 口。若它确认是 12.288 MHz 的 codec MCLK，量程同样不够（>6 MHz），应一并归 Other，或在治具上加分频探针。这条我没擅自改。

## 3. 逐节点操作

1. **01 Design Input**：Part `X-S32N79-RDB`、Core `96624`、Batch `EVT (Proto-1)`、HW `A`、SW `A`；ICT 开、FCT 关。
2. **02 Parse nets**：Route A，选 NET / BoM / SPF。解析计数：power 82、clock 20、gnd 4、other 2124。
3. **04 Station Resources**：80 条电压 → 2×DAQM908A（80 点 2 线）；12 条 rail 走 DAQM907A AO；PSU = N5747A（12 V / 3 A）。
4. **05 Build ICT**：80 R-GND → 上电 12 轨时序 → 80 电压 ±0.1% → 3 时钟 → Power Off → Reset，共 170 条。
5. **06/07**：FCT 关闭，直接 Release，文件名 `X-S32N79-RDB_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`。

## 4. 27 条 TBD 的构成

- 电压块 **24 条**：`VBAT_SENSE`、`VCC_OSC_AUXCLKIN`、`VDD2_LP5X*`、`VDD_A2B_*`、`VDD_SOC*`、`VDD_UFS*` 等，BoM/SPF 没有 nominal。
- 时钟 **3 条**（上表三行）无 nominal。
- 合计 27 条，与运行记录逐条对齐。

这些行在 Virtual 下读得到值、判定为黄色 TBD；Test Work Flow 与报告都按 TBD 渲染，不伪装成 PASS。

## 5. 复现

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 96624 --part X-S32N79-RDB --route a \
  --drop-net CLK_40M \
  --out projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml
```

删除 `--drop-net CLK_40M` 即可回到"20 时钟里的 CLK_40M 参与测试"的旧版本（会再次 ERROR）。

## 6. 遗留 / 建议

1. `CLK_40M` 若要测，只能加分频器或换带 40 MHz 计数能力的仪器；当前机架做不到。
2. `CODEC_SYS_MCLK` 的量程归属待确认（见 2.1）。
3. 时钟阈值当前以 **Hz** 落地（39,998,000~40,002,000），与"全链路 kHz"的约定不一致；这属于显示/单位层，尚未统一，需要一次专项清理。
4. 27 条 TBD 要转 PASS，唯一途径是在传统表或 BoM 补 nominal 与容差；工具不会替你编数。
