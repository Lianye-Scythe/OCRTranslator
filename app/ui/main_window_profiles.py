import copy

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QMessageBox

from ..config_store import load_config, save_config, save_theme_mode
from ..app_defaults import DEFAULT_THEME_MODE, PROVIDER_LABELS, normalize_theme_mode
from .focus_utils import clear_focus_if_alive
from .font_utils import resolve_overlay_font_family
from ..i18n import I18N
from ..models import ApiProfile, AppConfig
from .message_boxes import (
    MessageBoxAction,
    show_critical_message,
    show_custom_message_box,
    show_destructive_confirmation,
    show_warning_message,
)
from ..profile_utils import (
    default_base_url_for_provider,
    default_model_for_provider,
    display_model_value,
    normalize_model_value,
    normalize_provider_name,
    unique_non_empty,
)
from ..settings_models import SettingsDraft, SettingsFormSnapshot
from ..settings_service import build_candidate_config, build_profile_from_snapshot, validate_profile_name as validate_profile_name_rule, validate_settings_snapshot


class MainWindowProfilesMixin:
    FIELD_WIDGET_MAP = {
        "profile_name": "profile_name_edit",
        "base_url": "base_url_edit",
        "model": "model_combo",
        "reasoning_effort": "reasoning_effort_combo",
        "api_keys": "api_keys_edit",
        "prompt_preset_name": "prompt_preset_name_edit",
        "image_prompt": "image_prompt_edit",
        "text_prompt": "text_prompt_edit",
        "target_language": "target_language_edit",
        "capture": "hotkey_edit",
        "selection": "selection_hotkey_edit",
        "input": "input_hotkey_edit",
    }

    def provider_display(self, provider: str) -> str:
        return PROVIDER_LABELS.get(provider, {}).get(self.current_ui_language(), provider)

    def is_form_tracking_suppressed(self) -> bool:
        return bool(getattr(self, "_suppress_form_tracking", False))

    def current_settings_scroll_value(self) -> int | None:
        scroll = getattr(self, "settings_scroll", None)
        if scroll is None or not hasattr(scroll, "verticalScrollBar"):
            return None
        try:
            return int(scroll.verticalScrollBar().value())
        except Exception:  # noqa: BLE001
            return None

    def restore_settings_scroll_value(self, value: int | None) -> None:
        if value is None:
            return
        scroll = getattr(self, "settings_scroll", None)
        if scroll is None or not hasattr(scroll, "verticalScrollBar"):
            return
        try:
            scroll.verticalScrollBar().setValue(int(value))
        except Exception:  # noqa: BLE001
            return

    def _restore_post_save_view_state(self, scroll_value: int | None) -> None:
        clear_focus_if_alive(getattr(self, "save_button", None))
        clear_focus_if_alive(getattr(self, "discard_changes_button", None))
        try:
            self.setFocus(Qt.OtherFocusReason)
        except Exception:  # noqa: BLE001
            pass
        self.restore_settings_scroll_value(scroll_value)

    def restore_post_save_view_state(self, scroll_value: int | None) -> None:
        self._restore_post_save_view_state(scroll_value)

        def apply_again(window=self, value=scroll_value):
            try:
                window._restore_post_save_view_state(value)
            except Exception:  # noqa: BLE001
                return

        try:
            QTimer.singleShot(0, apply_again)
        except Exception:  # noqa: BLE001
            apply_again()

    def set_unsaved_changes(self, dirty: bool):
        self.has_unsaved_changes = bool(dirty)
        self.setWindowModified(self.has_unsaved_changes)
        if hasattr(self, "refresh_save_button_emphasis"):
            self.refresh_save_button_emphasis()
        if hasattr(self, "update_action_states"):
            self.update_action_states()

    def on_form_input_changed(self, *_):
        if self.is_form_tracking_suppressed():
            return
        self.set_unsaved_changes(True)
        if hasattr(self, "refresh_shell_state"):
            self.refresh_shell_state()
        self.validate_form_inputs()

    def reload_saved_config(self):
        self.config = load_config()
        self._profile_draft = None
        self._prompt_preset_draft = None
        if hasattr(self, "normalize_runtime_unpinned_overlay_width_state"):
            self.normalize_runtime_unpinned_overlay_width_state()
        self.load_profile_to_form(self.config.active_profile_name)
        self.load_prompt_preset_to_form(self.config.active_prompt_preset_name)
        try:
            self.setup_hotkey_listener(initial=True, config=self.config, raise_on_error=True)
        except Exception as exc:  # noqa: BLE001
            self.log_error(f"Failed to restore saved hotkeys: {exc}")
            self.handle_error(exc)

    def discard_unsaved_changes(self):
        if not getattr(self, "has_unsaved_changes", False):
            return False
        scroll_value = self.current_settings_scroll_value()
        self.reload_saved_config()
        self.restore_post_save_view_state(scroll_value)
        self.set_status("changes_discarded")
        self.log("Discarded unsaved changes and restored saved settings")
        return True

    def capture_settings_draft(self, name: str, previous_name: str) -> SettingsDraft:
        return SettingsDraft(
            name,
            previous_name,
            self.capture_settings_snapshot(),
            tuple(profile.name for profile in self.config.api_profiles),
            tuple(preset.name for preset in self.config.prompt_presets),
        )

    def settings_draft_has_other_changes(self, draft: SettingsDraft) -> bool:
        current = self.capture_settings_draft(draft.name, draft.previous_name)
        current.form.theme_mode = draft.form.theme_mode
        current.form.active_record_target = draft.form.active_record_target
        return current != draft

    def prompt_unsaved_changes(self) -> QMessageBox.StandardButton:
        return show_custom_message_box(
            self,
            self.tr("unsaved_changes_title"),
            self.tr("unsaved_changes_message"),
            icon=QMessageBox.Warning,
            actions=[
                MessageBoxAction(self.tr("unsaved_changes_save"), QMessageBox.AcceptRole, QMessageBox.Save, variant="primary", is_default=True),
                MessageBoxAction(self.tr("unsaved_changes_discard"), QMessageBox.DestructiveRole, QMessageBox.Discard, variant="danger"),
                MessageBoxAction(self.tr("unsaved_changes_cancel"), QMessageBox.RejectRole, QMessageBox.Cancel, variant="neutral", is_escape=True),
            ],
            preserve_initial_focus=False,
            escape_result=QMessageBox.Cancel,
            center_text=True,
        )

    def resolve_unsaved_changes(self, *, for_exit: bool = False) -> bool:
        if not getattr(self, "has_unsaved_changes", False):
            return True
        choice = self.prompt_unsaved_changes()
        if choice == QMessageBox.Save:
            return self.save_settings()
        if choice == QMessageBox.Discard:
            if not for_exit:
                self.reload_saved_config()
            return True
        return False

    def display_model_name(self, model_name: str, provider: str | None = None) -> str:
        active_provider = normalize_provider_name(provider or self.provider_combo.currentData() or self.get_active_profile().provider)
        return display_model_value(model_name, active_provider)

    def normalize_model_name(self, model_name: str, provider: str | None = None) -> str:
        active_provider = normalize_provider_name(provider or self.provider_combo.currentData() or self.get_active_profile().provider)
        return normalize_model_value(model_name, active_provider)

    def update_mode_options(self, current: str | None = None):
        current_value = current or self.mode_combo.currentData() or self.config.mode
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        self.mode_combo.addItem(self.tr("mode_book_lr"), "book_lr")
        self.mode_combo.addItem(self.tr("mode_web_ud"), "web_ud")
        index = self.mode_combo.findData(current_value)
        self.mode_combo.setCurrentIndex(max(0, index))
        self.mode_combo.blockSignals(False)

    def update_theme_mode_options(self, current: str | None = None):
        current_value = normalize_theme_mode(current or self.current_theme_mode() or getattr(self.config, "theme_mode", DEFAULT_THEME_MODE))
        symbols = {
            "system": "◐",
            "light": "☀",
            "dark": "☾",
        }
        tooltips = {
            "system": self.tr("theme_system"),
            "light": self.tr("theme_light"),
            "dark": self.tr("theme_dark"),
        }
        if hasattr(self, "theme_mode_switch"):
            self.theme_mode_switch.setToolTip(self.tr("theme_mode"))
            self.theme_mode_switch.setAccessibleName(self.tr("theme_mode"))
        if hasattr(self, "theme_mode_buttons"):
            for mode, button in self.theme_mode_buttons.items():
                button.blockSignals(True)
                button.setText(symbols[mode])
                button.setToolTip(tooltips[mode])
                button.setAccessibleName(tooltips[mode])
                button.setChecked(mode == current_value)
                button.blockSignals(False)
            return

        if hasattr(self, "theme_mode_combo"):
            self.theme_mode_combo.blockSignals(True)
            self.theme_mode_combo.clear()
            self.theme_mode_combo.addItem(self.tr("theme_system"), "system")
            self.theme_mode_combo.addItem(self.tr("theme_light"), "light")
            self.theme_mode_combo.addItem(self.tr("theme_dark"), "dark")
            index = self.theme_mode_combo.findData(current_value)
            self.theme_mode_combo.setCurrentIndex(max(0, index))
            self.theme_mode_combo.blockSignals(False)

    def update_provider_options(self):
        current = self.provider_combo.currentData() or self.get_active_profile().provider
        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        for key in ("gemini", "openai"):
            self.provider_combo.addItem(self.provider_display(key), key)
        idx = self.provider_combo.findData(current)
        self.provider_combo.setCurrentIndex(max(0, idx))
        self.provider_combo.blockSignals(False)

    def update_reasoning_effort_options(self, value: str | None = None):
        self.generation_controls.update_reasoning_options(self.provider_combo.currentData() or "gemini", value)

    def on_provider_selected(self):
        provider = normalize_provider_name(self.provider_combo.currentData() or "gemini")
        self.update_reasoning_effort_options()
        if self.is_form_tracking_suppressed():
            self._form_provider = provider
            return
        profile = self.get_active_profile()
        previous_provider = getattr(self, "_form_provider", profile.provider)
        if provider != previous_provider:
            self.base_url_edit.setText(default_base_url_for_provider(provider))
            default_model = profile.model if provider == profile.provider else default_model_for_provider(provider)
            self.model_combo.clear()
            if default_model:
                self.model_combo.addItem(self.display_model_name(default_model, provider))
            self.model_combo.setCurrentText(self.display_model_name(default_model, provider))
        else:
            if not self.base_url_edit.text().strip():
                self.base_url_edit.setText(default_base_url_for_provider(provider))
            if not self.model_combo.currentText().strip():
                default_model = profile.model if provider == profile.provider else default_model_for_provider(provider)
                self.model_combo.setCurrentText(self.display_model_name(default_model, provider))
        self._form_provider = provider
        self.on_form_input_changed()
        self.log_debug(f"Provider changed to: {provider}")

    def refresh_profile_combo(self):
        self.ensure_profile_list()
        names = [profile.name for profile in self.config.api_profiles]
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(names)
        idx = self.profile_combo.findText(self.config.active_profile_name)
        self.profile_combo.setCurrentIndex(max(0, idx))
        self.profile_combo.blockSignals(False)

    def find_profile_by_name(self, name: str) -> ApiProfile | None:
        for profile in getattr(self.config, "api_profiles", []) or []:
            if profile.name == name:
                return profile
        return None

    def ensure_profile_list(self) -> list[ApiProfile]:
        profiles = list(getattr(self.config, "api_profiles", []) or [])
        if not profiles:
            profiles = [ApiProfile()]
            self.config.api_profiles = profiles
        if not getattr(self.config, "active_profile_name", ""):
            self.config.active_profile_name = profiles[0].name
        return profiles

    def get_profile_by_name(self, name: str) -> ApiProfile:
        profiles = self.ensure_profile_list()
        return self.find_profile_by_name(name) or profiles[0]

    def get_active_profile(self) -> ApiProfile:
        return self.get_profile_by_name(self.config.active_profile_name)

    def on_profile_selected(self, name: str):
        if not name:
            return
        if name == self.config.active_profile_name:
            return
        if not self.resolve_unsaved_changes():
            self.refresh_profile_combo()
            return
        self.load_profile_to_form(name)

    def mask_api_key_line(self, value: str) -> str:
        value = value.strip()
        if not value:
            return ""
        if len(value) <= 8:
            return value[:1] + "*" * max(1, len(value) - 2) + value[-1:]
        return f"{value[:4]}{'*' * max(3, len(value) - 8)}{value[-4:]}"

    def set_api_keys_editor_text(self, text: str):
        self._updating_api_keys = True
        self.api_keys_edit.setPlainText(text)
        self._updating_api_keys = False

    def _default_api_keys_hint_key(self) -> str:
        if self.api_keys_visible:
            return "api_keys_hint"
        return "api_keys_mask_hint_empty" if not getattr(self, "api_keys_actual_text", "").strip() else "api_keys_mask_hint"

    def _apply_api_keys_hint_text(self) -> None:
        hint_key = getattr(self, "_api_keys_hint_override_key", None) or self._default_api_keys_hint_key()
        self.api_keys_hint.setText(self.tr(hint_key))

    def _set_api_keys_reveal_pulse(self, state: str | None) -> None:
        normalized_state = "peak" if state == "peak" else "idle"
        if hasattr(self, "api_keys_toggle_button"):
            self.api_keys_toggle_button.setProperty("apiKeysRevealState", normalized_state)
            self._refresh_widget_style(self.api_keys_toggle_button)

    def nudge_api_keys_visibility_affordance(self) -> None:
        if self.api_keys_visible:
            return
        self._api_keys_hint_override_key = "api_keys_reveal_nudge_hint"
        self._apply_api_keys_hint_text()
        pulse_id = int(getattr(self, "_api_keys_reveal_pulse_id", 0)) + 1
        self._api_keys_reveal_pulse_id = pulse_id
        self._set_api_keys_reveal_pulse("peak")

        def idle_pulse(window=self, expected_id=pulse_id):
            try:
                if getattr(window, "_api_keys_reveal_pulse_id", 0) != expected_id:
                    return
                window._set_api_keys_reveal_pulse("idle")
            except (RuntimeError, ReferenceError, TypeError):
                return

        def finish_pulse(window=self, expected_id=pulse_id):
            try:
                if getattr(window, "_api_keys_reveal_pulse_id", 0) != expected_id:
                    return
                if getattr(window, "_api_keys_hint_override_key", None) == "api_keys_reveal_nudge_hint":
                    window._api_keys_hint_override_key = None
                    window._apply_api_keys_hint_text()
            except (RuntimeError, ReferenceError, TypeError):
                return

        QTimer.singleShot(240, idle_pulse)
        QTimer.singleShot(1450, finish_pulse)

    def is_hidden_api_keys_interaction_target(self, watched) -> bool:
        editor = getattr(self, "api_keys_edit", None)
        surface = getattr(self, "api_keys_editor_surface", None)
        if editor is None:
            return False
        viewport = editor.viewport() if hasattr(editor, "viewport") else None
        return watched is editor or watched is surface or watched is viewport

    def refresh_api_keys_editor(self):
        masked_lines = [self.mask_api_key_line(line) for line in self.api_keys_actual_text.splitlines() if line.strip()]
        display_text = self.api_keys_actual_text if self.api_keys_visible else "\n".join(masked_lines)
        self.set_api_keys_editor_text(display_text)
        self.api_keys_edit.setReadOnly(not self.api_keys_visible)
        self.api_keys_edit.setFocusPolicy(Qt.StrongFocus if self.api_keys_visible else Qt.NoFocus)
        self.api_keys_edit.setProperty("concealed", not self.api_keys_visible)
        self._refresh_widget_style(self.api_keys_edit)
        if self.api_keys_visible:
            self._sync_multiline_editor_surface_state(self.api_keys_edit, focused=self.api_keys_edit.hasFocus())
        else:
            clear_focus_if_alive(self.api_keys_edit)
            self._sync_multiline_editor_surface_state(self.api_keys_edit, focused=False)
        self.api_keys_edit.setPlaceholderText(
            self.tr("api_keys_placeholder")
            if self.api_keys_visible
            else ("" if self.api_keys_actual_text.strip() else self.tr("api_keys_hidden_empty_placeholder"))
        )
        if hasattr(self, "api_keys_shell"):
            self.api_keys_shell.setProperty("concealed", not self.api_keys_visible)
            self._refresh_widget_style(self.api_keys_shell)
        if hasattr(self, "api_keys_editor_surface"):
            self.api_keys_editor_surface.setProperty("concealed", not self.api_keys_visible)
            self._refresh_widget_style(self.api_keys_editor_surface)
        self.api_keys_label_row.setText(self.tr("api_keys") if self.api_keys_visible else self.tr("api_keys_hidden"))
        self.api_keys_toggle_button.setText(
            self.tr("hide_api_keys") if self.api_keys_visible else self.tr("show_api_keys")
        )
        self._apply_api_keys_hint_text()

    def on_api_keys_text_changed(self):
        if getattr(self, "_updating_api_keys", False) or self.is_form_tracking_suppressed():
            return
        if self.api_keys_visible:
            self.api_keys_actual_text = self.api_keys_edit.toPlainText()
        self.on_form_input_changed()

    def toggle_api_keys_visibility(self):
        if self.api_keys_visible:
            self.api_keys_actual_text = self.api_keys_edit.toPlainText()
            self.api_keys_visible = False
        else:
            self.api_keys_visible = True
        self._api_keys_hint_override_key = None
        self._set_api_keys_reveal_pulse("idle")
        self.refresh_api_keys_editor()
        if self.api_keys_visible:
            try:
                self.api_keys_edit.setFocus(Qt.OtherFocusReason)
            except Exception:  # noqa: BLE001
                pass
        self.validate_form_inputs()

    def get_api_keys_text(self) -> str:
        if self.api_keys_visible:
            self.api_keys_actual_text = self.api_keys_edit.toPlainText()
        return getattr(self, "api_keys_actual_text", "")

    def capture_settings_snapshot(self) -> SettingsFormSnapshot:
        current_profile = self.get_active_profile()
        current_prompt_preset = self.get_active_prompt_preset()
        return SettingsFormSnapshot(
            profile_name=self.profile_name_edit.text().strip(),
            provider=normalize_provider_name(self.provider_combo.currentData() or current_profile.provider),
            base_url=self.base_url_edit.text().strip(),
            model_text=self.model_combo.currentText().strip(),
            model_items=[self.model_combo.itemText(index) for index in range(self.model_combo.count())],
            api_keys_text=self.get_api_keys_text(),
            retry_count=self.retry_count_spin.value(),
            retry_interval=self.retry_interval_spin.value(),
            reasoning_effort=self.reasoning_effort_combo.currentData() or "default",
            use_default_temperature=self.use_default_temperature_checkbox.isChecked(),
            target_language=self.target_language_edit.text().strip(),
            ui_language=self.ui_language_combo.currentText().strip(),
            theme_mode=self.current_theme_mode(),
            hotkey=self.hotkey_edit.text().strip(),
            selection_hotkey=self.selection_hotkey_edit.text().strip(),
            input_hotkey=self.input_hotkey_edit.text().strip(),
            overlay_font_family=self.overlay_font_combo.currentFont().family(),
            overlay_font_size=self.overlay_font_size_spin.value(),
            temperature=self.temperature_spin.value(),
            overlay_width=self.overlay_width_spin.value(),
            overlay_height=self.overlay_height_spin.value(),
            overlay_margin=self.overlay_margin_spin.value(),
            overlay_auto_expand_top_margin=self.overlay_auto_expand_top_margin_spin.value(),
            overlay_auto_expand_bottom_margin=self.overlay_auto_expand_bottom_margin_spin.value(),
            toast_duration_seconds=self.toast_duration_spin.value(),
            stream_responses=self.stream_responses_checkbox.isChecked(),
            render_markdown=self.render_markdown_checkbox.isChecked(),
            debug_logging_enabled=self.debug_logging_checkbox.isChecked(),
            check_updates_on_startup=self.check_updates_on_startup_checkbox.isChecked(),
            close_to_tray_on_close=self.close_to_tray_on_close_checkbox.isChecked(),
            mode=self.mode_combo.currentData() or self.config.mode,
            prompt_preset_name=self.prompt_preset_name_edit.text().strip() or current_prompt_preset.name,
            image_prompt=self.image_prompt_edit.toPlainText(),
            text_prompt=self.text_prompt_edit.toPlainText(),
            active_record_target=getattr(self, "hotkey_record_target", None),
        )

    def widget_for_field_key(self, field_key: str):
        widget_name = self.FIELD_WIDGET_MAP.get(field_key)
        return getattr(self, widget_name, None) if widget_name else None

    def _refresh_widget_style(self, widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()
        line_edit = widget.lineEdit() if hasattr(widget, "lineEdit") else None
        if line_edit:
            line_edit.setProperty("invalid", widget.property("invalid"))
            line_edit.style().unpolish(line_edit)
            line_edit.style().polish(line_edit)
            line_edit.update()

    def multiline_editor_surface_for(self, widget):
        return getattr(self, "_multiline_editor_surfaces", {}).get(widget)

    def _sync_multiline_editor_surface_state(self, widget, *, focused: bool | None = None, invalid: bool | None = None):
        surface = self.multiline_editor_surface_for(widget)
        if surface is None:
            return
        if focused is not None:
            surface.setProperty("focused", bool(focused))
        if invalid is not None:
            surface.setProperty("invalid", bool(invalid))
        self._refresh_widget_style(surface)

    def set_widget_invalid(self, widget, invalid: bool):
        widget.setProperty("invalid", invalid)
        self._refresh_widget_style(widget)
        if self.multiline_editor_surface_for(widget) is not None:
            self._sync_multiline_editor_surface_state(widget, invalid=invalid)

    def set_validation_message(self, label, messages: list[str]):
        if messages:
            label.setText("\n".join(f"• {message}" for message in messages[:3]))
            label.show()
        else:
            label.clear()
            label.hide()

    def validate_form_inputs(self, *, focus_first_invalid: bool = False, scope: str = "save") -> tuple[bool, str]:
        tracked_widgets = [
            self.profile_name_edit,
            self.base_url_edit,
            self.model_combo,
            self.api_keys_edit,
            self.prompt_preset_name_edit,
            self.image_prompt_edit,
            self.text_prompt_edit,
            self.target_language_edit,
            self.hotkey_edit,
            self.selection_hotkey_edit,
            self.input_hotkey_edit,
        ]
        for widget in tracked_widgets:
            self.set_widget_invalid(widget, False)
        snapshot = self.capture_settings_snapshot()
        validation = validate_settings_snapshot(
            snapshot,
            existing_profile_names={profile.name for profile in self.config.api_profiles},
            current_profile_name=self.get_active_profile().name,
            existing_prompt_preset_names={preset.name for preset in self.config.prompt_presets},
            current_prompt_preset_name=self.get_active_prompt_preset().name,
            normalize_hotkey=self.normalize_hotkey,
            hotkey_has_modifier=self.hotkey_has_modifier,
            tr=self.tr,
            scope=scope,
        )
        invalid_widgets = []
        for field_key in validation.field_keys():
            widget = self.widget_for_field_key(field_key)
            if widget is None:
                continue
            self.set_widget_invalid(widget, True)
            if widget not in invalid_widgets:
                invalid_widgets.append(widget)

        self.set_validation_message(self.api_validation_label, validation.messages_for_category("api"))
        self.set_validation_message(self.prompt_validation_label, validation.messages_for_category("prompt"))
        self.set_validation_message(self.reading_validation_label, validation.messages_for_category("reading"))

        if focus_first_invalid and invalid_widgets:
            invalid_widgets[0].setFocus()
        return validation.is_valid, validation.first_error

    def eventFilter(self, watched, event):
        if self.multiline_editor_surface_for(watched) is not None:
            if event.type() == QEvent.Type.FocusIn:
                self._sync_multiline_editor_surface_state(watched, focused=True)
            elif event.type() == QEvent.Type.FocusOut:
                self._sync_multiline_editor_surface_state(watched, focused=False)

        if self.is_hidden_api_keys_interaction_target(watched) and not getattr(self, "api_keys_visible", False):
            if event.type() in {QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick}:
                if (
                    hasattr(self, "api_keys_toggle_button")
                    and hasattr(self, "api_keys_hint")
                    and hasattr(self, "api_keys_editor_surface")
                ):
                    self.nudge_api_keys_visibility_affordance()
                return True

        return super().eventFilter(watched, event)

    def load_profile_to_form(
        self, profile_name: str, *, refresh_ui: bool = True, validate_form: bool = True,
        mark_clean: bool = True, refresh_shell: bool = True, load_shared_settings: bool = True,
    ):
        self.stop_hotkey_recording(cancelled=False)
        self.ensure_profile_list()
        profile = self.get_profile_by_name(profile_name)
        self._suppress_form_tracking = True
        try:
            self.config.active_profile_name = profile.name
            self.refresh_profile_combo()
            self.profile_name_edit.setText(profile.name)
            self._form_provider = normalize_provider_name(profile.provider)
            idx = self.provider_combo.findData(profile.provider)
            self.provider_combo.setCurrentIndex(max(0, idx))
            self.base_url_edit.setText(profile.base_url or default_base_url_for_provider(profile.provider))
            self.model_combo.clear()
            self.model_combo.addItems(unique_non_empty(self.display_model_name(m, profile.provider) for m in (profile.available_models or [profile.model])))
            self.model_combo.setCurrentText(self.display_model_name(profile.model, profile.provider))
            self.api_keys_actual_text = "\n".join(profile.api_keys)
            self._api_keys_hint_override_key = None
            self._set_api_keys_reveal_pulse("idle")
            self.refresh_api_keys_editor()
            self.retry_count_spin.setValue(profile.retry_count)
            self.retry_interval_spin.setValue(profile.retry_interval)
            temperature = self.config.temperature if load_shared_settings else self.current_temperature()
            self.generation_controls.load(profile, temperature)
            if load_shared_settings:
                self._load_shared_settings_to_form()
        finally:
            self._suppress_form_tracking = False
        if refresh_ui:
            self.apply_language()
        if validate_form:
            self.validate_form_inputs()
        if mark_clean:
            self.set_unsaved_changes(False)
        if refresh_shell and hasattr(self, "refresh_shell_state"):
            self.refresh_shell_state()

    def _load_shared_settings_to_form(self):
        config = self.config
        self.target_language_edit.setText(config.target_language)
        self.ui_language_combo.setCurrentText(config.ui_language)
        self.update_theme_mode_options(getattr(config, "theme_mode", DEFAULT_THEME_MODE))
        self.hotkey_edit.setText(config.hotkey)
        self.selection_hotkey_edit.setText(config.selection_hotkey)
        self.input_hotkey_edit.setText(config.input_hotkey)
        font_family = resolve_overlay_font_family(config.overlay_font_family, target_language=config.target_language)
        self.overlay_font_combo.setCurrentFont(QFont(font_family))
        self.overlay_font_size_spin.setValue(config.overlay_font_size)
        self.overlay_width_spin.setValue(config.overlay_width)
        self.overlay_height_spin.setValue(config.overlay_height)
        self.overlay_margin_spin.setValue(config.margin)
        self.overlay_auto_expand_top_margin_spin.setValue(int(getattr(config, "overlay_auto_expand_top_margin", 42)))
        self.overlay_auto_expand_bottom_margin_spin.setValue(int(getattr(config, "overlay_auto_expand_bottom_margin", 24)))
        self.toast_duration_spin.setValue(float(getattr(config, "toast_duration_seconds", 1.5)))
        self.stream_responses_checkbox.setChecked(bool(getattr(config, "stream_responses", True)))
        self.render_markdown_checkbox.setChecked(bool(getattr(config, "render_markdown", False)))
        self.debug_logging_checkbox.setChecked(bool(getattr(config, "debug_logging_enabled", False)))
        self.check_updates_on_startup_checkbox.setChecked(bool(getattr(config, "check_updates_on_startup", False)))
        self.close_to_tray_on_close_checkbox.setChecked(bool(getattr(config, "close_to_tray_on_close", False)))
        self.update_mode_options(config.mode)

    def next_profile_name(self) -> str:
        existing = {profile.name for profile in self.config.api_profiles}
        index = 1
        while True:
            candidate = self.tr("profile_name_template", index=index)
            if candidate not in existing:
                return candidate
            index += 1

    def validate_profile_name(self, name: str, current_name: str | None = None) -> str:
        try:
            return validate_profile_name_rule(
                name,
                {profile.name for profile in self.config.api_profiles},
                current_name,
                fallback_name=self.tr("untitled_profile"),
            )
        except ValueError as exc:
            raise ValueError(self.tr("profile_name_exists", name=str(exc))) from exc

    def build_profile_from_form(self, *, validate_name: bool = True) -> ApiProfile:
        snapshot = self.capture_settings_snapshot()
        current_profile = self.get_active_profile()
        profile = build_profile_from_snapshot(snapshot, current_profile=current_profile)
        if validate_name:
            profile.name = self.validate_profile_name(profile.name, current_profile.name)
        return profile

    def create_new_profile(self):
        if not self.resolve_unsaved_changes():
            return
        profile = ApiProfile(name=self.next_profile_name())
        self._profile_draft = self.capture_settings_draft(profile.name, self.config.active_profile_name)
        self.config.api_profiles.append(profile)
        self.load_profile_to_form(profile.name)
        self.set_unsaved_changes(True)
        self.log(f"Created new profile: {profile.name}")

    def delete_current_profile(self):
        if len(self.config.api_profiles) <= 1:
            show_warning_message(self, self.tr("warning_title"), self.tr("at_least_one_profile"))
            return
        name = self.config.active_profile_name
        draft = getattr(self, "_profile_draft", None)
        if draft is not None and draft.name != name:
            draft = None
        if not show_destructive_confirmation(
            self,
            self.tr("confirm_title"),
            self.tr("confirm_discard_new_profile" if draft else "confirm_delete_profile", name=name),
            confirm_text=self.tr("discard_draft" if draft else "delete_profile"),
            cancel_text=self.tr("unsaved_changes_cancel"),
        ):
            return
        self.config.api_profiles = [profile for profile in self.config.api_profiles if profile.name != name]
        next_name = draft.previous_name if draft and self.find_profile_by_name(draft.previous_name) else self.config.api_profiles[0].name
        self.load_profile_to_form(next_name, mark_clean=False, load_shared_settings=False)
        if draft:
            self._profile_draft = None
            self.set_unsaved_changes(self.settings_draft_has_other_changes(draft))
            self.set_status("draft_discarded", name=name)
            return
        self.set_unsaved_changes(True)
        self.set_status("profile_deleted", name=name)
        self.log(f"Deleted profile (pending save): {name}")

    def sync_form_to_config(self) -> tuple[str, AppConfig, ApiProfile]:
        valid, first_error = self.validate_form_inputs(focus_first_invalid=True, scope="save")
        if not valid:
            raise ValueError(first_error)
        snapshot = self.capture_settings_snapshot()
        previous_language, candidate_config, profile, _ = build_candidate_config(
            self.config,
            snapshot,
            current_profile=self.get_active_profile(),
            current_prompt_preset=self.get_active_prompt_preset(),
        )
        profile.name = self.validate_profile_name(profile.name, self.get_active_profile().name)
        return previous_language, candidate_config, profile

    def auto_save_theme_mode(self) -> bool:
        previous_mode = normalize_theme_mode(getattr(self.config, "theme_mode", DEFAULT_THEME_MODE))
        selected_mode = self.current_theme_mode()
        if selected_mode == previous_mode:
            return True
        keep_dirty = bool(getattr(self, "has_unsaved_changes", False))
        try:
            save_theme_mode(selected_mode)
        except Exception as exc:  # noqa: BLE001
            self._suppress_form_tracking = True
            try:
                self.update_theme_mode_options(previous_mode)
            finally:
                self._suppress_form_tracking = False
            self.handle_error(exc)
            return False
        self.config.theme_mode = selected_mode
        self.set_status("settings_saved")
        self.log(f"Theme mode auto-saved: {selected_mode}")
        self.set_unsaved_changes(keep_dirty)
        return True

    def save_settings(self):
        try:
            saved_scroll_value = self.current_settings_scroll_value()
            valid, _ = self.validate_form_inputs(focus_first_invalid=True, scope="save")
            if not valid:
                self.set_status("validation_failed")
                return False
            previous_runtime_config = copy.deepcopy(self.config)
            previous_language, candidate_config, profile = self.sync_form_to_config()
            try:
                self.setup_hotkey_listener(initial=True, config=candidate_config, raise_on_error=True)
            except Exception as exc:  # noqa: BLE001
                self.config = previous_runtime_config
                if hasattr(self, "normalize_runtime_unpinned_overlay_width_state"):
                    self.normalize_runtime_unpinned_overlay_width_state()
                self.restore_post_save_view_state(saved_scroll_value)
                try:
                    self.setup_hotkey_listener(initial=True, config=previous_runtime_config, raise_on_error=True)
                except Exception as restore_exc:  # noqa: BLE001
                    self.log_error(f"Failed to restore previous hotkeys after save abort: {restore_exc}")
                self.set_status("hotkey_register_failed", error=exc)
                self.log_error(f"Settings not saved because hotkey registration failed: {exc}")
                show_critical_message(self, self.tr("error_title"), self.tr("save_settings_aborted_hotkeys", error=exc))
                return False

            self.config = candidate_config
            if hasattr(self, "normalize_runtime_unpinned_overlay_width_state"):
                self.normalize_runtime_unpinned_overlay_width_state()
            save_config(self.config)
            self.apply_language()
            self.load_profile_to_form(self.config.active_profile_name)
            self.load_prompt_preset_to_form(self.config.active_prompt_preset_name)
            self._profile_draft = None
            self._prompt_preset_draft = None
            self.restore_post_save_view_state(saved_scroll_value)
            self.set_status("language_saved" if self.config.ui_language != previous_language else "settings_saved")
            self.log(f"Saved profile: {profile.name} | provider={profile.provider} | base_url={profile.base_url}")
            return True
        except Exception as exc:  # noqa: BLE001
            try:
                restored_config = copy.deepcopy(locals().get("previous_runtime_config", self.config))
                self.config = restored_config
                if hasattr(self, "normalize_runtime_unpinned_overlay_width_state"):
                    self.normalize_runtime_unpinned_overlay_width_state()
                self.setup_hotkey_listener(initial=True, config=restored_config, raise_on_error=True)
            except Exception as restore_exc:  # noqa: BLE001
                self.log_error(f"Failed to restore runtime state after save error: {restore_exc}")
            self.handle_error(exc)
            return False

    def on_ui_language_changed(self, value: str):
        if value not in I18N:
            return
        if self.is_form_tracking_suppressed():
            return
        self.apply_language()
        self.on_form_input_changed()

    def on_theme_mode_changed(self, _value: str):
        if self.is_form_tracking_suppressed():
            return
        if self.auto_save_theme_mode():
            self.apply_language()
