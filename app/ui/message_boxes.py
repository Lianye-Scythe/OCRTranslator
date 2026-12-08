from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QVBoxLayout,
)

from .style_utils import load_style_sheet
from .theme_tokens import current_theme_name


@dataclass(frozen=True)
class MessageBoxAction:
    text: str | QMessageBox.StandardButton
    role: QMessageBox.ButtonRole
    result: Any
    variant: str = "neutral"
    is_default: bool = False
    is_escape: bool = False


_MESSAGE_ICONS = {
    QMessageBox.Information: QStyle.StandardPixmap.SP_MessageBoxInformation,
    QMessageBox.Warning: QStyle.StandardPixmap.SP_MessageBoxWarning,
    QMessageBox.Critical: QStyle.StandardPixmap.SP_MessageBoxCritical,
    QMessageBox.Question: QStyle.StandardPixmap.SP_MessageBoxQuestion,
}


class _MessageDialog(QDialog):
    def __init__(
        self, parent, title: str, text: str, *, icon: QMessageBox.Icon,
        tone: str, informative_text: str = "", detailed_text: str = "",
        theme_name: str | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("MessageDialog")
        self.setProperty("messageBoxTone", tone)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.clicked_button = None
        self._initial_button = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(16)
        content = QHBoxLayout()
        content.setSpacing(14)
        if icon in _MESSAGE_ICONS:
            content.addWidget(self._create_icon_badge(icon), alignment=Qt.AlignTop)
        labels = QVBoxLayout()
        labels.setSpacing(6)
        self.body = self._message_label("MessageBody", text)
        self.body.setMinimumWidth(220)
        labels.addWidget(self.body)
        if informative_text:
            labels.addWidget(self._message_label("MessageInfo", informative_text))
        content.addLayout(labels, 1)
        layout.addLayout(content)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        if detailed_text:
            details = QPlainTextEdit(detailed_text)
            details.setReadOnly(True)
            details.setMaximumHeight(180)
            details.hide()
            layout.addWidget(details)
            toggle = QPushButton(self.tr("Show Details"))
            toggle.setProperty("variant", "neutral")
            toggle.setProperty("compact", True)
            toggle.setCheckable(True)
            toggle.setAutoDefault(False)
            toggle.toggled.connect(details.setVisible)
            toggle.toggled.connect(lambda visible: toggle.setText(self.tr("Hide Details") if visible else self.tr("Show Details")))
            toggle.toggled.connect(lambda _visible: self.adjustSize())
            footer.addWidget(toggle)
        footer.addStretch(1)
        self.buttons = QDialogButtonBox()
        self.buttons.clicked.connect(self._finish)
        footer.addWidget(self.buttons)
        layout.addLayout(footer)

        if theme_name is None and parent is not None:
            effective_theme = getattr(parent, "effective_theme_name", None)
            if callable(effective_theme):
                theme_name = effective_theme()
        try:
            self.setStyleSheet(load_style_sheet("main_window.qss", theme_name=theme_name or current_theme_name()))
        except FileNotFoundError:
            # An error dialog must still open if the packaged style files go missing.
            pass

    def _create_icon_badge(self, icon: QMessageBox.Icon) -> QFrame:
        badge = QFrame()
        badge.setObjectName("MessageIconBadge")
        badge.setFixedSize(48, 48)
        layout = QVBoxLayout(badge)
        layout.setContentsMargins(0, 0, 0, 0)
        image = QLabel()
        image.setAlignment(Qt.AlignCenter)
        image.setPixmap(self.style().standardIcon(_MESSAGE_ICONS[icon]).pixmap(QSize(24, 24), self.devicePixelRatioF()))
        layout.addWidget(image)
        return badge

    @staticmethod
    def _message_label(name: str, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setMaximumWidth(480)
        label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    def add_action(self, action: MessageBoxAction) -> QPushButton:
        if isinstance(action.text, str):
            button = self.buttons.addButton(action.text, QDialogButtonBox.ButtonRole[action.role.name])
        else:
            button = self.buttons.addButton(QDialogButtonBox.StandardButton[action.text.name])
        button.setProperty("variant", action.variant)
        button.setProperty("compact", True)
        button.ensurePolished()
        button.setMinimumWidth(button.sizeHint().width())
        return button

    def set_initial_button(self, button: QPushButton):
        self._initial_button = button
        button.setDefault(True)

    def showEvent(self, event):
        super().showEvent(event)
        if self._initial_button is not None:
            self._initial_button.setFocus(Qt.OtherFocusReason)

    def _finish(self, button):
        self.clicked_button = button
        self.done(QDialog.Rejected if self.buttons.buttonRole(button) == QDialogButtonBox.RejectRole else QDialog.Accepted)


def _show_message_box(
    parent, title: str, text: str, *,
    icon: QMessageBox.Icon, actions: Iterable[MessageBoxAction],
    informative_text: str = "", detailed_text: str = "",
    theme_name: str | None = None, prefer_native: bool = False,
    tone: str = "neutral", escape_result: Any = None,
):
    if prefer_native:
        dialog = QMessageBox(parent)
        dialog.setWindowTitle(title)
        dialog.setIcon(icon)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(text)
        dialog.setInformativeText(informative_text)
        dialog.setDetailedText(detailed_text)
    else:
        dialog = _MessageDialog(
            parent, title, text, icon=icon, tone=tone,
            informative_text=informative_text, detailed_text=detailed_text, theme_name=theme_name,
        )

    results = {}
    default = None
    for action in actions:
        if prefer_native:
            button = dialog.addButton(action.text, action.role) if isinstance(action.text, str) else dialog.addButton(action.text)
        else:
            button = dialog.add_action(action)
        results[button] = action.result
        if action.is_default:
            default = button
        if action.is_escape:
            escape_result = action.result
            if prefer_native:
                dialog.setEscapeButton(button)
    if default is not None:
        if prefer_native:
            dialog.setDefaultButton(default)
        else:
            dialog.set_initial_button(default)

    dialog.exec()
    clicked = dialog.clickedButton() if prefer_native else dialog.clicked_button
    return results.get(clicked, escape_result)


def show_standard_message_box(
    parent, title: str, text: str, *,
    icon: QMessageBox.Icon, buttons: Iterable[QMessageBox.StandardButton],
    default_button: QMessageBox.StandardButton | None = None,
    escape_button: QMessageBox.StandardButton | None = None,
    button_variants: dict[QMessageBox.StandardButton, str] | None = None,
    informative_text: str = "", detailed_text: str = "",
    theme_name: str | None = None, prefer_native: bool = False,
    tone: str = "neutral",
) -> QMessageBox.StandardButton:
    variants = button_variants or {}
    actions = [
        MessageBoxAction(
            button, QMessageBox.InvalidRole, button, variants.get(button, "neutral"),
            is_default=button == default_button, is_escape=button == escape_button,
        )
        for button in buttons
    ]
    return _show_message_box(
        parent, title, text, icon=icon, actions=actions, informative_text=informative_text,
        detailed_text=detailed_text, theme_name=theme_name, prefer_native=prefer_native,
        tone=tone, escape_result=escape_button or QMessageBox.NoButton,
    )


def show_custom_message_box(
    parent, title: str, text: str, *,
    icon: QMessageBox.Icon, actions: list[MessageBoxAction],
    informative_text: str = "", detailed_text: str = "",
    theme_name: str | None = None, prefer_native: bool = False,
    tone: str = "neutral", escape_result: Any = None,
):
    return _show_message_box(
        parent, title, text, icon=icon, actions=actions, informative_text=informative_text,
        detailed_text=detailed_text, theme_name=theme_name, prefer_native=prefer_native,
        tone=tone, escape_result=escape_result,
    )


def _show_acknowledgment(parent, title: str, text: str, *, icon, tone, theme_name, prefer_native):
    return show_standard_message_box(
        parent, title, text, icon=icon, buttons=[QMessageBox.Ok], default_button=QMessageBox.Ok,
        escape_button=QMessageBox.Ok, button_variants={QMessageBox.Ok: "primary"},
        theme_name=theme_name, prefer_native=prefer_native, tone=tone,
    )


def show_information_message(parent, title: str, text: str, *, theme_name: str | None = None, prefer_native: bool = False) -> QMessageBox.StandardButton:
    return _show_acknowledgment(
        parent, title, text, icon=QMessageBox.Information, tone="information",
        theme_name=theme_name, prefer_native=prefer_native,
    )


def show_warning_message(parent, title: str, text: str, *, theme_name: str | None = None, prefer_native: bool = False) -> QMessageBox.StandardButton:
    return _show_acknowledgment(
        parent, title, text, icon=QMessageBox.Warning, tone="warning",
        theme_name=theme_name, prefer_native=prefer_native,
    )


def show_critical_message(parent, title: str, text: str, *, theme_name: str | None = None, prefer_native: bool = False) -> QMessageBox.StandardButton:
    return _show_acknowledgment(
        parent, title, text, icon=QMessageBox.Critical, tone="critical",
        theme_name=theme_name, prefer_native=prefer_native,
    )


def show_question_message(
    parent, title: str, text: str, *,
    yes_variant: str = "primary", no_variant: str = "neutral",
    theme_name: str | None = None, prefer_native: bool = False,
) -> QMessageBox.StandardButton:
    return show_standard_message_box(
        parent, title, text, icon=QMessageBox.Question, buttons=[QMessageBox.Yes, QMessageBox.No],
        default_button=QMessageBox.No, escape_button=QMessageBox.No,
        button_variants={QMessageBox.Yes: yes_variant, QMessageBox.No: no_variant},
        theme_name=theme_name, prefer_native=prefer_native, tone="question",
    )


def show_destructive_confirmation(
    parent, title: str, text: str, *,
    confirm_text: str, cancel_text: str, theme_name: str | None = None, prefer_native: bool = False,
) -> bool:
    return show_custom_message_box(
        parent, title, text, icon=QMessageBox.Warning,
        actions=[
            MessageBoxAction(cancel_text, QMessageBox.RejectRole, False, is_default=True, is_escape=True),
            MessageBoxAction(confirm_text, QMessageBox.DestructiveRole, True, variant="danger"),
        ],
        theme_name=theme_name, prefer_native=prefer_native, tone="destructive", escape_result=False,
    )


def show_non_blocking_critical_message(parent, title: str, text: str, *, theme_name: str | None = None):
    dialog = _MessageDialog(parent, title, text, icon=QMessageBox.Critical, tone="critical", theme_name=theme_name)
    button = dialog.add_action(MessageBoxAction(QMessageBox.Ok, QMessageBox.InvalidRole, QMessageBox.Ok, variant="primary"))
    dialog.set_initial_button(button)
    dialog.setAttribute(Qt.WA_DeleteOnClose, True)
    dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
