# -*- coding: utf-8 -*-
"""M163-D3: headless text-fit audit (§3.8 / §3.9 of the M162 sweep).

The M162 report described text fit in prose.  This module measures it,
without new QSS and without a new dependency:

* ``label_height``   - a ``QLabel`` shorter than ``fontMetrics().height()
                       + 8`` (2 x 4 px breathing room) clips its own text;
* ``input_text``     - a one-line ``QLineEdit`` narrower than the longest
                       real sample from ``examples/*.yaml`` + 16 px, so a
                       value of that family cannot be read;
* ``input_narrow``   - any input narrower than 108 px (the §3.9 floor for
                       free text with a short typical value, and below the
                       88 px numeric band);
* ``input_oversized``- any input wider than 1.6 x its ``sizeHint()``.

The sample family follows the widget's own hint (placeholder / text /
tooltip): a path-like hint is measured against the longest path sample, a
host-like hint against the longest IPv4 sample, everything else against
the longest short token.  That keeps a 534-character shell command from
condemning every field on the page while still catching a 96 px path
field.

Everything is read-only; a widget that raises is skipped, never aborting
the sweep.
"""
from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDoubleSpinBox,
    QFontComboBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from .layout_audit import _inside_item_view, widget_path

#: inputs measured by the sizing rules
_INPUT_CONTROLS = (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
                   QDateTimeEdit, QFontComboBox)
#: compound inputs whose inner QLineEdit is an implementation detail
_COMPOUND_PARENTS = (QSpinBox, QDoubleSpinBox, QComboBox,
                     QDateTimeEdit, QFontComboBox)

#: a free-text field narrower than this cannot carry a real value (§3.9)
MIN_INPUT_WIDTH = 108
#: numeric inputs follow the §3.9 numeric band (88 .. 110 px)
MIN_NUMERIC_WIDTH = 88
#: a field wider than this multiple of its sizeHint is stretched
MAX_INPUT_RATIO = 1.6
#: shortest-breathe room for a label's line box (2 x 4 px)
LABEL_BREATHING = 8
#: longest token treated as a "short" field sample
_SHORT_SAMPLE_MAX = 48

_HOST_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


@dataclass(frozen=True)
class TextFitIssue:
    """One finding (rule / widget path / detail)."""

    rule: str
    widget_path: str
    widget_type: str
    detail: str

    def __str__(self) -> str:
        return (f"[{self.rule}] {self.widget_path} - {self.detail}")


