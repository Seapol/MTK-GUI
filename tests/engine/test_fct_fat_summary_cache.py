# -*- coding: utf-8 -*-
"""M238: one suite run feeds every FAT row.

The FRDM-IMX93 FCT plan used to run ``fat.py --only-tests <id>`` once per
row: 24 script starts, 24 setup banners and ~9 minutes.  Now the first
FAT row runs the whole suite once, the Summary table lands on the run
context, and every later FAT row picks its own item out of it.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mtkgui.engine.fct_exec import (
    VERDICT_ERROR,
    VERDICT_FAIL,
    VERDICT_PASS,
    VERDICT_SKIP,
    FctStep,
    execute_fct_step,
    make_virtual_context,
)
from mtkgui.engine.steps import display_text
from mtkgui.engine.results import StepStatus

SUMMARY_TEXT = """========== FRDM-i.MX93 FAT Board Test Report ==========

Summary:
--------------------------------------------------------------------------------------------
Index   Test Name                                     Status        Duration    
--------------------------------------------------------------------------------------------
1       Script information                            INFO              0.00s
2       Root privilege                                PASS              0.00s
3       Python version                                INFO              0.00s
4       Kernel                                        INFO              0.00s
5       OS release                                    INFO              0.00s
6       Board / SoC detection                         PASS              0.00s
7       Memory                                        PASS              0.00s
8       memtester start                               INFO              0.00s
9       memtester                                     PASS              0.83s
10      MMC/eMMC/SD presence                          PASS              0.01s
11      MMC/eMMC/SD read/write speed                  PASS              4.92s
12      lsblk                                         INFO              4.94s
13      Root filesystem                               INFO              4.97s
14      Network interfaces                            PASS              0.09s
15      Ethernet ports                                PASS              0.03s
16      Ethernet throughput                           PASS             15.80s
17      USB sysfs                                     PASS              0.03s
18      lsusb                                         INFO              0.07s
19      USB1_C / USB2_A U-disk presence               PASS              0.03s
20      USB1_C / USB2_A U-disk read/write speed       PASS              1.49s
21      Audio ALSA devices                            PASS              0.04s
22      MQS audio playback                            FAIL            559.36s
23      PDM audio capture                             SKIP              0.02s
24      HDMI connector                                PASS              0.00s
25      HDMI visual output                            PASS              0.07s
26      Wi-Fi                                         FAIL              0.04s
27      Bluetooth                                     PASS             13.25s
28      I2C bus                                       PASS              0.00s
29      I2C scan                                      INFO              0.06s
30      GPIO chips                                    PASS              0.00s
31      gpiodetect                                    INFO              0.03s
32      CAN interfaces                                PASS              0.00s
33      UART devices                                  PASS              0.01s
34      Thermal                                       PASS              0.00s
35      LEDs                                          PASS              0.00s
36      Kernel modules                                INFO              0.00s
37      dmesg warning scan                            WARN              0.03s
--------------------------------------------------------------------------------------------

Result Count:
  PASS : 22
  FAIL : 2
  WARN : 1
  INFO : 11
  SKIP : 1

