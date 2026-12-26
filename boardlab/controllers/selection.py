"""Selection policy independent of widgets and screen coordinates."""

from boardlab.controllers.events import Change, Changes
from boardlab.model.entities import SECTION
from boardlab.state.document import Document
from boardlab.state.workspace import Key, Workspace


class SelectionController:
    def __init__(self, document: Document, workspace: Workspace, changes: Changes):
        self.document, self.workspace, self.changes = document, workspace, changes
        self.state = workspace.selection

    def select(self, key: Key, part: str | None = "anchor") -> None:
        w = self.workspace
        if w.before is not None and w.before_view != key[0]:
            w.clear_before()
        self.state.key, self.state.part = key, part
        self.changes.emit(Change.SELECTION)

    def deselect(self) -> None:
        self.state.part = None
        self.changes.emit(Change.SELECTION)

    def station(self, index: int) -> None:
        s = self.state
        if index != s.station:
            self.workspace.clear_before()
        s.station = index
        s.key, s.part = (SECTION, s.key[1], index), "anchor"
        self.changes.emit(Change.STRUCTURE)

    def inactive(self) -> bool:
        view, name, _ = self.state.key
        return (
            self.state.part is not None
            and view != SECTION
            and view not in self.document.board.longitudinal[name].editable
        )

    def visibility(self, name: str, view: str, on: bool) -> None:
        hidden = self.workspace.hidden
        (hidden.discard if on else hidden.add)((view, name))
        self.changes.emit(Change.SELECTION)

    def scan(self, x: float) -> None:
        """Sample a detachable preview without changing the current station."""
        self.workspace.preview = self.document.board.section_at(x)

    def stop_scan(self) -> None:
        self.workspace.preview = None

    def reconcile(self) -> None:
        """An edit can remove the handle that was previously selected."""
        s = self.state
        if s.part is not None and not self.inactive():
            points, index = self.document.board.chain(*s.key)
            if points[index].at(s.part) is None:
                s.part = "anchor"
