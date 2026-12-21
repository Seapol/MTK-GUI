# -*- coding: utf-8 -*-
"""M272: the Yaml Build page's Handle Draft menu button.

The old 66 px resume banner is gone.  A single fixed-width ``Handle Draft``
button sits immediately to the right of the page Help button and owns all
draft actions in one drop-down menu:

* disabled when no project YAML is loaded, or when a Release YAML is loaded
  (a Release is not a draft);
* highlighted when a half-finished Draft YAML is loaded, prompting the
  operator to continue or discard it;
* the four menu entries are Continue Draft, Discard Draft, Open Folder and
  Dismiss (dismiss only removes the highlight - the draft stays loaded).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QPushButton

#: fixed width so the control is visibly wide regardless of the label glyphs
HANDLE_DRAFT_WIDTH = 168
BUTTON_NAME = "HandleDraftButton"
MENU_NAME = "HandleDraftMenu"

STATE_NONE = "none"
STATE_RELEASE = "release"
STATE_DRAFT = "draft"


def is_draft_filename(path: str | Path) -> bool:
    """True for the file names the Yaml Build page writes for drafts."""
    name = Path(str(path or "")).name.lower()
    return (name.endswith("_draft.yaml") or name.endswith("_draft.yml")
            or name.startswith("draft_"))


def draft_state_for(model, path: str | Path | None) -> str:
    """Classify the loaded project for the Handle Draft button.

    Returns ``"none"`` (nothing loaded / a legacy non-release file),
    ``"release"`` (Release YAML loaded) or ``"draft"`` (Draft YAML loaded).
    The model's ``plan_kind`` is authoritative for newly written files;
    legacy drafts without a ``plan`` header are recognised by their
    ``_Draft.yaml`` file name.
    """
    text = str(path or "").strip()
    if not text:
        return STATE_NONE
    kind = str(getattr(model, "plan_kind", "") or "").strip().lower()
    if kind == "release":
        return STATE_RELEASE
    if kind == "draft" or is_draft_filename(text):
        return STATE_DRAFT
    return STATE_NONE


def delete_draft_file(path: str | Path,
                      model_kind: str = "") -> tuple[bool, str]:
    """Delete one Draft YAML.  Never touches a Release file.

    Returns ``(ok, message)``.  A missing file counts as success because
    the goal - the draft file is gone - already holds.
    """
    text = str(path or "").strip()
    if not text:
        return False, "no draft file path"
    kind = str(model_kind or "").strip().lower()
    if kind == "release":
        return False, "refusing to delete a Release YAML"
    if not is_draft_filename(text) and kind != "draft":
        return False, "refusing to delete a file that is not a Draft YAML"
    try:
        Path(text).unlink(missing_ok=True)
    except OSError as exc:
        return False, str(exc)
    return True, ""


class DraftActionsButton(QPushButton):
    """Fixed-width ``Handle Draft`` drop-down button for Yaml Build."""

    continue_requested = Signal()
    discard_requested = Signal()
    open_folder_requested = Signal(str)
    dismiss_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__("Handle Draft", parent)
        self.setObjectName(BUTTON_NAME)
        self.setFixedWidth(HANDLE_DRAFT_WIDTH)
        self._state: str = STATE_NONE
        self._path: str = ""
        self._dismissed: bool = False
        self._locked: bool = False

        self.menu = QMenu(self)
        self.menu.setObjectName(MENU_NAME)
        self.act_continue = self.menu.addAction("Continue Draft")
        self.act_continue.setObjectName("DraftContinueAction")
        self.act_discard = self.menu.addAction("Discard Draft")
        self.act_discard.setObjectName("DraftDiscardAction")
        self.act_open = self.menu.addAction("Open Folder")
        self.act_open.setObjectName("DraftOpenFolderAction")
        self.act_dismiss = self.menu.addAction("Dismiss")
        self.act_dismiss.setObjectName("DraftDismissAction")
        self.setMenu(self.menu)

        self.act_continue.triggered.connect(
            lambda _checked=False: self.continue_requested.emit())
        self.act_discard.triggered.connect(
            lambda _checked=False: self.discard_requested.emit())
        self.act_open.triggered.connect(
            lambda _checked=False: self._open_folder())
        self.act_dismiss.triggered.connect(
            lambda _checked=False: self.dismiss_requested.emit())
        self.set_state(STATE_NONE)

    # ------------------------------------------------------------ state
    def state(self) -> str:
        return self._state

    def path(self) -> str:
        return self._path

    def highlighted(self) -> bool:
        """True when the draft alert is active (not dismissed)."""
        return bool(self.property("draftAttention"))

    def set_state(self, state: str, path: str = "",
                  dismissed: bool = False, locked: bool = False) -> None:
        """Apply the loaded-document state to the button and its menu.

        ``locked`` (an active test run) disables the whole control without
        losing the loaded-document state.
        """
        self._state = (state if state in (STATE_NONE, STATE_RELEASE,
                                          STATE_DRAFT) else STATE_NONE)
        self._path = str(path or "")
        self._dismissed = bool(dismissed)
        self._locked = bool(locked)
        active = self._state == STATE_DRAFT and not self._locked
        attention = active and not self._dismissed

        self.setEnabled(active)
        self.setProperty("draftAttention", attention)
        self.act_continue.setEnabled(active)
        self.act_discard.setEnabled(active)
        self.act_open.setEnabled(active and bool(self._path))
        self.act_dismiss.setEnabled(attention)

        if self._locked and self._state == STATE_DRAFT:
            tip = ("A test run is active - stop it before continuing, "
                   "discarding or opening the draft.")
        elif self._state == STATE_DRAFT:
            if attention:
                tip = ("Draft loaded - choose Continue Draft or Discard Draft "
                       "from the menu. Dismiss hides this alert.")
            else:
                tip = "Draft loaded - open the menu for draft actions."
        elif self._state == STATE_RELEASE:
            tip = "This is a Release YAML - there is no draft to handle."
        else:
            tip = "No Draft YAML loaded - draft actions are unavailable."
        self.setToolTip(tip)
        self.setAccessibleName("Handle Draft")
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()

    # ----------------------------------------------------------- actions
    def _open_folder(self) -> None:
        if self._state != STATE_DRAFT or self._locked or not self._path:
            return
        parent = Path(self._path).parent
        if parent.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(parent)))
        self.open_folder_requested.emit(str(parent))