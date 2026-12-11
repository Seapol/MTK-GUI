# YAML Build 编辑过程汇总 — ICT-only ×3 + FCT-only ×1

日期：2026-12-11
范围：用同一套 Yaml Build（01 Design Input → 02/03/04 → 05/06 → 07 Release）做出的四份计划。ICT 三份全程 Virtual mode；FCT 一份已在 Windows 真机跑完全量。

各项目的完整逐节点记录在四份单独文档里，本文只做横向汇总和决策对照：

- `docs/walkthrough/ICT-only-96317-FRDM-IMXRT700.md`
- `docs/walkthrough/ICT-only-96624-X-S32N79-RDB.md`
- `docs/walkthrough/ICT-only-97122-X-RING-OPTIC-ETH.md`
- `docs/walkthrough/FCT-only-FRDM-IMX93.md`

## 1. 总表

| 项目 | 板 | 路线 | 行数（R-GND / 电压 / 时钟 / op） | 结果 | 产物 |
|---|---|---|---|---|---|
| 96317 | FRDM-IMXRT700 | A 网表 | 21（7 / 7 / 0 / 7） | PASS | `projects/96317/FRDM-IMXRT700_96317_A_rev-1.0.0.yaml` |
| 96317 | FRDM-IMXRT700 | B 电源树 | 40（16 / 16 / 1 / 7） | PASS | `..._B_rev-1.0.0.yaml` |
| 96317 | FRDM-IMXRT700 | C 表格往返 | 21（7 / 7 / 0 / 7） | PASS，与 A 21/21 零差异 | `..._C_rev-1.0.0.yaml` |
| 96624 | X-S32N79-RDB | A 网表 | 168（80 / 80 / 1 / 7） | 144 PASS · 24 TBD | `projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml` |
| 97122 | X-RING-OPTIC-ETH | A 网表 | 135（64 / 64 / 0 / 7） | 95 PASS · 40 TBD | `projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml` |
| 97122 | X-RING-OPTIC-ETH | B 电源树+传统表 | 142（67 / 67 / 1 / 7） | 137 PASS | `..._B_rev-1.0.0.yaml` |
| FRDM-IMX93 | FRDM-IMX93 | FCT-only | 41 条 FCT（33 console / 2 op / 2 transfer / 3 Wi-Fi / 1 BT） | 续跑 35 行 32 PASS / 3 FAIL，Pull 修复后单行 PASS → 33 PASS / 2 台架相关 FAIL | `projects/FRDM-IMX93/release/..._rev-1.3.2.yaml` + `_project.yaml` |

## 2. 三份 ICT-only 的编辑过程

### 2.1 96317（简单板，A/B/C 三路对照）

1. **01**：Part `FRDM-IMXRT700`、Core `96317`、Batch `EVT (Proto-1)`、HW/SW `A`；ICT 开、FCT 关。
2. **02 Route A**：NET + BOM + SPF 三个输入，解析出 Power 7、Clock+GND 3、Other 60。3 条 clock 里 `DMIC_CLK` 没有测试点 → 按裁决删行归 Other，传统 ICT 表也不导入这一条。
3. **04**：7 条 power net 落 DAQM908A，PSU 走 N5747A。
4. **05**：7 条 R-GND + 7 条电压 + 7 条 op = 21 条。
5. **07**：FCT 关，直接 Release。
6. **Route B** 不读网表，按电源树手工建模 16 个 power net，多出 1 条 32.768 kHz（`TP1.1`），共 40 条；**Route C** 把 A 的 21 条导出成 MTK sheet 再回读，21/21 逐字段一致。

要点：同一块板三条路线并存，A 跟网表、B 可读性好、C 验证导出/回读不丢信息。

### 2.2 96624（复杂板，只走 A）

1. **02 Route A**：2100+ 条 net 的网表，Route B 在这个规模不划算，只做 A；传统表 RevB2 仅用于核对哪些 net 属于阻抗/电压块，不作为解析输入。
2. **02 时钟归类**：解析出 20 条单端时钟，全部归 SE Clock——02 不看频率，>6 MHz 也不丢进 Other。
3. **04 时钟分配**：只有 `SXOSC_EXTAL`（`C820.1`，32.768 kHz）分到 DAQM907A TOT；其余 19 条保持 SE Clock 但不分配通道，05 不生成时钟行。`SXOSC_XTAL` 是同一颗 QZ1 的另一脚，不重复占 TOT。
4. **05**：80 条 R-GND + 80 条电压 + 1 条时钟 + 7 条 op = 168 条；24 条因传统表/BoM 没给 nominal 与限值记 TBD，不阻断 Lock & Next。
5. **07**：4 个节点锁后 Release。

