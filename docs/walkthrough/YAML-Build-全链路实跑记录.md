# MTK Yaml Build 全链路实跑记录（2026-12-10）

本文记录三块板在 **Virtual mode** 下把 Yaml Build 从 node 01 走到 node 07 的实际结果，供培训复现使用。所有数字都取自本机生成的 YAML 与 timing json，不是估算。

## 1. 环境与前提

- 机器：MacBook Pro（macOS），仓库 `/Users/seapolshenmacpro16/GitHub/Repos/mtk-gui`，分支 `develop`
- 运行方式：`QT_QPA_PLATFORM=offscreen` 的 headless 管线 + 少量 GUI 截图
- 机架：DAQ973A + 2×DAQM908A + DAQM907A + U2355A + N5747A，**全部为虚拟仪器且全部 enable**（ICT 不接实测）
- 角色：Supervisor；登录密码 `nxp`
- 单位口径：阻抗 Ω、电压 V（三位小数）、频率 kHz

> 为什么用脚本而不是全靠手点：node 04 的 Clocks 表在 macOS 辅助功能客户端存在时会触发 Qt 段错误（`QAccessibleTable::cellAt: invalid index`）。这是自动化侧的问题，人手点不会触发，所以代码不改，改用脚本驱动同一套库函数，产物与 GUI 一致。

## 2. 输入清单

| 板 | part number | 输入文件 |
|---|---|---|
| 96317 | FRDM-IMXRT700 | NET-96317_A.net、BOM-750-96317.xlsx、SPF-96317_a.pdf、96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx |
| 97122 | X-RING-OPTIC-ETH | NET-97122_A.net、BOM-750-97122.xlsx、spf-97122_A.pdf、97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx |
| 96624 | X-S32N79-RDB | NET-96624_A.net、BoM-750-96624.xlsx、SPF-96624_A.pdf、94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx |

统一参数：HW=A、SW=A（按你的裁决，REV 不填）、batch=`EVT (Proto-1)`、plan version `1.0.0`。

## 3. 结果总表

| 板 / Route | ICT 用例 | R-GND | Power Voltage | Clock Hz | 无标称值的电压行 | 虚拟判定 | 说明 |
|---|---|---|---|---|---|---|---|
| 96317 / A | 21 | 7 | 7 | 0 | 0 | PASS | DMIC_CLK 无 TP 无标称，按你裁决删行归 Other |
| 96317 / B | 40 | 16 | 16 | 1 | 0 | PASS | 传统表解析 Power 16 · Clock 1（32.768 kHz，TP1.1）· Other 2 |
| 96317 / C | 40 | 16 | 16 | 1 | 0 | PASS | 从 B 的 YAML 导出 sheet 再导回，逐条一致 |
| 97122 / A | 138 | 64 | 64 | 3 | 40 | FAIL（40 TBD + 3 TBD） | 算法解析出 64 个 power net，其中 40 个没有标称值 |
| 97122 / B | 142 | 67 | 67 | 1 | 0 | PASS | 传统表 67 个 power net，13 行被跳过 |
| 96624 / A | 170 | 80 | 80 | 3 | 24 | FAIL（24 + 2 TBD） | 解析出 82 个 power net、20 个 clock net |

“无标称值的电压行”指该行 threshold_min / threshold_max 都是 `—`，虚拟跑出来是 TBD（黄色），不判 FAIL，但板级结果是 Pending。

## 4. 97122 Route A vs Route B

逐条对比产物：`projects/97122/97122_route_ab_comparison.md`（表）和 `.json`（机器可读）。

- 用例数：A 138 / B 142，**同名同类型的只有 61 条**
- 只在 A 出现：77 条（Power 37、R-GND 37、Clock 3）
- 只在 B 出现：81 条（Power 40、R-GND 40、Clock 1）
- 同名条目的标称值、限值、类型：**完全一致，0 处差异**

**这不是“谁漏了”，是命名体系不同**：

- Route A 的名字来自网表，形如 `P3V3_TJA1120A`、`VCC_RX_SFP8`、`VDD_CORE`
- Route B 的名字来自人工表里的电源树节点，形如 `FS25_BUCK12`、`FS25_LDO1_OUT`、`P0V8_JK`
- 两边只有约 30 个 net 天然同名，其余无法直接对齐，必须先建映射表才能比较覆盖率

由此得到的判断：

- **Route A 强在可追溯**：名字就是网表 net，能一路对回 SPF / BOM，40 个 net 缺标称值也一目了然，是“该补数据”而不是“漏测”
- **Route B 强在可读**：`FS25_BUCK12` 这种名字工程师一眼知道是哪路电源，13 行 skipped 也说明它有自己的取舍规则
- **Route B 的弱点是证据链断开**：名字不在网表里，改板后无法自动跟随；另外它的 32.768 kHz 是自动补 TP 得来的，属于“算法补偿”
- **Route A 的弱点是标称覆盖率**：97122 上 64 个 power net 只有 24 个拿到标称值，40 个是 `—`，直接导致 Pending

## 5. 96317 Route C（Export / Import 往返）

1. 用 Route B 的 YAML 导出 `projects/96317/MTK_ICT_96317_revC.xlsx`（33 个数据行）
2. 该 sheet 重新作为 design input 导入：`Power 16 · Clock 1 · GND 0 · warnings 0`，gate 通过
3. 重新 build 出 `FRDM-IMXRT700_96317_C_rev-1.0.0.yaml`（40 条用例）
4. 与源 YAML 逐条比对：**40/40 一致，只在 A 0、只在 C 0、字段差异 0**
5. 虚拟跑：PASS，0 条非 PASS

