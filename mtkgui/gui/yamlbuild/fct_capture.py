# -*- coding: utf-8 -*-
"""fct_capture — M159 log-driven FCT step authoring: capture buffer.

The operator selects console text in "Annotate" mode and tags it as a
command (TX), an expected-pass keyword (green RX) or an expected-fail
keyword (red RX).  ``Generate step`` turns the annotations of ONE
console into a draft :class:`~mtkgui.gui.yamlbuild.fct_build.FctStep`
and appends it here.

The buffer is application-level (one instance owned by the main
window, shared by the Test Work Flow console and node 06) and is PURE
data: nothing here writes the project YAML.  Only node 07 "Apply and
Save" publishes the sequence that imports these steps.

No Qt, no channel I/O (same red line as :mod:`fct_build`).
"""
from __future__ import annotations

from dataclasses import dataclass

#: annotation kinds: one TX command, one positive / negative keyword,
#: or a MessageYesNoToconsole interaction point (segment boundary)
ANNOTATION_COMMAND = "command"
ANNOTATION_EXPECT_PASS = "expect_pass"
ANNOTATION_EXPECT_FAIL = "expect_fail"
ANNOTATION_INTERACTION = "interaction"
ANNOTATION_KINDS = (ANNOTATION_COMMAND, ANNOTATION_EXPECT_PASS,
                    ANNOTATION_EXPECT_FAIL, ANNOTATION_INTERACTION)


@dataclass
class CaptureAnnotation:
    """One tagged console selection (text + how it should be used)."""

    text: str
    kind: str
    channel: str = ""
    #: document position of the selection (-1 = unknown); the generator
    #: sorts by it so auto-detected interaction points stay in log order
    position: int = -1
    #: F8 provenance shown by the node 06 import preview:
    #: ``full_tx`` / ``full_rx`` / ``partial_rx`` / ``interaction``
    selection: str = "full"


@dataclass
class CaptureBatch:
    """One Generate action: a label + its steps + source annotations.

    Node 06 previews each batch separately so the operator can import
    only the batches wanted for the current sequence; unselected
    batches stay in the buffer for later.
    """

    batch_id: int
    label: str
    steps: list
    annotations: list
    project_path: str = ""


class CaptureBuffer:
    """Pending FCT steps produced from console annotations.

    The buffer is bound to the currently loaded project; switching
    projects clears it instead of leaking a previous project's captures
    into the next sequence.
    """

    def __init__(self) -> None:
        self._batches: list[CaptureBatch] = []
        self._listeners: list = []
        self._next_batch_id = 1
        self._project_path = ""

    def subscribe(self, callback) -> None:
        """Register a no-argument callback fired whenever the buffer
        changes (used by node 06 to refresh its Import button)."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _notify(self) -> None:
        # Qt widgets can be deleted while the window is reloading; a
        # stale bound method then raises RuntimeError from C++.  Drop
        # that listener instead of aborting the project load.
        for callback in list(self._listeners):
            try:
                callback()
            except RuntimeError:
                try:
                    self._listeners.remove(callback)
                except ValueError:
                    pass

    def bind_project(self, path) -> None:
        """Bind the buffer to one project file.

        A different path drops every pending batch - captures belong to
        the project they were made in - except the first save of an
        unsaved project, which adopts the path and keeps its captures.
        ``None``/"" is the unsaved project and is tracked as such.
        """
        new_path = str(path or "")
        if new_path == self._project_path:
            return
        # First save of an unsaved project: the captures were made in
        # this project all along, so adopt the path instead of dropping
        # work the operator has not imported yet.
        if not self._project_path and new_path:
            self._project_path = new_path
            for batch in self._batches:
                batch.project_path = new_path
            self._notify()
            return
        self._batches.clear()
        self._project_path = new_path
        self._notify()

    def project_path(self) -> str:
        return self._project_path

    def add_batch(self, steps, annotations_per_step=None, label="") -> int:
        """Append one Generate batch and return its id."""
        step_list = list(steps or [])
        if not step_list:
            return 0
        groups = list(annotations_per_step or [])
        groups += [[] for _ in range(len(step_list) - len(groups))]
        batch = CaptureBatch(
            batch_id=self._next_batch_id,
            label=str(label or f"Capture {self._next_batch_id}"),
            steps=step_list,
            annotations=groups[:len(step_list)],
            project_path=self._project_path,
        )
        self._next_batch_id += 1
        self._batches.append(batch)
        self._notify()
        return batch.batch_id

    def add_step(self, step, annotations=None, label="") -> int:
        """Append one draft step as its own batch (compatibility)."""
        return self.add_batch([step], [list(annotations or [])], label=label)

    def batches(self) -> list:
        """Snapshot of the pending batches, in capture order."""
        return [
            CaptureBatch(b.batch_id, b.label, list(b.steps),
                         list(b.annotations), b.project_path)
            for b in self._batches
        ]

    def steps(self) -> list:
        """The pending steps, in capture order (shallow copy)."""
        return [step for batch in self._batches for step in batch.steps]

    def annotations(self) -> list:
        """Every annotation that produced a pending step (flat copy)."""
        return [item for batch in self._batches
                for group in batch.annotations for item in group]

    def take_batches(self, batch_ids) -> list:
        """Remove the selected batches and return their steps.

        Unselected batches remain pending for a later import.
        """
        wanted = {int(i) for i in (batch_ids or [])}
        if not wanted:
            return []
        taken: list = []
        kept: list[CaptureBatch] = []
        for batch in self._batches:
            if batch.batch_id in wanted:
                taken.extend(batch.steps)
            else:
                kept.append(batch)
        if taken:
            self._batches = kept
            self._notify()
        return taken

    def clear(self, batch_ids=None) -> None:
        """Drop selected batches (or every batch when ids are omitted)."""
        if batch_ids is None:
            self._batches.clear()
        else:
            wanted = {int(i) for i in batch_ids}
            self._batches = [b for b in self._batches
                             if b.batch_id not in wanted]
        self._notify()

    def is_empty(self) -> bool:
        """True while no step has been captured."""
        return not self.steps()

    def __len__(self) -> int:
        return len(self.steps())