def _walk_strings(value, out: list[str]) -> None:
    if isinstance(value, dict):
        for item in value.values():
            _walk_strings(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk_strings(item, out)
    elif isinstance(value, str) and value.strip():
        out.append(value)


def example_samples(root: str = "examples") -> list[str]:
    """Every single-line string in ``<root>/**/*.yaml`` (empty when none).

    A missing folder is not an error - the audit simply has no samples
    and the sample rule reports nothing.
    """
    import yaml

    samples: list[str] = []
    for path in sorted(glob.glob(os.path.join(root, "**", "*.yaml"),
                                 recursive=True)):
        try:
            with open(path, encoding="utf-8") as handle:
                for document in yaml.safe_load_all(handle):
                    _walk_strings(document, samples)
        except (OSError, yaml.YAMLError):
            continue
    return [text for text in samples if "\n" not in text]


def _looks_like_path(text: str) -> bool:
    return "/" in text or "\\" in text


def _family(value: str) -> str:
    if _looks_like_path(value):
        return "path"
    if _HOST_RE.match(value.strip()):
        return "host"
    return "short"


def _sample_for(hint: str, samples: list[str]) -> str:
    """The longest sample of the widget's own family ("" when none)."""
    family = _family(hint)
    best = ""
    for sample in samples:
        if family == "path":
            if not _looks_like_path(sample) or len(sample) > 120:
                continue
        elif family == "host":
            if not _HOST_RE.match(sample.strip()):
                continue
        else:
            stripped = sample.strip()
            if (not stripped or any(ch.isspace() for ch in stripped)
                    or len(stripped) > _SHORT_SAMPLE_MAX
                    or _looks_like_path(stripped)
                    or _HOST_RE.match(stripped)):
                continue
        if len(sample) > len(best):
            best = sample
    return best


def _hint(widget: QWidget) -> str:
    parts = []
    for getter in ("placeholderText", "text", "toolTip"):
        method = getattr(widget, getter, None)
        if callable(method):
            try:
                parts.append(str(method() or ""))
            except RuntimeError:            # deleted C++ object
                return ""
    return " ".join(parts)


def _is_internal_editor(widget: QWidget) -> bool:
    return (isinstance(widget, QLineEdit)
            and isinstance(widget.parentWidget(), _COMPOUND_PARENTS))


def _min_width(widget: QWidget) -> int:
    """The §3.9 floor for this widget family (numeric band is 88 px)."""
    if isinstance(widget, (QSpinBox, QDoubleSpinBox, QDateTimeEdit)):
        return MIN_NUMERIC_WIDTH
    return MIN_INPUT_WIDTH


def audit_text_fit(root: QWidget,
                   samples: list[str] | None = None
                   ) -> list[TextFitIssue]:
    """Audit *root* and its visible children; returns the findings."""
    if samples is None:
        samples = example_samples()
    issues: list[TextFitIssue] = []
    try:
        candidates = [root] + root.findChildren(QWidget)
    except RuntimeError:                    # pragma: no cover
        return issues
    for widget in candidates:
        try:
            if not widget.isVisibleTo(root):
                continue
            if _inside_item_view(widget):
                continue
            if widget.width() <= 0 or widget.height() <= 0:
                continue
            path = widget_path(root, widget)
            issues.extend(_audit_label(widget, path))
            issues.extend(_audit_input(widget, path, samples))
        except RuntimeError:                # deleted during the sweep
            continue
    return issues


def _audit_label(widget: QWidget, path: str) -> list[TextFitIssue]:
    """A label with an EXPLICIT height cap below the font band.

    A label laid out by its layout carries whatever the style gives it
    (21 px for the 15 px base font) and is fine; the defect §3.8 names is
    ``setFixedHeight(...)`` smaller than ``fontMetrics().height() + 8``,
    so only an explicit height policy is judged.
    """
    if not isinstance(widget, QLabel) or not widget.text().strip():
        return []
    fixed = widget.minimumHeight() == widget.maximumHeight()
    if not fixed:
        return []
    needed = widget.fontMetrics().height() + LABEL_BREATHING
    if widget.minimumHeight() >= needed:
        return []
    return [TextFitIssue(
        "label_height", path, "QLabel",
        f"fixed height={widget.minimumHeight()}px < fontMetrics "
        f"{widget.fontMetrics().height()}px + 8")]


def _audit_input(widget: QWidget, path: str,
                 samples: list[str]) -> list[TextFitIssue]:
    if not isinstance(widget, _INPUT_CONTROLS):
        return []
    if _is_internal_editor(widget):
        return []
    issues: list[TextFitIssue] = []
    hint = _hint(widget)
    sample = _sample_for(hint, samples)
    if isinstance(widget, QLineEdit) and sample:
        need = widget.fontMetrics().horizontalAdvance(sample) + 16
        if need > widget.width():
            issues.append(TextFitIssue(
                "input_text", path, type(widget).__name__,
                f"width={widget.width()}px < sample {len(sample)} chars "
                f"({need}px)"))
    if widget.width() < _min_width(widget):
        issues.append(TextFitIssue(
            "input_narrow", path, type(widget).__name__,
            f"width={widget.width()}px < {_min_width(widget)}px"))
    hint_width = widget.sizeHint().width()
    if hint_width > 0 and widget.width() > hint_width * MAX_INPUT_RATIO:
        # M244: a field sitting exactly on its OWN width floor is a
        # deliberate design width, not a layout stretch - the Run Control
        # Long Run / Interval box carries an 88 px numeric floor
        # (M163-D3 §3.9 band) and a Windows font only needs a 45 px
        # hint, which made the ratio rule read a fixed floor as
        # "stretched".  Stretched fields always exceed their floor.
        at_own_floor = widget.width() <= widget.minimumWidth()
        if not at_own_floor:
            issues.append(TextFitIssue(
                "input_oversized", path, type(widget).__name__,
                f"width={widget.width()}px > {MAX_INPUT_RATIO} x sizeHint "
                f"{hint_width}px"))
    return issues


def format_report(issues: list[TextFitIssue]) -> str:
    """One line per finding + a four-rule count summary."""
    lines = [str(issue) for issue in issues]
    counts = {rule: 0 for rule in ("label_height", "input_text",
                                   "input_narrow", "input_oversized")}
    for issue in issues:
        counts[issue.rule] = counts.get(issue.rule, 0) + 1
    lines.append("TOTAL " + ", ".join(f"{rule} {count}"
                                      for rule, count in counts.items()))
    return "\n".join(lines)
