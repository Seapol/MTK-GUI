# -*- coding: utf-8 -*-
"""M62: known layout-audit issues (the acceptance baseline).

Every entry is keyed by a widget-path PREFIX and holds the EXACT
signature(s) tolerated below it (``kind|widget class|detail`` - see
:meth:`mtkgui.gui.layout_audit.LayoutIssue.signature`).  A new issue
whose signature is absent here fails ``tests/gui/test_layout_audit.py``
- there is no blanket path-level suppression.

The first-run inventory (reports/m62_layout_audit_report.txt) fixed the
clipped fixed-width control family (two 18px collapse arrows -> 24px,
the M61 Config button) and the oversized Virtual Fault percentage
spinners (200px cap); everything below is either a deliberate design
trade-off or needs a design decision.
"""

#: widget-path prefix -> whitelisted issue signatures (with reasons)
KNOWN_ISSUES: dict[str, list[str]] = {
    # ChannelAllocationPage / ExportPage --------------------------------
    # M244 closed both former overflow_x entries: the allocation summary
    # now word-wraps (it used to report a 438 px size hint) and the export
    # action row uses two shorter captions (603 px -> fits the page body).
    # Service pages (Pipeline / Queue / Fleet) -------------------------------
    # Fixed-width batch/device entry fields sit in compact action rows;
    # the measured widths fit the short identifiers they accept.
    "PipelinePage": [
        "input_narrow|QLineEdit|width=99px < sizeHint=158px (80%)",
    ],
    "QueuePage": [
        "input_narrow|QLineEdit|width=123px < sizeHint=158px (80%)",
    ],
    "FleetPage": [
        "input_narrow|QLineEdit|width=88px < sizeHint=158px (80%)",
    ],
    # ImportBrowserSessionDialog --------------------------------------------
    # The cookie/FedAuth import lines span the dialog width by design
    # (same QFormLayout stretch as SharePointUploadDialog).
    "ImportBrowserSessionDialog": [
        "input_oversized|QLineEdit|width=512px sizeHint=158px content-length=0",
        "input_oversized|QLineEdit|width=480px sizeHint=158px content-length=0",
    ],
    # EquipmentPage ----------------------------------------------------------
    "EquipmentPage": [
        # M61 130px name minimum; long entry labels elide (design decision)
        "clipped|QLabel|width=130px < sizeHint=137px (minimumSizeHint=137px)",
        "clipped|QLabel|width=130px < sizeHint=145px (minimumSizeHint=145px)",
        "clipped|QLabel|width=130px < sizeHint=177px (minimumSizeHint=177px)",
        # M65: ... like the longer "Wired & Wireless Network" label
        "clipped|QLabel|width=130px < sizeHint=181px (minimumSizeHint=181px)",
        # 240px minimum left column + entry content (design decision);
        # M65: the longer entry labels raise the content hint to 323px.
        # The standalone factory page measures a 306px viewport; once
        # mounted inside the (wider) MainWindow tab it measures 318px.
        "overflow_x|QScrollArea|content sizeHint=321px > viewport=306px "
        "(horizontal scrollbar)",
        "overflow_x|QScrollArea|content sizeHint=321px > viewport=318px "
        "(horizontal scrollbar)",
        # M193: the 320px left floor plus the block-diagram canvas can
        # exceed the 800px offscreen audit viewport; real station
        # monitors are wider and the split stays 25 / 75 there.
        "overflow_x|QScrollArea|content sizeHint=754px > viewport=533px "
        "(horizontal scrollbar)",
    ],
    # MainWindow -------------------------------------------------------------
    # Run Control is squeezed by the top-row splitter at the 1020px default
    # window width - the group is 190px wide while it needs 370px.  Raising
    # its minimum would force a wider default window (design decision -> M63).
    "MainWindow": [
        "clipped|QDoubleSpinBox|width=33px < minimumSizeHint=98px",
        "clipped|QGroupBox|width=190px < sizeHint=370px (minimumSizeHint=370px)",
        "clipped|QLabel|width=33px < sizeHint=59px (minimumSizeHint=59px)",
        "clipped|QLabel|width=33px < sizeHint=68px (minimumSizeHint=68px)",
        "clipped|QLineEdit|width=0px < minimumSizeHint=16px",
        "clipped|QSpinBox|width=33px < minimumSizeHint=87px",
        "input_narrow|QDoubleSpinBox|width=33px < sizeHint=98px (80%)",
        "input_narrow|QLineEdit|width=0px < sizeHint=106px (80%)",
        "input_narrow|QLineEdit|width=48px < sizeHint=106px (80%)",
        "input_narrow|QLineEdit|width=36px < sizeHint=158px (80%)",
        # v2-3d: the same form stretch, re-measured after the node 01
        # rebuild widened the parameter group
        "input_narrow|QLineEdit|width=108px < sizeHint=158px (80%)",
        "input_narrow|QSpinBox|width=33px < sizeHint=87px (80%)",
        "overlap|QPushButton/QPushButton|intersection 71x62px",
        # status-bar widgets are placed by hand; cosmetic (design decision)
        "overlap|InstrumentStatusBar/QLabel|intersection 75x21px",
        # status-bar text elides by design
        "clipped|QLabel|width=146px < sizeHint=163px (minimumSizeHint=163px)",
        "clipped|QLabel|width=146px < sizeHint=208px (minimumSizeHint=208px)",
        # the offscreen test screen is 800x800; real monitors are larger.
        # 1322x1030 is the STABLE sizeHint after run_sweep primes one
        # MainWindow (the first-in-process window measures 1322x1024 and
        # every later one 1322x1030 - see layout_audit._prime_layout).
        "undersize|MainWindow|sizeHint 1322x1030px exceeds screen 800x800px",
    ],
    # SharePointSignInDialog ------------------------------------------------
    "SharePointSignInDialog": [
        # the sign-in URL line spans the dialog by design
        "input_oversized|QLineEdit|width=878px sizeHint=158px content-length=0",
    ],
    # SharePointUploadDialog ------------------------------------------------
    "SharePointUploadDialog": [
        # form fields follow the dialog width (QFormLayout stretch); cosmetic
        "input_oversized|QComboBox|width=591px sizeHint=195px content-length=5",
        "input_oversized|QLineEdit|width=545px sizeHint=158px content-length=19",
        "input_oversized|QLineEdit|width=581px sizeHint=158px content-length=0",
    ],
    # YamlBuildPage ---------------------------------------------------------
    "YamlBuildPage": [
        # compact numeric entry; 120px fits the short content (design)
        "input_narrow|QLineEdit|width=120px < sizeHint=158px (80%)",
        # scrollable content may legitimately scroll (design decision)
        "overflow_x|QScrollArea|content sizeHint=896px > viewport=521px "
        "(horizontal scrollbar)",
    ],
    # YamlBuildWizardHost ---------------------------------------------------
    # v2-3e: the mounted wizard embeds the Design Input panel at full tab
    # width; its QFormLayout grows the fields to the body (same accepted
    # stretch as YamlBuildPage / the block-config dialogs - cosmetic)
    "QWidget#YamlBuildWizardHost": [
        "input_oversized|QLineEdit|width=1226px sizeHint=158px "
        "content-length=0",
        "input_oversized|QComboBox|width=1226px sizeHint=186px "
        "content-length=13",
    ],
    # equipment dialogs ------------------------------------------------------
    "_BlockConfigDialog": [
        # form fields follow the dialog width (QFormLayout stretch); cosmetic
        "input_oversized|QLineEdit|width=506px sizeHint=158px content-length=8",
    ],
    "_GroupConfigDialog": [
        # form fields follow the dialog width (QFormLayout stretch); cosmetic
        "input_oversized|QLineEdit|width=456px sizeHint=158px content-length=7",
    ],
    "_InstrumentDialog": [
        # form fields follow the dialog width (QFormLayout stretch); cosmetic
        # (v2-3d: re-measured - the dialog grew a section, so the same
        # family of rows now reports wider widths)
        "input_oversized|QComboBox|width=835px sizeHint=99px content-length=4",
        "input_oversized|QLineEdit|width=772px sizeHint=158px content-length=3",
        "input_oversized|QLineEdit|width=772px sizeHint=158px content-length=4",
        "input_oversized|QComboBox|width=726px sizeHint=146px "
        "content-length=15",
        "input_oversized|QLineEdit|width=692px sizeHint=140px "
        "content-length=15",
    ],
    # node dialogs (M185 E first audited the seven wizard nodes) ------------
    # QFormLayout / row layouts stretch short fields to the dialog body
    # width (cosmetic, same accepted stretch as the dialogs above).
    # M254b-fix: the firmware editor is deliberately full width - ISSUE-07
    # asked for the Pass / Fail keyword combos to be as long as the Command
    # row, and the M254b direction dropped the 180 px cap.  The measured
    # widths below are that intent, not an unbounded stretch; no overflow
    # or other node-dialog finding is listed here.
    "QDialog / QScrollArea / QWidget#qt_scrollarea_viewport / "
    "FirmwareConfigPanel": [
        "input_oversized|QLineEdit|width=337px sizeHint=108px "
        "content-length=0",
        "input_oversized|KeywordCombo|width=421px sizeHint=111px "
        "content-length=0",
        "input_oversized|KeywordCombo|width=421px sizeHint=109px "
        "content-length=0",
        "input_oversized|QLineEdit|width=359px sizeHint=108px "
        "content-length=0",
        "input_oversized|QLineEdit|width=361px sizeHint=108px "
        "content-length=0",
        "input_oversized|QLineEdit|width=445px sizeHint=108px "
        "content-length=0",
    ],
    "QDialog / QScrollArea / QWidget#qt_scrollarea_viewport / "
    "BuildFctSequencePanel": [
        "input_oversized|QComboBox|width=299px sizeHint=76px content-length=0",
        "input_oversized|QComboBox|width=299px sizeHint=82px content-length=5",
        "input_oversized|QComboBox|width=299px sizeHint=97px content-length=9",
        "input_oversized|QDoubleSpinBox|width=299px sizeHint=86px "
        "content-length=1",
        "input_oversized|QSpinBox|width=299px sizeHint=45px content-length=1",
    ],
}

#: windows the sweep cannot build with ``None`` service deps (elaborate
#: mocks are forbidden) -> the reason shown in the audit report
SKIPPED_WINDOWS: dict[str, str] = {
    "AuditPage": "needs AccessControl + AuditLog services (no stub)",
    "ClusterPage": "needs a ClusterScheduler service (no stub)",
    "QueuePage": "needs a TaskQueue service (no stub)",
    "UploadPage": "needs a SharePointUploader service (no stub)",
    "ResourcePage": "needs a ResourceManager service (no stub)",
    "FleetPage": "needs a ClusterHub service (no stub)",
}


def is_whitelisted(issue, path=None) -> bool:
    """True only when the EXACT signature is registered below a prefix.

    An absent entry (or a different signature) is NEVER tolerated - a
    new defect must surface in the audit run.
    """
    target = path or issue.widget_path
    for prefix, signatures in KNOWN_ISSUES.items():
        if target.startswith(prefix) and issue.signature() in signatures:
            return True
    return False
