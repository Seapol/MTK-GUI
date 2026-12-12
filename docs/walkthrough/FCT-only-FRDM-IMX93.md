# FCT-only YAML 编辑记录 · FRDM-IMX93（到 Release 即停）

> 目的：把 FRDM-IMX93 的 FCT 序列（41 步）按当前 Yaml Build 体系重新出成一版 **FCT-only Release**，等板子接上再跑。
> 源：`docs/fct/FRDM-IMX93-FCT-Test-Cases.xlsx`（sheet `YAML Steps`，Y01–Y41，表头自述 "verbatim from rev 1.3.2"）。
> 参考实现：`examples/fct_frdm_imx93/FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml`（这版在真机上跑过 22/22 与多轮回归，作为参数基线）。

## 0. 交付物

| 文件 | 用途 |
|---|---|
| `projects/FRDM-IMX93/release/FRDM-IMX93_i.MX93_EVT-Proto-1_HW-A_SW-A_rev-1.3.2.yaml` | **Release 计划**（scope=fct，4 个节点已锁） |
| `projects/FRDM-IMX93/release/FRDM-IMX93_i.MX93_EVT-Proto-1_HW-A_SW-A_rev-1.3.2_project.yaml` | **可运行工程**（`test_workflow.fct_test_cases` 41 条） |
| `projects/FRDM-IMX93/release/fct_build_report.json` | 构建与校验证据（行数、差异、验证结论） |
| `scripts/build_fct_only_plan.py` | 重建脚本（可重跑） |

## 1. 41 步的构成

| 类别 | 条数 |
|---|---|
| Console / serial（含 login、uname、fat.py、summary 等） | 33 |
| Operation（power_on / power_off，GoStop 弹窗） | 2 |
| Transfer（serial_put 部署资产 / serial_pull 取 FAT 日志） | 2 |
| Wifi（scan / ping / iperf3） | 3 |
| Bluetooth（rssi） | 1 |
| 合计 | **41** |

判据三类：
- "Contains xxx" → 落到 `expect_pass_re` / `wait_pattern`；
- 数值型（RSSI ≥ -70 dBm、iPerf ≥ 100 Mbps）→ 落到 `fct_rf.rssi_min` / `fct_wifi_iperf.min_mbps`；
- setup-only（建目录、删目录）→ `setup_only: true`，不产出判定。

## 2. 逐条核对（脚本做的第一件事）

`compare_with_cases()` 把 Excel 41 行与 YAML 41 条逐行比：

- 名称、通道、Timeout：**41/41 全部一致**；
- 关键字行（31 条）：Excel 的 `Contains 'x'` 必须能在该步的 `command` / `expect_pass_re` / `wait_pattern` 里找到 → 全部命中；
- 散文行（10 条）：不比对字符串，改比对结构化判据——
  - power_on / power_off 必须有弹窗样式（`gostop` / `ok`）；
  - setup-only 行必须 `setup_only: true`；
  - serial_put / serial_pull 必须有对应 `fct_serial_push` / `fct_serial_transfer` 块；
  - Wi-Fi scan/ping 必须 `rssi_min=-70` 且 SSID `ChinaNet-4zEc-5G`；
  - iPerf 必须 `min_mbps=100.0`；
  - BT RSSI 必须 `rssi_min=-70` 且设备名 `FRDM-IMX93-DUT`。

> 第一次跑时，10 条散文行被当成关键字行，报了 10 个"假差异"。改为按类型校验结构化参数后，**0 差异**。

## 3. 走一遍 Yaml Build（FCT-only 路由）

FCT block 打开、ICT block 关闭，向导只走 5 步：`01 → 03 → 04 → 06 → 07`。

1. **01 Design Input**：Part `FRDM-IMX93`、Core `i.MX93`、Batch `EVT (Proto-1)`、HW `A`、SW `A`；ICT=off、FCT=on。
2. **03 Firmware Config**：FCT-only 计划不烧 FAT/OOBE，节点保留但无条目（`{enabled: false}`）。
3. **04 Station Resources**：
   - 串口 `COM4`，115200 8N1；
   - PSU `Keysight N5747A`；
   - AP `ChinaNet-4zEc-5G`，Host IP `192.168.71.8`；
   - BT 名 `FRDM-IMX93-DUT`；登录提示 `imx93frdm login:`；
   - Router PSK / BT 地址保持 `<from station>` 占位，接板时填。
4. **06 Build FCT Test Sequence**：41 条按 Y01→Y41 顺序，前 3 条是 power_on → 等 login → 提权 root，最后一条 power_off。
5. **07 Apply & Save / Release**：锁 01/03/04/06 后出 Release。`plan_scope()` 读出 `fct`，`nodes_locked=4`。

Release 头字段：

