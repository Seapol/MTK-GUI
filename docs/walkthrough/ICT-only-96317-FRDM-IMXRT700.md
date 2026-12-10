# ICT-only YAML 实跑记录 · 96317（FRDM-IMXRT700，简单板）

> 环境：macOS，mtk-gui `develop`，ICT 全程 **Virtual mode**（无真实仪器，设备页三台虚拟仪器点亮即可）。
> 输入：`projects/96317/NET-96317_A.net`、`BOM-750-96317.xlsx`、`SPF-96317_a.pdf`、
> `96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx`。
> 产物：`projects/96317/FRDM-IMXRT700_96317_{A,B,C}_rev-1.0.0.yaml` + 同名 `.timing.json`。

## 0. 结论

| 路线 | 行数 | R-GND / 电压 / 时钟 / op | 板级判定 | 全段耗时(记录和) |
|---|---|---|---|---|
| A（NET+BOM+SPF 解析） | 21 | 7 / 7 / 0 / 7 | PASS | 0.69 s |
| B（按电源树人工建模） | 40 | 16 / 16 / 1 / 7 | PASS | 1.63 s |
| C（导出 MTK sheet → 回读） | 21 | 7 / 7 / 0 / 7 | PASS | 0.71 s |

三条路线都在 Virtual 下跑通；C 与 A **21/21 条逐字段一致（0 差异）**，说明导出/回读闭环没有丢信息。

## 1. 前置：设备页先配好，再谈项目

1. 以 **Supervisor + Virtual** 启动，进 Equipment 页。
2. 三台虚拟仪器全部 `Connect`：DAQ973A（GPIB）、U2355A、N5747A。LED 转琥珀色即连通。
3. 进 Yaml Build 之前先确认这一层，否则后面 02/04 节点取不到通道能力表。

## 2. Route A：网表驱动

1. **01 Design Input**：Project Part `FRDM-IMXRT700`、Core `96317`、Batch `EVT (Proto-1)`、HW `A`、SW `A`；ICT block 开，FCT block 关。
2. **02 Parse nets for ICT**：Route A，依次选 NET / BOM / SPF 三个文件。
   解析结果：Power 7、Clock+GND 3、Other 60。
   - 3 个 clock 里 `DMIC_CLK` 无测试点，按你的裁决**删行归 Other**（传统 ICT 表里也不导入这一条）。
3. **04 Station Resources**：确认 7 条 power net 的测量通道落到 DAQM908A，PSU 走 N5747A。
4. **05 Build ICT Test Sequence**：生成 7 条 R-GND + 7 条 Power Voltage，加 op 行共 21 条。
5. **06/07**：FCT block 关闭 → 直接 Release。文件名 `FRDM-IMXRT700_96317_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`。

## 3. Route B：电源树人工建模

同一份设计，改走 Route B（不读 NET，按电源树逐条录入）。得到 16 个 power net：
16 R-GND + 16 电压 + 1 时钟（`32.768 kHz`，测试点 `TP1.1`）+ 7 op = **40 条**。
B 的价值是名字可读（`FS25_BUCK12` 这种电源树名），代价是不跟网表走、改板要手工同步。

## 4. Route C：MTK sheet 往返

1. A 的计划 → `Export MTK sheet`，生成 `projects/96317/MTK_ICT_96317_revC.xlsx`（14 个数据行）。
2. 新建计划 → `Import MTK sheet` 回读：Power 7、Clock 0（本次空时钟表，已按你的裁决放开）。
3. 回读后计划 21 条，与 A **逐字段 0 差异**，Virtual 跑 PASS。
4. 往返脚本：`scripts/route_c_roundtrip.py --core 96317 --part FRDM-IMXRT700 --sw A`。

> 注意：C 覆盖了原先由 B 派生的那份 C（40 条）。现在盘上 C 是从 A 来的 21 条版本。要不要两份都留，等你一句话。

## 5. 过程中修掉的坑

- **打开任何已保存计划必崩**：`project_config._equipment_from_yaml` 把 `equipment` 下的 `measure_channels`（dict）/`rail_channels`（list）当设备条目解析 → `AttributeError`。
  修法：引入 `PLAN_MAP_KEYS` + `configs["plan_maps"]` 双向搬运，新增 `tests/test_project_config_plan_maps.py` 三项回归。这是 C 能跑通的前提。
- **没有时钟项不能导出**：原 `export_mtk_sheet` 里 `if not clock: raise`。按你的裁决删掉该拦截，空 Clock 表照常导出，并加"空表可回读"用例。

## 6. 复现

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 96317 --part FRDM-IMXRT700 --route a \
  --out projects/96317/FRDM-IMXRT700_96317_A_rev-1.0.0.yaml

QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/walkthrough_build.py \
  --core 96317 --part FRDM-IMXRT700 --route b \
  --out projects/96317/FRDM-IMXRT700_96317_B_rev-1.0.0.yaml
```

## 7. 布局复核

本次顺带把 04 节点返工到 V6：左 rail（COMMON / ICT / FCT 三卡）+ 右 QStackedWidget 三页，顶部对齐、卡片吸收高度；`Not tested` 列已从 04 删除（该能力只属 05/06）。
外设行行高改为**按当前字体在 `showEvent` 重算**（`_fit_peripheral_rows`），修掉"字体一变、两行字压住 2 px"的叠字问题。
