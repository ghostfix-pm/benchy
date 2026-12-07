"""Tree of instruments and their monitors."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeWidget, QTreeWidgetItem

from scpistudio.core.units import format_eng

from . import theme

ROLE_KIND = Qt.UserRole
ROLE_ID = Qt.UserRole + 1


class Explorer(QTreeWidget):
    activated_item = Signal(str, str)  # kind ("instrument"|"monitor"), id
    context_menu = Signal(str, str, QPoint)  # kind ("" for background), id, global pos
    selection_changed_item = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setHeaderLabels(["Name", "Status"])
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.header().setStretchLastSection(False)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self._items: dict[str, QTreeWidgetItem] = {}
        self.customContextMenuRequested.connect(self._on_context)
        self.itemDoubleClicked.connect(self._on_double)
        self.itemSelectionChanged.connect(self.selection_changed_item.emit)

    def set_structure(self, instruments: list[dict], monitors: list[dict]) -> None:
        selected = self.selected()
        collapsed = {iid for iid, item in self._items.items() if item.childCount() and not item.isExpanded()}
        self.clear()
        self._items.clear()
        for inst in instruments:
            item = QTreeWidgetItem([inst["name"], ""])
            item.setData(0, ROLE_KIND, "instrument")
            item.setData(0, ROLE_ID, inst["id"])
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            self.addTopLevelItem(item)
            self._items[inst["id"]] = item
            self.update_instrument(inst["id"], inst)
        for mon in monitors:
            parent = self._items.get(mon["instrument_id"])
            if parent is None:
                continue
            item = QTreeWidgetItem([mon.get("name") or mon["query"], ""])
            item.setData(0, ROLE_KIND, "monitor")
            item.setData(0, ROLE_ID, mon["id"])
            item.setToolTip(0, f"{mon['query']} @ {mon['rate_hz']:g} Hz")
            item.setIcon(0, theme.dot_icon(theme.MUTED))
            parent.addChild(item)
            self._items[mon["id"]] = item
        for iid, item in self._items.items():
            if item.data(0, ROLE_KIND) == "instrument":
                item.setExpanded(iid not in collapsed)
        if selected and selected[1] in self._items:
            self._items[selected[1]].setSelected(True)

    def update_instrument(self, instrument_id: str, status: dict) -> None:
        item = self._items.get(instrument_id)
        if item is None:
            return
        state = status.get("state", "disconnected")
        item.setIcon(0, theme.dot_icon(theme.STATE_COLORS.get(state, theme.MUTED)))
        item.setText(1, theme.STATE_TEXT.get(state, state))
        item.setForeground(1, QBrush(QColor(theme.STATE_COLORS.get(state, theme.MUTED))))
        tip = [status.get("idn") or "", status.get("summary") or "", status.get("error") or ""]
        item.setToolTip(0, "\n".join(t for t in tip if t))
        item.setToolTip(1, status.get("error") or "")

    def update_monitor(self, monitor_id: str, status: dict, value: float | None, cfg: dict) -> None:
        item = self._items.get(monitor_id)
        if item is None:
            return
        running = status.get("running")
        color = theme.GOOD if running else (theme.BAD if status.get("last_error") else theme.MUTED)
        item.setIcon(0, theme.dot_icon(color))
        item.setText(1, format_eng(value, cfg.get("unit", ""), int(cfg.get("digits", 5))) if value is not None else "")

    def selected(self) -> tuple[str, str] | None:
        items = self.selectedItems()
        if not items:
            return None
        return items[0].data(0, ROLE_KIND), items[0].data(0, ROLE_ID)

    def select(self, item_id: str) -> None:
        item = self._items.get(item_id)
        if item is not None:
            self.setCurrentItem(item)

    def _on_context(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        if item is not None:
            self.setCurrentItem(item)
            self.context_menu.emit(item.data(0, ROLE_KIND), item.data(0, ROLE_ID), self.viewport().mapToGlobal(pos))
        else:
            self.context_menu.emit("", "", self.viewport().mapToGlobal(pos))

    def _on_double(self, item: QTreeWidgetItem, _column: int) -> None:
        self.activated_item.emit(item.data(0, ROLE_KIND), item.data(0, ROLE_ID))