```yaml
plan:
  kind: release
  plan_version: 1.3.2
  core_id: i.MX93
  part_number: FRDM-IMX93
  scope: fct
  batch: EVT (Proto-1)
  hw_version: A
  sw_version: A
  locked: true
  nodes_locked: 4
```

计划里只保留 `design_input` 与 `fct_build` 两个模块（`parse_ict`/`instruments`/`rails`/`clocks`/`gpios` 全部关闭），`fct_build` 里带着 44 KB 的 `fct_test_config_yaml`（串口/Wi-Fi/BT 运行时配置）。

## 4. 两个文件怎么用

- **接板后要跑**：加载 `..._project.yaml` → Test Work Flow 页看到 41 条 FCT → 直接 Run。校验回读 41/41、`validate_project_yaml` **0 issue**。
- **要看设计记录**：加载 Release 计划，能看到 scope、版本、锁定节点、station 配置。

## 5. 构建中修掉的一个序列化 bug（M210）

Release 第一次发布出来后，`fct_build.fct_test_config_yaml` 里那段嵌套 YAML **读不回来**（`ParserError: expected <block end>, but found '-'`）。

原因：`model.to_effective_dict()` 对 TEXT 字段逐行 `strip()`，把嵌套 YAML 的缩进吃掉了；写进计划是一堆平铺的行，回读自然炸。

修法（`mtkgui/gui/yamlbuild/model.py`）：TEXT 字段只 `rstrip()` 行尾并去掉首尾空行，**保留行首缩进**。修完重新发布，计划里的 `fct_test_config` 能正常 `yaml.safe_load`，`console`（COM4 / 115200 / 38 条 test_commands）、`wifi`（ChinaNet-4zEc-5G / 192.168.71.8 / -70 dBm / 100 Mbps）、`bluetooth`（FRDM-IMX93-DUT / -70 dBm）、`setup` 四块都在。

## 6. 发现的一个体系缺口（没改代码，先记录）

`model.to_effective_dict()` 只输出模块参数，**不输出 `fct_test_cases`**。所以：

- Release 计划里没有 41 条步骤本体；
- 节点 06 装载计划时是从 `model.get_fct_test_cases()` 取数，计划不带 → 01/04 都在、06 的表格却是空的。

这不是这次构建的错误，是"计划 ↔ 工作流"在 FCT 侧少了一条搬运链。可选修法（等你点头再做）：

1. 计划里增加 `yaml_build.fct_test_cases` 段，`apply_state()` 读回；
2. 或让 06 在 `fct_test_cases` 为空时回退到 `fct_build.fct_sequence_cases_yaml`。

在修好之前，**可运行本体以 `_project.yaml` 为准**，这一点我在交付里写清楚，不假装计划自带步骤。

### M212（2026-12-11）：电源头尾已在应用路径补齐

`yaml_build_page._emit_fct_sequence` 增加 `_apply_power_rows()`：从节点 04 的 station 重新生成 `Power On DUT` / `Power Off DUT`，机制与节点 06 进入时的 `power_paths.fct_head_steps / fct_tail_steps` 完全相同；只替换 `power_source == "node04"` 的行，ICT-only（完全没有 FCT 行）不注入。用本计划实测：**38 条 → 41 条**。

### M215（2026-12-11）：Deploy 行按配置自动派生

`build_fct_steps` 不再用"行名里有没有 login"做锚点。现在的规则：

- `console.serial_deploy` 打开且文件列表非空时，自动生成一行 `Deploy test assets to DUT`（`serial_put` + `fct_serial_push`，带 `deploy_source: config` 标记）；
- 位置优先落在"创建目标目录"那一行之后（本计划是 `mkdir -p /root/fct_assets`），没有该行时落在登录/启动前导之后、第一条真实测试之前；
- 序列里已有手写 Deploy 行时不重复生成；
- 节点 06 把派生行当普通行显示、可审查；开关打开但文件列表为空或缺 Local/Remote 时给黄色提示条，不再静默。

实测本计划：正文 **39 条**（含 Deploy，位于 `Prepare asset dir` 与 `Load RF drivers` 之间），工程 YAML 的 41 条与之一致。

`prompts.fct_on` 的适配器默认文案也在同一轮修掉：`source: psu` 的台架上不再回填 "Apply the DUT main supply…"，历史文件里逐字等于该默认值的陈旧文案在载入时丢弃（操作员自己写的文案保留）。因此计划应用结果从 42 条回到 **41 条**（39 正文 + Power On + Power Off），与工程 YAML 逐条一致。

### M216（2026-12-11）：iperf3 内置 + BT 三态 marker

