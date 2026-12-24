"""Dialog geometry helpers.

2026-10-26 (user report): big config dialogs - the FCT / ICT
sequence builders, the SharePoint dialogs - could grow taller than
the screen, pushing the Ok / Cancel row below the taskbar where it
was unreachable, and they carried no minimize / maximize buttons.

Every config dialog now routes its ``resize()`` through
:func:`fit_dialog`:

* the height is clamped to the screen's available area (taskbar
  excluded) so the bottom button row always stays visible;
* ``WindowMinimizeButtonHint`` / ``WindowMaximizeButtonHint`` /
  ``WindowResizeableHint`` are added, so the dialog supports
  minimize, maximize and free resizing;
* the ``_dlg_enlarged`` property is set, which makes the main-window
  :class:`~mtkgui.main_window.DialogCenterer` center the dialog but
  NEVER inflate it again (the centerer used to grow dialogs to 92 %
  of the screen height, which hid the button row).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QFrame, QScrollArea,
                               QVBoxLayout, QWidget)

#: spare screen height (px) left below the dialog for the taskbar and
#: window edges - the button row must sit above it.
_BOTTOM_MARGIN = 80
#: smallest sensible dialog height when the screen is very small.
_MIN_DIALOG_H = 300


def fit_dialog(dlg: QWidget, width: int, height: int,
               bottom_margin: int = _BOTTOM_MARGIN) -> QWidget:
    """Resize a config dialog with sane, screen-bounded geometry.

    Keeps the given ``width``; clamps ``height`` to the primary /
    owning screen's available height minus ``bottom_margin`` so the
    bottom button row never falls behind the taskbar.  Enables
    minimize / maximize / free resize and marks the dialog
    ``_dlg_enlarged`` (the DialogCenterer only centers it afterwards).
    """
    dlg.setProperty("_dlg_enlarged", True)
    enable_dialog_controls(dlg)
    screen = dlg.screen() if dlg.screen() is not None \
        else QApplication.primaryScreen()
    target_w = int(width)
    target_h = int(height)
    if screen is not None:
        avail = screen.availableGeometry()
        # M124: a 1180 px dialog on a 1366 px laptop left no room for the
        # desktop and pushed content off the edge - keep it inside the
        # screen and let the operator maximize when more space is needed.
        # leave the window frame reachable on both sides; 92% is the
        # same ceiling the app-wide DialogCenterer uses
        max_w = max(420, min(int(avail.width() * 0.92),
                             avail.width() - 70))
        target_w = min(target_w, max_w)
        max_h = max(_MIN_DIALOG_H, int(avail.height()) - bottom_margin)
        target_h = min(target_h, max_h)
    dlg.resize(target_w, target_h)
    cap_form_inputs(dlg)
    return dlg


#:: form input classes that share the full row width (stretch = 1).
_FORM_INPUT_TYPES = (
    "QLineEdit", "QComboBox", "QSpinBox", "QDoubleSpinBox",
    "QPlainTextEdit", "QTextEdit",
)


def cap_form_inputs(root: QWidget) -> int:
    """Apply the shared form layout policy to ``root``.

    User direction 2026-12-23: editable inputs take the remaining row
    width (horizontal stretch = 1, Expanding) while push buttons keep
    their natural width (Fixed).  A field with a deliberately bounded
    maximum width (a 120 px port spin, a 280 px channel combo) is left
    untouched.  Stretchable card buttons (``moduleTile`` / buttons
    already set to Expanding by their owner) stay flexible.
    Returns the number of widgets whose policy was adjusted.
    """
    from PySide6.QtWidgets import (
        QAbstractItemView, QBoxLayout, QFormLayout, QPushButton,
        QSizePolicy,
    )
    adjusted = 0
    inputs = set()
    for widget in root.findChildren(QWidget):
        if type(widget).__name__ not in _FORM_INPUT_TYPES:
            continue
        if widget.maximumWidth() != 16777215:   # QWIDGETSIZE_MAX
            continue                            # owner fixed this width
        ancestor = widget.parentWidget()
        inside_item_view = False
        while ancestor is not None:
            if isinstance(ancestor, QAbstractItemView):
                inside_item_view = True
                break
            ancestor = ancestor.parentWidget()
        if inside_item_view:
            continue
        sp = widget.sizePolicy()
        widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, sp.verticalPolicy())
        widget.setMinimumWidth(0)
        inputs.add(widget)
        adjusted += 1
    for button in root.findChildren(QPushButton):
        if button.objectName() == "moduleTile":
            continue
        sp = button.sizePolicy()
        if sp.horizontalPolicy() in (QSizePolicy.Policy.Fixed,
                                     QSizePolicy.Policy.Expanding):
            continue
        button.setSizePolicy(
            QSizePolicy.Policy.Fixed, sp.verticalPolicy())
        adjusted += 1
    for layout in root.findChildren(QFormLayout):
        layout.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    widgets = root.findChildren(QWidget)
    for layout in root.findChildren(QBoxLayout):
        # Use indexOf() instead of itemAt(): itemAt() wraps trailing
        # QSpacerItems too, and PySide6 can keep that temporary wrapper
        # alive after its C++ address is freed and reused by a widget.
        for widget in widgets:
            index = layout.indexOf(widget)
            if index < 0:
                continue
            if widget in inputs:
                layout.setStretch(index, 1)
            elif isinstance(widget, QPushButton) and \
                    widget.objectName() != "moduleTile":
                layout.setStretch(index, 0)
    return adjusted


# --------------------------------------------------------------- M34 scroll
#: dynamic property set on the CONTENT widget of every scroll guard - tests
#: and callers use it to prove the content really sits inside a QScrollArea.
_SCROLLED_PROP = "_m34_scrolled"


def _is_scrolled(widget: QWidget | None) -> bool:
    """True when ``widget`` is already protected by a scroll area.

    Either the ``_m34_scrolled`` marker is set on the widget itself (it is
    the CONTENT of a :func:`wrap_scrollable` wrapper), or one of its
    ancestors is a :class:`QScrollArea` (e.g. the Wi-Fi / BT tab bodies
    wrapped by M31 / M32).
    """
    if widget is None:
        return False
    if bool(widget.property(_SCROLLED_PROP)):
        return True
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            return True
        parent = parent.parentWidget()
    return False


def _mark_scrolled(content: QWidget) -> None:
    content.setProperty(_SCROLLED_PROP, True)


def wrap_scrollable(content: QWidget, min_w: int = 0,
                    min_h: int = 0) -> QWidget:
    """Put ``content`` into a scroll area and return the wrapper.

    ``widgetResizable=True`` + ``NoFrame`` - the M31 / M32 template.  Idempotent
    via the ``_m34_scrolled`` marker: a repeated call returns the existing
    wrapper (never a second QScrollArea).  When the content is already the
    widget of a QScrollArea the existing scroll area is returned and merely
    marked.
    """
    if content is None:
        return content
    existing = getattr(content, "_m34_scroll_wrapper", None)
    if existing is not None:
        return existing
    # QScrollArea.setWidget() reparents the content to the scroll area's
    # VIEWPORT, not to the scroll area itself - resolve both layouts so
    # an already-scrolled body is never wrapped a second time (a stray
    # second QScrollArea re-parents the body and its tables, and once
    # the orphan wrapper is collected Qt deletes the whole content).
    parent = content.parentWidget()
    candidate = parent
    if parent is not None and not isinstance(parent, QScrollArea):
        candidate = parent.parentWidget()
    if isinstance(candidate, QScrollArea) and candidate.widget() is content:
        _mark_scrolled(content)
        content._m34_scroll_wrapper = candidate
        return candidate
    cap_form_inputs(content)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    # M124: a long path / wide table must stay reachable - the bar shows
    # up only when the content really is wider than the viewport.
    scroll.setHorizontalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setWidget(content)
    if min_w > 0 or min_h > 0:
        scroll.setMinimumSize(max(0, int(min_w)), max(0, int(min_h)))
    _mark_scrolled(content)
    content._m34_scroll_wrapper = scroll
    return scroll


def apply_scroll_to_dialog(dlg: QWidget, content: QWidget,
                           min_w: int = 0, min_h: int = 0) -> QWidget:
    """Scroll-protect ``dlg``'s body ``content`` while keeping its button
    row OUTSIDE the scroll area (always visible at the bottom).

    ``content`` must be the widget that holds every input field / table of
    the dialog; the caller keeps the OK / Cancel (or Close) button row in
    the dialog's own layout.  Idempotent via :func:`wrap_scrollable`.
    """
    if dlg is None or content is None:
        return dlg
    if _is_scrolled(content):
        return dlg
    lay = dlg.layout()
    index = -1
    if lay is not None:
        index = lay.indexOf(content)
        if index >= 0:
            lay.takeAt(index)
    scroll = wrap_scrollable(content, min_w, min_h)
    if lay is None:
        lay = QVBoxLayout(dlg)
    if index >= 0:
        lay.insertWidget(index, scroll, 1)
    else:
        lay.addWidget(scroll, 1)
    return dlg


def wrap_page(page: QWidget, min_w: int = 0, min_h: int = 0) -> QWidget:
    """Scroll-protect a standalone QWidget page (not a dialog).

    Moves the page's existing top-level layout items into one content
    widget inside a QScrollArea and installs that scroll area as the page
    layout - the page then scrolls instead of squeezing / clipping its
    children on a small window.  Idempotent via ``_m34_page_scrolled``.
    """
    if page is None or bool(page.property("_m34_page_scrolled")):
        return page
    old = page.layout()
    if old is None:
        return page
    margins = old.contentsMargins()
    spacing = old.spacing()
    body = QWidget()
    body_lay = QVBoxLayout(body)
    body_lay.setContentsMargins(margins)
    if spacing >= 0:
        body_lay.setSpacing(spacing)
    while old.count():
        item = old.takeAt(0)
        if item is None:
            continue
        if item.widget() is not None:
            body_lay.addWidget(item.widget())
        elif item.layout() is not None:
            body_lay.addLayout(item.layout())
        else:
            body_lay.addItem(item)
    # detach the (now empty) old layout so the page can take a new one
    QWidget().setLayout(old)
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    outer.addWidget(wrap_scrollable(body, min_w, min_h))
    page.setProperty("_m34_page_scrolled", True)
    return page


def enable_dialog_controls(dlg: QWidget,
                           min_height: int = _MIN_DIALOG_H) -> QWidget:
    """Give a dialog minimize / maximize / free-resize support WITHOUT
    touching its default size.

    Used by the dialogs that let the layout / sizeHint decide their
    size (they are still grown by the main-window DialogCenterer,
    capped at 85 % of the screen height - see main_window.py).  Marks
    nothing, so those dialogs keep their centerer-driven sizing.
    """
    dlg.setWindowFlags(
        dlg.windowFlags()
        | Qt.WindowType.WindowMinimizeButtonHint
        | Qt.WindowType.WindowMaximizeButtonHint)
    dlg.setMinimumHeight(max(dlg.minimumHeight(), min_height))
    dlg.setSizeGripEnabled(True)
    return dlg
