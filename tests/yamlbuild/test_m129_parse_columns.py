"""M129 -> M169: node 02 shows Parsed Nets and Other Nets side by side."""

from __future__ import annotations

from PySide6.QtCore import QPoint

from mtkgui.gui.yamlbuild.parse_nets_v2_panel import ParseNetsV2Panel


def test_parsed_and_other_nets_sit_in_two_columns():
    panel = ParseNetsV2Panel()
    try:
        # M169: the default two-table window (the splitter needs the room)
        panel.resize(1500, 900)
        panel.show()
        panel.layout().activate()

        left = panel.table.mapTo(panel, QPoint(0, 0))
        right = panel.table_other.mapTo(panel, QPoint(0, 0))
        assert left.x() + panel.table.width() < right.x(), \
            "tables must not overlap"
        assert abs(left.y() - right.y()) <= 6, \
            "the two tables share one row (left/right layout)"
        assert panel.table.width() > panel.table.height(), \
            "tables are wider than tall"
        assert panel.table_other.width() > panel.table_other.height(), \
            "tables are wider than tall"
    finally:
        panel.deleteLater()
