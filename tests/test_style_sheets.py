import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.ui.style_utils import _style_sheet_source, load_style_sheet, preload_style_sheets


class StyleSheetTests(unittest.TestCase):
    def test_preloaded_styles_can_switch_themes_after_source_files_disappear(self):
        self.addCleanup(_style_sheet_source.cache_clear)
        self.addCleanup(load_style_sheet.cache_clear)
        _style_sheet_source.cache_clear()
        load_style_sheet.cache_clear()
        with TemporaryDirectory() as directory, patch("app.ui.style_utils.resources.files", return_value=Path(directory)):
            filenames = ("main_window.qss", "translation_overlay.qss")
            for filename in filenames:
                (Path(directory) / filename).write_text("color:{{window_fg}}", encoding="utf-8")
            preload_style_sheets(*filenames)
            for filename in filenames:
                (Path(directory) / filename).unlink()
                self.assertNotEqual(load_style_sheet(filename, "light"), load_style_sheet(filename, "dark"))

    def test_main_window_single_line_inputs_use_distinct_dark_selection_colors(self):
        style = load_style_sheet("main_window.qss", theme_name="dark")

        self.assertIn("QLineEdit,", style)
        self.assertIn("selection-background-color:#41516A;", style)
        self.assertIn("selection-color:#F3F6FA;", style)

    def test_main_window_single_line_inputs_use_distinct_light_selection_colors(self):
        style = load_style_sheet("main_window.qss", theme_name="light")

        self.assertIn("QLineEdit,", style)
        self.assertIn("selection-background-color:#dbe7f6;", style)
        self.assertIn("selection-color:#0f172a;", style)

    def test_message_box_tone_styles_are_present(self):
        style = load_style_sheet("main_window.qss", theme_name="dark")

        self.assertIn('QMessageBox[messageBox="true"][messageBoxTone="information"] QLabel#qt_msgboxex_icon_label', style)
        self.assertIn('QMessageBox[messageBox="true"][messageBoxTone="destructive"] QLabel#qt_msgboxex_icon_label', style)

    def test_api_keys_multiline_editor_uses_single_surface_focus_treatment(self):
        style = load_style_sheet("main_window.qss", theme_name="dark")

        self.assertIn('#InlinePanel[panelRole="apiKeys"] {', style)
        self.assertIn('#MultiLineFieldSurface[focused="true"] {', style)
        self.assertIn('QPlainTextEdit#FramelessFieldEditor {', style)
        self.assertIn('QPlainTextEdit#FramelessFieldEditor:focus {', style)
        self.assertIn('border:none;', style)
        self.assertIn('selection-background-color:#41516A;', style)
        self.assertIn('selection-color:#F3F6FA;', style)

    def test_api_keys_hidden_state_exposes_concealed_surface_and_reveal_pulse_styles(self):
        style = load_style_sheet("main_window.qss", theme_name="light")

        self.assertIn('#InlinePanel[panelRole="apiKeys"][concealed="true"] {', style)
        self.assertIn('#MultiLineFieldSurface[concealed="true"] {', style)
        self.assertIn('QPlainTextEdit#FramelessFieldEditor[concealed="true"] {', style)
        self.assertIn('border:1px solid {{outline_variant}};'.replace('{{outline_variant}}', '#cbd5e1'), style)
        self.assertIn('QPushButton[apiKeysRevealState="peak"]', style)

    def test_multiline_editor_selection_colors_are_more_distinct_in_light_theme(self):
        style = load_style_sheet("main_window.qss", theme_name="light")

        self.assertIn('QPlainTextEdit#FramelessFieldEditor {', style)
        self.assertIn('selection-background-color:#dbe7f6;', style)
        self.assertIn('selection-color:#0f172a;', style)

    def test_sidebar_open_input_button_uses_distinct_tonal_surface_in_dark_theme(self):
        style = load_style_sheet("main_window.qss", theme_name="dark")

        self.assertIn('QPushButton[sidebarHeroTonal="true"] {', style)
        self.assertIn('background:#1D1F25;', style)
        self.assertIn('color:#B6BCC6;', style)
        self.assertIn('border:1px solid #363A45;', style)
        self.assertIn('QPushButton[sidebarHeroTonal="true"]:hover,', style)
        self.assertIn('background:#262931;', style)

    def test_sidebar_open_input_button_uses_distinct_tonal_surface_in_light_theme(self):
        style = load_style_sheet("main_window.qss", theme_name="light")

        self.assertIn('QPushButton[sidebarHeroTonal="true"] {', style)
        self.assertIn('background:#eef3f9;', style)
        self.assertIn('color:#334155;', style)
        self.assertIn('border:1px solid #a4b6ca;', style)
        self.assertIn('QPushButton[sidebarHeroTonal="true"]:hover,', style)
        self.assertIn('background:#e6edf6;', style)

    def test_commit_panel_actions_share_aligned_material_button_geometry(self):
        style = load_style_sheet("main_window.qss", theme_name="dark")

        self.assertIn('#ActionClusterPanel QPushButton {', style)
        self.assertIn('border-radius:10px;', style)
        self.assertIn('min-height:11px;', style)
        self.assertIn('padding:8px 13px;', style)
        self.assertIn('font-size:12px;', style)
        self.assertIn('min-width:0px;', style)
        self.assertIn('#CommitPanel QPushButton {', style)
        self.assertIn('min-width:84px;', style)
        self.assertIn('border-radius:11px;', style)
        self.assertIn('min-height:12px;', style)
        self.assertIn('padding:8px 14px;', style)
        self.assertIn('#CommitPanel QPushButton[commitSecondary="true"] {', style)
        self.assertIn('#CommitPanel QPushButton[variant="primary"] {', style)
        self.assertIn('padding-left:15px;', style)

    def test_translation_overlay_pin_toggle_matches_action_corner_radius(self):
        style = load_style_sheet("translation_overlay.qss", theme_name="light")

        self.assertIn('#overlayActionButton[pinToggle="true"] {', style)
        self.assertIn('border-radius:10px;', style)
        self.assertIn('background:#f5f5f7;', style)
