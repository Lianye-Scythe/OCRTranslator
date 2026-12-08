import unittest
from unittest.mock import patch

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFrame, QLabel, QMessageBox

from app.ui.message_boxes import (
    MessageBoxAction,
    show_custom_message_box,
    show_destructive_confirmation,
    show_information_message,
    show_standard_message_box,
)


class MessageBoxHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_and_respond(self, open_dialog, respond):
        errors = []

        def respond_when_visible():
            dialog = self.app.activeModalWidget()
            try:
                self.assertIsNotNone(dialog)
                respond(dialog)
                self.assertFalse(dialog.isVisible())
            except Exception as error:
                errors.append(error)
            finally:
                if dialog is not None and dialog.isVisible():
                    dialog.close()

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(respond_when_visible)
        timer.start(10)
        result = open_dialog()
        timer.stop()
        if errors:
            raise errors[0]
        return result

    def test_native_escape_hatch_uses_qmessagebox(self):
        with patch("app.ui.message_boxes._MessageDialog") as styled_dialog, patch.object(
            QMessageBox, "exec", return_value=0
        ), patch.object(QMessageBox, "clickedButton", return_value=None):
            result = show_standard_message_box(
                None, "Title", "Body", icon=QMessageBox.Warning, buttons=[QMessageBox.Yes, QMessageBox.No],
                default_button=QMessageBox.No, escape_button=QMessageBox.No, prefer_native=True,
            )
        self.assertEqual(result, QMessageBox.No)
        styled_dialog.assert_not_called()

    def test_custom_message_box_maps_clicked_and_escape_buttons_to_results(self):
        actions = [
            MessageBoxAction("Keep", QMessageBox.AcceptRole, "keep", variant="primary", is_default=True),
            MessageBoxAction("Discard", QMessageBox.DestructiveRole, "discard", variant="danger"),
            MessageBoxAction("Cancel", QMessageBox.RejectRole, "cancel", is_escape=True),
        ]

        def open_dialog():
            return show_custom_message_box(None, "Title", "Body", icon=QMessageBox.Warning, actions=actions)

        def choose_discard(dialog):
            buttons = dialog.findChild(QDialogButtonBox).buttons()
            next(button for button in buttons if button.text() == "Discard").click()

        self.assertEqual(self.run_and_respond(open_dialog, choose_discard), "discard")
        self.assertEqual(self.run_and_respond(open_dialog, lambda dialog: QTest.keyClick(dialog, Qt.Key_Escape)), "cancel")
        self.assertEqual(self.run_and_respond(open_dialog, lambda dialog: dialog.close()), "cancel")

    def test_delete_confirmation_initially_cancels_on_enter_or_escape(self):
        for style in ("Fusion", "Windows"):
            with self.subTest(style=style):
                original_style = self.app.style().objectName()
                self.app.setStyle(style)
                try:
                    for key in (Qt.Key_Return, Qt.Key_Escape):
                        def cancel(dialog):
                            focus = dialog.focusWidget()
                            self.assertIsNotNone(focus)
                            self.assertEqual(focus.text(), "Cancel")
                            QTest.keyClick(focus, key)

                        result = self.run_and_respond(
                            lambda: show_destructive_confirmation(
                                None, "Delete", "Delete profile?", confirm_text="Delete Profile", cancel_text="Cancel",
                            ),
                            cancel,
                        )
                        self.assertFalse(result)
                finally:
                    self.app.setStyle(original_style)

    def test_delete_confirmation_permits_a_deliberate_delete(self):
        def choose_delete(dialog):
            buttons = dialog.findChild(QDialogButtonBox).buttons()
            next(button for button in buttons if button.text() == "Delete Profile").click()

        self.assertTrue(self.run_and_respond(
            lambda: show_destructive_confirmation(
                None, "Delete", "Delete profile?", confirm_text="Delete Profile", cancel_text="Cancel",
            ),
            choose_delete,
        ))

    def test_warning_badge_is_centered_and_long_button_labels_fit(self):
        def inspect(dialog):
            self.assertEqual(dialog.property("messageBoxTone"), "warning")
            self.assertEqual(dialog.body.textFormat(), Qt.PlainText)
            badge = dialog.findChild(QFrame, "MessageIconBadge")
            image = badge.findChild(QLabel)
            self.assertEqual(image.alignment(), Qt.AlignCenter)
            self.assertEqual(image.geometry().center(), badge.rect().center())
            for button in dialog.findChild(QDialogButtonBox).buttons():
                self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(button.text()) + 20)
            dialog.close()

        actions = [
            MessageBoxAction("Save and Continue", QMessageBox.AcceptRole, "save", variant="primary", is_default=True),
            MessageBoxAction("Discard Changes", QMessageBox.DestructiveRole, "discard", variant="danger"),
            MessageBoxAction("Cancel", QMessageBox.RejectRole, "cancel", is_escape=True),
        ]
        self.assertEqual(self.run_and_respond(
            lambda: show_custom_message_box(
                None, "Unsaved Changes", "You have unsaved changes.\nSave them before continuing?",
                icon=QMessageBox.Warning, tone="warning", actions=actions,
            ),
            inspect,
        ), "cancel")

    def test_information_acknowledgement_still_opens_without_style_resources(self):
        with patch("app.ui.message_boxes.load_style_sheet", side_effect=FileNotFoundError):
            result = self.run_and_respond(
                lambda: show_information_message(None, "Title", "Body"),
                lambda dialog: QTest.keyClick(dialog, Qt.Key_Return),
            )
        self.assertEqual(result, QMessageBox.Ok)