Overall result: FAIL
"""

INFO_ITEMS = ("Script information,Python version,Kernel,OS release,"
              "memtester start,lsblk,Root filesystem,lsusb,I2C scan,"
              "gpiodetect,Kernel modules")

SUITE_CMD = ("cd /root/fct_assets/frdm_imx93_board_test && "
             "python3 -u fat.py --mqs-no-user-confirm --no-progress")


def _suite_step(**over):
    params = {"fct_console": True, "kind": "send", "send": SUITE_CMD,
              "parse_summary": True, "fat_item": "Root privilege",
              "expect_pass_re": "Overall result:",
              "expect_fail_re": "Overall result: FAIL",
              "capture_is_expected": True, "capture_timeout": 0.3}
    params.update(over)
    return FctStep(name="FAT: Root privilege", category="Console",
                   type="serial", channel="ser1", timeout_s=0.4,
                   params=params)


def _item_step(name, item, **over):
    params = {"fct_console": True, "kind": "send", "send": "",
              "send_enabled": False, "capture_enabled": False,
              "fat_item": item}
    params.update(over)
    return FctStep(name=name, category="Console", type="serial",
                   channel="ser1", timeout_s=5.0, params=params)


def _ctx_with_suite(**over):
    ctx, _ = make_virtual_context({"ser1": SUMMARY_TEXT.splitlines()})
    out = execute_fct_step(_suite_step(**over), ctx)
    return ctx, out


# --------------------------------------------------------------- suite row
def test_suite_row_judges_its_own_item_and_fills_the_cache():
    ctx, out = _ctx_with_suite()
    assert out.verdict == VERDICT_PASS
    assert out.reason.startswith("PASS (")
    items = ctx.fat_cache["items"]
    assert len(items) == 37
    assert items["memtester"]["duration_s"] == 0.83


def test_suite_row_keeps_the_run_when_the_suite_ends_fail():
    """Two suite items FAIL but this row's own item PASSed - the row is
    PASS, the FAILs surface on their own rows."""
    ctx, out = _ctx_with_suite()
    assert out.verdict == VERDICT_PASS
    assert ctx.fat_cache["items"]["wi-fi"]["status"] == "FAIL"


# --------------------------------------------------------------- item rows
def test_item_row_pass_reads_the_cache_without_sending():
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(_item_step("FAT: Bluetooth", "Bluetooth"), ctx)
    assert out.verdict == VERDICT_PASS
    assert out.reason == "PASS (13.25s)"


def test_item_row_fail_maps_to_fail():
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(_item_step("FAT: Wi-Fi", "Wi-Fi"), ctx)
    assert out.verdict == VERDICT_FAIL
    assert out.reason == "FAIL (0.04s)"


def test_pdm_skip_maps_to_mtk_ignore():
    """fat.py SKIP == MTK Ignore (user decision 2026-12-13)."""
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(
        _item_step("FAT: PDM capture", "PDM audio capture"), ctx)
    assert out.verdict == VERDICT_SKIP
    assert display_text(StepStatus.IGNORED) == "IGNORE"


def test_info_block_collapses_into_one_ignore_row():
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(
        _item_step("FAT: diagnostics", INFO_ITEMS), ctx)
    assert out.verdict == VERDICT_SKIP
    assert out.reason == "11 items: INFO 11"
    assert len(out.sub_items) == 11


def test_warn_item_maps_to_mtk_ignore():
    """M267: fat.py WARN is advisory only -> MTK IGNORE, never WARN."""
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(
        _item_step("FAT: dmesg warning scan", "dmesg warning scan"), ctx)
    assert out.verdict == VERDICT_SKIP
    assert display_text(StepStatus.WARN) == "IGNORE"


def test_storage_row_aggregates_two_items():
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(_item_step(
        "FAT: Storage (MMC/SD)",
        "MMC/eMMC/SD presence,MMC/eMMC/SD read/write speed"), ctx)
    assert out.verdict == VERDICT_PASS
    assert out.reason == "2 items: PASS 2"


def test_item_name_tolerates_spacing():
    """'Board/SoC detection' in the plan vs 'Board / SoC detection' in
    the table."""
    ctx, _ = _ctx_with_suite()
    out = execute_fct_step(
        _item_step("FAT: Board/SoC detection", "Board/SoC detection"), ctx)
    assert out.verdict == VERDICT_PASS


def test_item_row_without_a_suite_run_is_error():
    ctx, _ = make_virtual_context({"ser1": ["root@imx93:~#"]})
    out = execute_fct_step(_item_step("FAT: Wi-Fi", "Wi-Fi"), ctx)
    assert out.verdict == VERDICT_ERROR
    assert "has not run" in out.reason


def test_item_row_pops_the_operator_dialog_when_the_suite_passed():
    ctx, _ = _ctx_with_suite()
    ctx.human_confirm = lambda step: False
    out = execute_fct_step(
        _item_step("FAT: Bluetooth", "Bluetooth", fat_confirm=True), ctx)
    assert out.verdict == VERDICT_FAIL
    assert "did not confirm" in out.reason


def test_item_row_passes_when_the_operator_confirms():
    ctx, _ = _ctx_with_suite()
    ctx.human_confirm = lambda step: True
    out = execute_fct_step(
        _item_step("FAT: Bluetooth", "Bluetooth", fat_confirm=True), ctx)
    assert out.verdict == VERDICT_PASS


def test_item_row_never_asks_when_the_suite_failed():
    """A failed aplay needs no operator: there is nothing to listen to."""
    ctx, _ = _ctx_with_suite()
    calls = []
    ctx.human_confirm = lambda step: calls.append(step.name) or True
    out = execute_fct_step(
        _item_step("FAT: MQS playback", "MQS audio playback",
                   fat_confirm=True), ctx)
    assert out.verdict == VERDICT_FAIL
    assert out.reason == "FAIL (559.36s)"
    assert calls == []


# ------------------------------------------------ run-scoped cache (GUI)
def test_run_scoped_cache_feeds_a_later_row_with_its_own_context():
    """The GUI builds a fresh FctContext per row (runner.py).  The parsed
    Summary therefore lives on the RUN, not on the context: a read-out
    row that arrives in a later context must still resolve, otherwise
    every row after the suite reports ERROR 'the fat.py suite has not run
    in this run' (seen on the FRDM-IMX93 bench, 2026-12-15)."""
    from mtkgui.engine.fct_exec import FctContext

    shared: dict = {}
    suite_ctx, channels = make_virtual_context(
        {"ser1": SUMMARY_TEXT.splitlines()})
    suite_ctx.fat_cache = shared
    assert execute_fct_step(_suite_step(), suite_ctx).verdict == VERDICT_PASS
    assert shared.get("items"), "the suite row did not fill the cache"

    later_ctx = FctContext(channels=channels, station_id="STATION-A",
                           user="op", log_sink=lambda _m: None)
    later_ctx.fat_cache = shared
    out = execute_fct_step(
        _item_step("FAT: Bluetooth", "Bluetooth"), later_ctx)
    assert out.verdict == VERDICT_PASS
    assert out.reason == "PASS (13.25s)"


def test_an_unshared_cache_is_the_regression_this_pins():
    """Same two rows, but the second context carries its own dict: the
    read-out row must fail loudly, which is what the bench saw."""
    from mtkgui.engine.fct_exec import FctContext

    suite_ctx, channels = make_virtual_context(
        {"ser1": SUMMARY_TEXT.splitlines()})
    assert execute_fct_step(_suite_step(), suite_ctx).verdict == VERDICT_PASS

    later_ctx = FctContext(channels=channels, station_id="STATION-A",
                           user="op", log_sink=lambda _m: None)
    out = execute_fct_step(
        _item_step("FAT: Bluetooth", "Bluetooth"), later_ctx)
    assert out.verdict == VERDICT_ERROR
    assert "has not run" in out.reason