**iPerf3 不再要求机台安装。** Windows 包内置 `tools/iperf3/iperf3.exe` 与同版本 `cygwin1.dll`，打包进 `_internal/tools/iperf3/`；`iperf_server.find_binary()` 的解析顺序是：`MTKGUI_IPERF3` 环境变量 → `_internal/tools/iperf3` → 程序目录 `tools/iperf3` → PATH → WinGet。机台部署不再需要下载或指定路径；实验室要换别的 build 时用环境变量覆盖。许可证与 SHA256 记录在 `tools/iperf3/README.md`。

**BT L2CAP 行改成三态。** 原 shell 只有 `BT_L2CAP_UNCONFIGURED / OK / FAIL`，而 `expect_fail_re` 只认 `BT_L2CAP_FAIL`；一旦 Host 地址为空或 DUT 没有 `l2ping`，这一行会静默等到 30 s 超时才报 ERROR。现在：

- Host 地址为空或模板未渲染（含 `{` / `}`）→ 输出 `BT_L2CAP_UNCONFIGURED` **并同时输出** `BT_L2CAP_FAIL`，立即判 FAIL，日志保留原因；
- DUT 上 `command -v l2ping` 失败 → 输出 `BT_L2CAP_TOOL_MISSING` **并同时输出** `BT_L2CAP_FAIL`；
- 正常 `l2ping` 有 `bytes from` → `BT_L2CAP_OK`；无回包 → `BT_L2CAP_FAIL`；
- 引擎侧 `dut_bt_l2ping` 用一次 console round-trip 完成“工具存在性 + ping”两件事，不再依赖 macOS 专用的 `system_profiler`；Host 地址改走跨平台的 `host_bt_identity()`（macOS `system_profiler`、Windows WinRT）；
- `precheck/01_system_check.sh` 单独报告 `l2ping=present|missing`，`bt_conn.sh` 也先做同样的三态判断；这两处只做日志提示，**没有**自动把 BT 行从计划里删掉。

首件策略不变：先用首片 DUT 跑一次，若日志出现 `BT_L2CAP_TOOL_MISSING`，说明该产品镜像没带 bluez 工具，正式计划关闭/删除 BT L2CAP 行；若出现 `BT_L2CAP_UNCONFIGURED`，先修 Host 蓝牙地址；只有 `BT_L2CAP_FAIL`（有 `l2ping`、地址有效、无回包）才按 DUT 链路失败处理。


## 7. 复现

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/build_fct_only_plan.py
# 可选：--hw A --sw A --plan-version 1.3.2 --out projects/FRDM-IMX93/release
```

脚本退出码：0 = 41/41 一致且校验通过；2 = 有差异（会逐条打印）；3 = 校验有问题。

## 8. 接板当天的清单

1. 把 `COM4` 改成实际枚举到的口；填 Router PSK 与 BT MAC。
2. `assets_FRDM-IMX93/` 下的 `load_rf_drivers.sh`、`connect_wifi.sh`、`frdm_imx93_board_test.zip` 必须存在，否则 Y06 serial_put 会失败。
3. 先单步跑 Y01–Y03（上电、等 login、提权），再整段跑；Y39 取回的 `fat.log` 会进 DUT report。
4. Wi-Fi 的 `iperf3` server 由 MTK 在每行开始前自动拉起（复用健康的 5201 监听，否则启动 `iperf3 -s`；下一次 iperf 行会重启，应用退出时关闭）。Windows 包已内置 `iperf3.exe` + `cygwin1.dll`，Host 无需安装 iperf3，只需拥有计划里的 `192.168.71.8`；找不到二进制时该行报 ERROR `iperf server unavailable`，不判 DUT FAIL。
5. BT 的 `l2ping` 仍**不做**自动 preflight：首片 DUT 跑一次，按日志里的 `BT_L2CAP_TOOL_MISSING` / `BT_L2CAP_UNCONFIGURED` / `BT_L2CAP_FAIL` 三态决定正式计划是否保留该行。`precheck/01_system_check.sh` 会额外打印 `l2ping=present|missing` 供留档，但不会替操作员改计划。

## 9. 接上真机后的收口（2026-12-11）

41 条在 Windows 真机 `DLRM9K3` + FRDM-IMX93-1104 上跑到末行。这一轮只改了两处 YAML；其余问题都在引擎侧，YAML 不动。

### 9.1 YAML 改了两处

| 行 | 字段 | 改前 | 改后 | 原因 |
|---|---|---|---|---|
| `Pull FAT log` | `fct_serial_transfer.local` | `{{dut_report}}` | `{{dut_report}}/fat.log` | `serial_pull` 的 `local` 必须是文件；`{{dut_report}}` 是 run 目录，`fct_exec._run_serial_transfer` 会明确拒收目录（M231） |
| `BT L2CAP ping` | `capture_timeout` | `30.0` | `20.0` | 实机判定约 13 s 内出结果；20 s 足够，缩短地址/工具异常时的假 FAIL 等待 |

`BT L2CAP ping` 的 `send` 仍保留 `{{host_bt_addr}}` 与 `{` 保护判断。M230 起 `fct_vars.build_static_variables()` 在该字段为空时自动取本机适配器地址（Windows 实测 `2C:6D:C1:AB:93:60`）；仍取不到才保留 token，让 DUT 打印 `BT_L2CAP_UNCONFIGURED` + `BT_L2CAP_FAIL`，不再空地址跑 `l2ping`。

### 9.2 引擎侧配套（不改 YAML，但决定这些行能不能过）

- M226–M229：iPerf3 JSON 解析——等根级 `}`、剥 C0 控制字节、修复串口 4 KB 边界重放的残片行。
- M230：Host 蓝牙地址自动发现。
- M232：`serial_pull` 改为主机按块 ACK 的流控，解决 8 KB console 环形缓冲在 216 KB 日志下的丢块。
- Excel 基线同步：`Load RF drivers` 40→90 s、`Wi-Fi Ping` 30→60 s、`BT discoverable` 5→30 s，与实机验证过的 YAML 预算一致，重建脚本恢复 0 差异。

### 9.3 Release 重建

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/build_fct_only_plan.py \
  --hw A --sw A --plan-version 1.3.2 --out projects/FRDM-IMX93/release
```

