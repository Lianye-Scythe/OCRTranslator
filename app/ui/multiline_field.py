from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QFrame, QVBoxLayout

from .ime_aware_text_edit import ImeAwarePlainTextEdit


class MultilineField(QFrame):
    def __init__(self, *, minimum_height: int = 0):
        super().__init__()
        self.setObjectName("MultiLineFieldSurface")
        self.setProperty("focused", False)
        self.setProperty("invalid", False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.editor = ImeAwarePlainTextEdit()
        self.editor.setObjectName("FramelessFieldEditor")
        self.editor.setFrameShape(QFrame.NoFrame)
        self.editor.setMinimumHeight(minimum_height)
        self.editor.document().setDocumentMargin(10)
        self.editor.installEventFilter(self)
        layout.addWidget(self.editor)

    def set_state(self, *, focused: bool | None = None, invalid: bool | None = None) -> None:
        changed = False
        for name, value in (("focused", focused), ("invalid", invalid)):
            if value is not None and self.property(name) != value:
                self.setProperty(name, value)
                changed = True
        if changed:
            style = self.style()
            style.unpolish(self)
            style.polish(self)
            self.update()

    def eventFilter(self, watched, event):
        if watched is self.editor:
            if event.type() == QEvent.Type.FocusIn:
                self.set_state(focused=True)
            elif event.type() == QEvent.Type.FocusOut:
                self.set_state(focused=False)
        return super().eventFilter(watched, event)
