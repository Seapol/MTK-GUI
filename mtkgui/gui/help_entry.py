# -*- coding: utf-8 -*-
"""One page-level Help entry, shared by every top-level module page.

The node windows already carry a ``?`` button (see ``wizard_shell.
help_icon``) and the Console/Equipment pages carry their own header Help.
This module gives the remaining module pages the same entry in one place:
a ``Help`` button, the inline render progress bar and the non-blocking
launcher, wired to one User Guide chapter.

M251: the button object name is ``pageHelpButton`` so a layout audit or a
test can find it without knowing the page class.
"""
from __future__ import annotations

from PySide6.QtWidgets import QProgressBar, QPushButton, QWidget

from .help_launcher import HelpLauncher

#: object name of every page-level Help button
HELP_BUTTON_NAME = "pageHelpButton"
PROGRESS_NAME = "helpProgress"


def chapter_title(topic: str) -> str:
    """The User Guide chapter title for a topic key (never empty)."""
    from . import help_content as hc
    for key, label, _file in hc.CHAPTERS:
        if key == topic:
            return label
    return topic


def help_entry(owner: QWidget, topic: str,
               label: str = "Help") -> tuple[QPushButton, QProgressBar,
                                             HelpLauncher]:
    """Build ``(button, progress, launcher)`` for one chapter.

    The caller adds the button and the progress bar to its own header
    layout; the launcher is kept alive by the page (it is parented to
    ``owner``), so a page that renders Help twice cannot start two
    renders.
    """
    title = chapter_title(topic)
    button = QPushButton(label, owner)
    button.setObjectName(HELP_BUTTON_NAME)
    button.setToolTip(f"Open chapter {title} of the User Guide")
    button.setAccessibleName(f"Open chapter {title} of the User Guide")

    progress = QProgressBar(owner)
    progress.setObjectName(PROGRESS_NAME)
    progress.setVisible(False)

    launcher = HelpLauncher(button, progress, owner)

    def _open() -> None:
        from . import help_content as hc
        launcher.open(lambda: hc.render_topic(topic))

    button.clicked.connect(_open)
    return button, progress, launcher