输出：`excel_rows=41`、`yaml_cases=41`、`reloaded_cases=41`、`validation_issues=[]`、`plan_scope=fct`、`plan_version=1.3.2`。
重建后的 `..._project.yaml` 中 `Pull FAT log.local` 已是 `{{dut_report}}/fat.log`，`BT L2CAP ping.capture_timeout` 为 `20.0`。

### 9.4 全量结果

35 行续跑（前 6 行沿用早前 PASS）：32 PASS / 3 FAIL，其中 `Pull FAT log` 修复后单行复验 PASS，折算 33 PASS / 2 FAIL。两项残留 FAIL 都是台架条件，不是产品判据：

- `FAT: Storage (MMC/SD)`：FAT 报告 `has_sd: false`，板上没插 SD 卡；同一段的 eMMC 读写 `W=21.09MB/s R=28.34MB/s VERIFY=OK` 为 PASS。
- `FAT: Ethernet ports`：报告要求 `eth0 ↔ eth1` 自环线/治具，现场未接；`eth0` 无 link、`eth1` 被占。

证据：`projects/fct_frdm_imx93/runs/..._20261211-222844/`（全量）、`..._20261211-224806/fat.log`（216018 字节，M232 验证产物）。

## 10. SD 卡复测与 M236（2026-12-12）

板子重新上电、SD 卡已插好，启用 37 条（跳过 4 条已满足的前置 + 2 条 ICT）。结果：**34 PASS / 1 FAIL / 2 DONE**，唯一 FAIL 仍是 `FAT: Ethernet ports`。

- `FAT: Storage (MMC/SD)` 已 **PASS**，确认上一轮是缺卡而不是代码缺陷。
- `Deploy test assets to DUT` 已 **PASS**：1.2 MB zip + 3 个脚本，921600 baud，113 s，4 个文件 MD5 全部一致。
- `Pull FAT log` 已 **PASS**：214,189 字节，125 s。
- `FAT: Ethernet ports` 仍 FAIL：`eth0` 无 link、`eth1` `Device or resource busy`；这一行要求 `eth0 ↔ eth1` 自环线/治具，现场没有接。`FAT: Ethernet throughput` 反而 PASS（15.64 s），因为它在 network namespace 里配对，不建立物理 link。接上自环线后单行重跑即可。

### 10.1 M236：分片必须小于 DUT 的 4096 字节行缓冲

`serial_transfer.CHUNK_B64` 从 512 改为 4000。原因不是协议，而是 DUT 的 canonical line 上限：

- 512 字符/块时，1.2 MB 需要 3,223 块，每块一次 shell `read` + ACK，光协议开销就超过 300 s 部署预算；
- 4000 字符/块时，`PUT_CHUNK <seq> <data>` 整行 4,018 字节，仍在 4096 以内；块数降到 413，部署 113 s 完成；
- 8192 字符会超行缓冲，尾部被 shell 当成命令执行，实测会把会话踢回 login，禁止使用。

对应测试：`tests/engine/test_m46_serial_transfer.py::test_chunk_line_stays_below_the_dut_canonical_limit`。Mac 全量 `tests/engine`：1272 passed / 7 skipped。

证据：`projects/fct_frdm_imx93/runs/FRDM-IMX93-1104_i.MX93_FRDM-IMX93_RevA_EVT(Proto-1)_20261212-192741/`（含 214,189 字节 `fat.log`）。