要点：**归类与分配彻底拆开**——02 只按信号类型归类，04 才按仪器量程分配；超 6 MHz 的时钟不会为了凑通道被塞进 100 kHz 的 TOT。

### 2.3 97122（中等复杂，A/B 对照）

1. **02 Route A**：NET + BOM + SPF，解析出 64 条阻抗 net、64 条电压 net，另有 4 条 clock net 名字不带频率、BOM 只给晶振型号，无法证明 ≤6 MHz → 04 不分配，05 不出时钟行。
2. **传统表适配**：RevA2 的电压块比阻抗块多 12 个 power net；按最小公共集只导入两边都有的 net，多出的 12 条不导入也不进 Other。SW 版本写 `A`（不是 `Rev A`）。
3. **Route B**：电源树 + 传统表建模，67 条阻抗 + 67 条电压 + 1 条带频率时钟 + 7 条 op = 142 条，0 条 TBD。
4. **A/B 对比**：同名 net 61 条，标称值/限值/类型 0 差异；只在 A 74 条、只在 B 81 条，差异本质是网表名 vs 电源树名。
5. **07**：两条路线各自 Release。

要点：A 拿全集与真实 net 名，B 补标称值和限值；不拿 B 当唯一基线。

## 3. 四份计划共同遵守的裁决

- Node 04 只做资源分配，**没有 Not tested 列**；Not tested 只属于 Node 05。
- ICT 阻抗/电压/时钟是数值测试，单位 Ω / V / Hz；限值支持单边，两侧都空时读数成功即 PASS，缺 nominal/限值记 TBD、不阻断 Lock & Next。
- ICT 不做 GPIO 测试，01–07 全流程不生成 GPIO 行。
- 时钟：02 只按单端/差分归类，04 按仪器能力分配；32.768 kHz 给 DAQM907A TOT，没有合适通道的时钟只归类、不测试。
- Node 07 只校验 required 节点已 locked，不重跑 05/06 检查。
- YAML 只兼容当前开发版本，旧格式拒载并提示重新 build；Release 文件名 `part_core_batch_HW-xx_SW-xx_rev-x.y.z`。

## 4. FCT-only（FRDM-IMX93）的编辑过程

1. **输入**：`docs/fct/FRDM-IMX93-FCT-Test-Cases.xlsx` 的 `YAML Steps`（Y01–Y41），基线是跑过真机的 `examples/fct_frdm_imx93/..._rev_1.3.2.yaml`。
2. **41 步构成**：Console/serial 33、Operation 2（power_on / power_off）、Transfer 2（serial_put / serial_pull）、Wi-Fi 3（scan / ping / iperf3）、Bluetooth 1（RSSI）。判据落到 `expect_pass_re` / `wait_pattern` / `rssi_min` / `min_mbps`；setup-only 行标 `setup_only: true`。
3. **逐条核对**：名称、通道、Timeout 41/41 一致；关键字行必须能在命令或判据里找到；散文行按类型校验结构化参数（弹窗样式、setup_only、transfer 块、RSSI/吞吐阈值）。第一版把 10 条散文行当关键字行，报了 10 个假差异，改为按类型校验后 0 差异。
4. **走 Yaml Build**：FCT 开、ICT 关，只走 `01 → 03 → 04 → 06 → 07`。03 保留节点但不烧 FAT/OOBE；04 配 COM4、N5747A、AP、BT 名与登录提示；06 按 Y01→Y41 排队；07 锁 01/03/04/06 出 Release（`scope: fct`、`nodes_locked: 4`）。
5. **接真机后的两处 YAML 修改**：
   - `Pull FAT log.local`：`{{dut_report}}` → `{{dut_report}}/fat.log`，因为 `serial_pull` 的目标必须是文件，不能是 run 目录（M231）。
   - `BT L2CAP ping.capture_timeout`：30 → 20 s，实机约 13 s 出判定，缩短异常时的假 FAIL 等待。
6. **重建 Release**：`scripts/build_fct_only_plan.py --hw A --sw A --plan-version 1.3.2`，输出 `excel_rows=41`、`yaml_cases=41`、`validation_issues=[]`、`plan_scope=fct`。
7. **真机全量**：33 PASS / 2 FAIL。两项 FAIL 均为台架条件——Storage 是板上没插 SD 卡（`has_sd: false`，同段 eMMC 读写 PASS），Ethernet ports 要求 `eth0 ↔ eth1` 自环线而现场未接。

## 5. 复现入口

```bash
# ICT 三份（Virtual）
# Yaml Build 向导按各文档的节点步骤重走；产物在 projects/96317、projects/96624、projects/97122

# FCT-only Release
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/build_fct_only_plan.py \
  --hw A --sw A --plan-version 1.3.2 --out projects/FRDM-IMX93/release
```