结论：Export → Import 闭环成立，往返不丢信息。

**但有一个坑**：Route A 的 96317 计划里 clock 为 0（唯一的 DMIC_CLK 被删了），导出时被 `no clock nets` 直接拒绝。也就是说“没有时钟测试项的计划”目前无法导出 MTK sheet。

## 6. 96624 Route A

- 解析：Power 82 · Clock 20 · GND 4 · Other 2124
- 用例：170 条（R-GND 80、Power Voltage 80、Clock Hz 3）
- 20 个 clock net 里只有 3 个拿到通道（DAQM907A TOT、U2355A CTR0、U2355A CTR1），另外 17 个没有通道
- 24 条电压行、2 条时钟行没有标称值 → TBD → 板级 Pending

这块板暴露的是**资源上限**而不是解析错误：时钟通道只有 3 路，20 个时钟必须做优先级取舍。

## 7. 待你拍板的三个问题

1. **无标称值的行该怎么判**：现在缺 limit 记 TBD（黄色，板级 Pending）。你之前的口径是“缺 nominal / limit 时读数成功记 PASS，无 TBD”。97122 A 有 40 条、96624 A 有 24 条卡在这条规则上。要不要把 TBD 改成 PASS？改了会影响所有历史报告的 Pending 统计。
2. **没有时钟项的计划能不能导出 MTK sheet**：96317 Route A 就是这种计划，现在被 R14 拒绝。放开成“Clock 表允许为空”，还是维持拒绝、要求至少一条时钟？
3. **96624 的 20 个时钟怎么取舍**：只测 3 路（TOT + 两路计数器），其余 17 路归 Other 不测？还是按优先级保留 3 路、其余留待二期加通道？

## 8. 人工工时估算（同一套输入、Virtual 模式）

| 板 | 熟练工程师手做一遍 | 主要耗时点 |
|---|---|---|
| 96317（简单） | 40–60 分钟 | 传统表微调列位、7 路电源分配、时钟补 TP |
| 97122（中等） | 2.5–3.5 小时 | 64–67 路电源逐个核标称值、13 行 skipped 的取舍、时钟通道分配 |
| 96624（复杂） | 4–6 小时 | 82 路电源 + 20 路时钟取舍、SPF 交叉核对、限值补齐 |

以上不含仪器接线与真机调试。工具侧把“解析 + 分配 + 出序列”压到分钟级，真正的时间都花在**补齐标称值和限值**上，这部分目前仍然是人工判断。

## 9. 复现步骤

```bash
cd /Users/seapolshenmacpro16/GitHub/Repos/mtk-gui

# Route A（网表 + SPF + BOM）
.venv/bin/python scripts/walkthrough_build.py --core 97122 --route a \
    --part X-RING-OPTIC-ETH --hw A --sw A

# Route B（传统 ICT Excel）
.venv/bin/python scripts/walkthrough_build.py --core 97122 --route b \
    --part X-RING-OPTIC-ETH --hw A --sw A

# Route C（导出 sheet -> 导回 -> 重建 -> 比对）
.venv/bin/python scripts/route_c_roundtrip.py --core 96317 \
    --part FRDM-IMXRT700 --sw A \
    --src projects/96317/FRDM-IMXRT700_96317_B_rev-1.0.0.yaml

# A/B 对比
.venv/bin/python scripts/compare_routes.py --core 97122 \
    --a projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml \
    --b projects/97122/X-RING-OPTIC-ETH_97122_B_rev-1.0.0.yaml
```

GUI 手做路径（培训时照这个点）：

1. 登录 Supervisor / Virtual，Equipment 页把 DAQ973A、两台 DAQM908A、DAQM907A、U2355A、N5747A 全部 enable 并 Connect（虚拟模式会直接连上）
2. Yaml Build → node 01 Design Input：填 part / core / batch / HW / SW，选 Route A 或 B 并挂上对应文件
3. node 02 Parse nets：Route A 点 Parse，看四类计数与 Other 数量；Route B 选传统 Excel
4. node 03 Station Resource：确认电源、时钟、R-GND 的通道分配；时钟按 32.768 kHz / ≤6 MHz / >6 MHz 三档
5. node 04 Station Resource 右栏：确认三张表里没有 Not tested 概念，只有通道分配
6. node 05 Build ICT sequence：生成序列，Test this step 抽查两条
7. node 06 FCT：ICT-only 计划保持关闭
8. node 07 Release：Lock 全部 required 节点后生成 release 文件

## 10. 产物清单

- `projects/96317/FRDM-IMXRT700_96317_A_rev-1.0.0.yaml`（21 条）
- `projects/96317/FRDM-IMXRT700_96317_B_rev-1.0.0.yaml`（40 条）
- `projects/96317/FRDM-IMXRT700_96317_C_rev-1.0.0.yaml`（40 条）+ `.roundtrip.json`
- `projects/96317/MTK_ICT_96317_revC.xlsx`
- `projects/97122/X-RING-OPTIC-ETH_97122_A_rev-1.0.0.yaml`（138 条）
- `projects/97122/X-RING-OPTIC-ETH_97122_B_rev-1.0.0.yaml`（142 条）
- `projects/97122/97122_route_ab_comparison.md` / `.json`
- `projects/96624/X-S32N79-RDB_96624_A_rev-1.0.0.yaml`（170 条）
- 每份 YAML 同目录的 `.timing.json`（逐步骤状态与耗时）
