import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.config_store import _config_to_dict, _migrate_legacy_config, load_config, save_config, save_theme_mode


class ConfigStoreMigrationTests(unittest.TestCase):
    def test_save_theme_mode_only_changes_the_saved_theme(self):
        original = {"theme_mode": "system", "api_profiles": [{"name": "Saved"}], "legacy_field": True}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            with patch("app.config_store.CONFIG_PATH", path):
                save_theme_mode("dark")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {**original, "theme_mode": "dark"})

    def test_missing_font_follows_target_language_independently_of_ui(self):
        for language, expected in (("繁體中文", "Noto Sans TC"), ("简体中文", "Noto Sans SC"), ("日本語", "Noto Sans JP"), ("English", "Noto Sans"), ("zh-Hans", "Noto Sans SC"), ("en-US", "Noto Sans")):
            for ui in ("en", "zh-CN", "zh-TW"):
                with self.subTest(language=language, ui=ui):
                    config = _migrate_legacy_config({"target_language": language, "ui_language": ui})
                    self.assertEqual(config.overlay_font_family, expected)
                    config.overlay_font_family = ""
                    self.assertEqual(_migrate_legacy_config(_config_to_dict(config)).overlay_font_family, expected)

    def test_new_config_and_model_choose_language_specific_font(self):
        from app.config_store import _default_app_config
        from app.models import AppConfig
        for ui, language, font in (("zh-TW", "繁體中文", "Noto Sans TC"), ("zh-CN", "简体中文", "Noto Sans SC"), ("en", "English", "Noto Sans")):
            with patch("app.config_store.detect_system_ui_language", return_value=ui):
                self.assertEqual(_default_app_config().overlay_font_family, font)
            self.assertEqual(AppConfig(target_language=language).overlay_font_family, font)

    def test_existing_overlay_font_preferences_are_preserved(self):
        for family in ("Microsoft JhengHei UI", "Noto Sans TC", "Noto Sans SC", "Noto Sans JP", "Noto Sans", "Custom Reader Font"):
            with self.subTest(font=family):
                config = _migrate_legacy_config({"overlay_font_family": family, "target_language": "English", "ui_language": "zh-CN"})
                self.assertEqual(config.overlay_font_family, family)

    def test_copy_mode_defaults_and_round_trips_through_config_file(self):
        self.assertEqual(_migrate_legacy_config({}).overlay_copy_mode, "original")
        for invalid in (None, "unknown", 42, [], {}):
            with self.subTest(invalid=invalid):
                self.assertEqual(_migrate_legacy_config({"overlay_copy_mode": invalid}).overlay_copy_mode, "original")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config = _migrate_legacy_config({"overlay_copy_mode": "plain"})
            save_config(config, path=path)
            with patch("app.config_store.CONFIG_PATH", path):
                self.assertEqual(load_config().overlay_copy_mode, "plain")

    def test_new_generation_settings_default_and_round_trip(self):
        config = _migrate_legacy_config({})
        self.assertFalse(config.render_markdown)
        self.assertEqual(config.api_profiles[0].reasoning_effort, "default")
        self.assertTrue(config.api_profiles[0].use_default_temperature)
        config.render_markdown = True
        config.api_profiles[0].reasoning_effort = "high"
        config.api_profiles[0].use_default_temperature = False
        restored = _migrate_legacy_config(_config_to_dict(config))
        self.assertTrue(restored.render_markdown)
        self.assertEqual(restored.api_profiles[0].reasoning_effort, "high")
        self.assertFalse(restored.api_profiles[0].use_default_temperature)

    def test_migrate_profiles_with_invalid_shapes_is_normalized(self):
        with patch("app.config_store.detect_system_ui_language", return_value="zh-CN"):
            config = _migrate_legacy_config(
            {
                "target_language": "",
                "mode": "sideways",
                "temperature": "9.9",
                "overlay_width": "bad",
                "overlay_height": 10000,
                "margin": -5,
                "overlay_auto_expand_top_margin": -50,
                "overlay_auto_expand_bottom_margin": 1,
                "ui_language": "jp",
                "hotkey": "",
                "overlay_font_family": "",
                "theme_mode": "midnight",
                "overlay_font_size": 1,
                "overlay_opacity": 5,
                "overlay_pinned": "yes",
                "overlay_pinned_x": "120",
                "overlay_pinned_y": 140,
                "overlay_pinned_width": "600",
                "overlay_pinned_height": 10000,
                "active_profile_name": "missing",
                "api_profiles": {
                    "name": " Demo ",
                    "provider": "OPENAI",
                    "base_url": "   ",
                    "api_keys": "key-1\nkey-2\nkey-1",
                    "model": "models/gpt-4o-mini",
                    "available_models": "gpt-4o-mini\nmodels/gpt-4.1",
                    "retry_count": 99,
                    "retry_interval": -3,
                },
            }
            )

        self.assertEqual(config.target_language, "English")
        self.assertEqual(config.mode, "book_lr")
        self.assertEqual(config.temperature, 2.0)
        self.assertEqual(config.overlay_width, 440)
        self.assertEqual(config.overlay_height, 1600)
        self.assertEqual(config.margin, 8)
        self.assertEqual(config.overlay_auto_expand_top_margin, 0)
        self.assertEqual(config.overlay_auto_expand_bottom_margin, 8)
        self.assertEqual(config.ui_language, "en")
        self.assertEqual(config.hotkey, "Shift+Win+X")
        self.assertEqual(config.selection_hotkey, "Shift+Win+C")
        self.assertEqual(config.input_hotkey, "Shift+Win+Z")
        self.assertEqual(config.theme_mode, "system")
        self.assertEqual(config.overlay_font_family, "Noto Sans")
        self.assertEqual(config.overlay_font_size, 10)
        self.assertEqual(config.overlay_opacity, 5)
        self.assertTrue(config.overlay_pinned)
        self.assertEqual(config.overlay_pinned_x, 120)
        self.assertEqual(config.overlay_pinned_y, 140)
        self.assertEqual(config.overlay_pinned_width, 600)
        self.assertEqual(config.overlay_pinned_height, 1600)
        self.assertEqual(config.active_prompt_preset_name, "翻譯 (Translate)")
        self.assertEqual(len(config.prompt_presets), 4)
        self.assertEqual(config.prompt_presets[0].name, "翻譯 (Translate)")
        self.assertEqual(config.prompt_presets[0].builtin_id, "translate")
        self.assertEqual(config.prompt_presets[3].builtin_id, "ocr_raw")
        self.assertEqual(len(config.api_profiles), 1)

        profile = config.api_profiles[0]
        self.assertEqual(profile.name, "Demo")
        self.assertEqual(profile.provider, "openai")
        self.assertEqual(profile.base_url, "https://api.openai.com")
        self.assertEqual(profile.api_keys, ["key-1", "key-2"])
        self.assertEqual(profile.available_models, ["gpt-4o-mini", "gpt-4.1"])
        self.assertEqual(profile.model, "gpt-4o-mini")
        self.assertEqual(profile.retry_count, 10)
        self.assertEqual(profile.retry_interval, 0.0)
        self.assertEqual(config.active_profile_name, "Demo")

    def test_migrate_legacy_single_profile_shape(self):
        with patch("app.config_store.detect_system_ui_language", return_value="zh-CN"):
            config = _migrate_legacy_config(
                {
                "target_language": "English",
                "mode": "web_ud",
                "api_key": "legacy-key",
                "base_url": "https://generativelanguage.googleapis.com",
                "model": "gemini-1.5-flash",
                }
            )

        self.assertEqual(config.target_language, "English")
        self.assertEqual(config.mode, "web_ud")
        self.assertEqual(config.ui_language, "zh-CN")
        self.assertEqual(config.active_profile_name, "Default Gemini")
        self.assertEqual(config.theme_mode, "system")
        self.assertEqual(config.overlay_auto_expand_top_margin, 42)
        self.assertEqual(config.overlay_auto_expand_bottom_margin, 24)
        self.assertEqual(config.overlay_opacity, 95)
        self.assertFalse(config.overlay_pinned)
        self.assertIsNone(config.overlay_pinned_x)
        self.assertIsNone(config.overlay_pinned_y)
        self.assertIsNone(config.overlay_pinned_width)
        self.assertIsNone(config.overlay_pinned_height)
        self.assertEqual(config.selection_hotkey, "Shift+Win+C")
        self.assertEqual(config.input_hotkey, "Shift+Win+Z")
        self.assertEqual(len(config.api_profiles), 1)
        self.assertEqual(len(config.prompt_presets), 4)
        self.assertEqual(config.prompt_presets[3].name, "OCR 原文 (Raw OCR)")

        profile = config.api_profiles[0]
        self.assertEqual(profile.provider, "gemini")
        self.assertEqual(profile.api_keys, ["legacy-key"])
        self.assertEqual(profile.model, "models/gemini-1.5-flash")
        self.assertEqual(profile.available_models, ["models/gemini-1.5-flash"])
        self.assertEqual(config.active_prompt_preset_name, "翻譯 (Translate)")

    def test_migrate_string_false_overlay_flag_as_false(self):
        config = _migrate_legacy_config(
            {
                "overlay_pinned": "false",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertFalse(config.overlay_pinned)

    def test_migrate_overlay_unpinned_width_accepts_and_clamps_manual_value(self):
        config = _migrate_legacy_config(
            {
                "overlay_unpinned_width": "10000",
                "overlay_unpinned_width_source": "manual",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertIsNone(config.overlay_unpinned_width)
        self.assertEqual(config.overlay_unpinned_width_source, "")

    def test_migrate_legacy_overlay_unpinned_width_without_manual_source_is_ignored(self):
        config = _migrate_legacy_config(
            {
                "overlay_unpinned_width": "10000",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertIsNone(config.overlay_unpinned_width)
        self.assertEqual(config.overlay_unpinned_width_source, "")

    def test_save_config_does_not_persist_overlay_unpinned_width(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config = _migrate_legacy_config({})
            config.overlay_unpinned_width = 620
            config.overlay_unpinned_width_source = "manual"

            save_config(config, path=config_path)

            saved = config_path.read_text(encoding="utf-8")

        self.assertIn('"overlay_unpinned_width": null', saved)
        self.assertIn('"overlay_unpinned_width_source": ""', saved)

    def test_migrate_manual_input_target_language_defaults_to_target_language(self):
        config = _migrate_legacy_config(
            {
                "target_language": "English",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertEqual(config.manual_input_target_language, "English")

    def test_save_config_persists_manual_input_target_language(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config = _migrate_legacy_config({})
            config.manual_input_target_language = "日本語"

            save_config(config, path=config_path)

            saved = config_path.read_text(encoding="utf-8")

        self.assertIn('"manual_input_target_language": "日本語"', saved)



    def test_migrate_zero_overlay_opacity_is_clamped_to_one(self):
        config = _migrate_legacy_config(
            {
                "overlay_opacity": 0,
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertEqual(config.overlay_opacity, 1)

    def test_migrate_close_to_tray_on_close_flag(self):
        config = _migrate_legacy_config(
            {
                "close_to_tray_on_close": "true",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertTrue(config.close_to_tray_on_close)

    def test_migrate_toast_duration_defaults_and_allows_zero_to_disable(self):
        config = _migrate_legacy_config(
            {
                "toast_duration_seconds": 0,
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertEqual(config.toast_duration_seconds, 0.0)

    def test_migrate_stream_responses_defaults_to_true(self):
        config = _migrate_legacy_config(
            {
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertTrue(config.stream_responses)

    def test_migrate_stream_responses_accepts_explicit_false(self):
        config = _migrate_legacy_config({"stream_responses": False, "api_profiles": [{"name": "Default Gemini", "provider": "gemini", "api_keys": ["demo-key"]}]})
        self.assertFalse(config.stream_responses)

    def test_migrate_check_updates_on_startup_flag(self):
        config = _migrate_legacy_config(
            {
                "check_updates_on_startup": "true",
                "api_profiles": [
                    {
                        "name": "Default Gemini",
                        "provider": "gemini",
                        "api_keys": ["demo-key"],
                    }
                ],
            }
        )

        self.assertTrue(config.check_updates_on_startup)

    def test_load_config_reads_existing_portable_config_from_root(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                '{"target_language":"English","mode":"web_ud","api_key":"legacy-key"}',
                encoding="utf-8",
            )

            with patch("app.config_store.CONFIG_PATH", config_path), patch("app.config_store.detect_system_ui_language", return_value="zh-CN"):
                config = load_config()

            self.assertEqual(config.target_language, "English")
            self.assertEqual(config.ui_language, "zh-CN")
            self.assertTrue(config_path.exists())
            self.assertIn("legacy-key", config_path.read_text(encoding="utf-8"))

    def test_load_config_recreates_portable_config_when_root_config_is_broken(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text("{broken json", encoding="utf-8")

            with patch("app.config_store.CONFIG_PATH", config_path), patch("app.config_store.show_startup_warning") as mock_warning, patch("app.config_store.detect_system_ui_language", return_value="en"):
                config = load_config()

            self.assertEqual(config.target_language, "English")
            self.assertEqual(config.ui_language, "en")
            self.assertTrue(config_path.exists())
            self.assertTrue(any(config_path.parent.glob("config.broken-*.json")))
            mock_warning.assert_called_once()

    def test_load_config_uses_target_language_matching_system_language_on_first_start(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"

            with patch("app.config_store.CONFIG_PATH", config_path), patch("app.config_store.detect_system_ui_language", return_value="zh-CN"):
                config = load_config()

            self.assertEqual(config.ui_language, "zh-CN")
            self.assertEqual(config.target_language, "简体中文")
            saved = config_path.read_text(encoding="utf-8")
            self.assertIn('"ui_language": "zh-CN"', saved)
            self.assertIn('"target_language": "简体中文"', saved)

    def test_load_config_falls_back_to_user_config_path_when_portable_directory_is_not_writable(self):
        with TemporaryDirectory() as portable_dir, TemporaryDirectory() as fallback_dir:
            config_path = Path(portable_dir) / "config.json"
            fallback_path = Path(fallback_dir) / "config.json"

            with patch("app.config_store.CONFIG_PATH", config_path), patch(
                "app.config_store.FALLBACK_CONFIG_PATH", fallback_path
            ), patch("app.config_store._directory_is_writable", return_value=False), patch(
                "app.config_store.detect_system_ui_language", return_value="en"
            ):
                config = load_config()

            self.assertEqual(config.ui_language, "en")
            self.assertFalse(config_path.exists())
            self.assertTrue(fallback_path.exists())
            self.assertIn('"ui_language": "en"', fallback_path.read_text(encoding="utf-8"))

    def test_load_config_prefers_existing_fallback_config_when_portable_config_is_missing(self):
        with TemporaryDirectory() as portable_dir, TemporaryDirectory() as fallback_dir:
            config_path = Path(portable_dir) / "config.json"
            fallback_path = Path(fallback_dir) / "config.json"
            fallback_path.write_text('{"target_language":"English","mode":"web_ud","api_key":"fallback-key"}', encoding="utf-8")

            with patch("app.config_store.CONFIG_PATH", config_path), patch("app.config_store.FALLBACK_CONFIG_PATH", fallback_path), patch(
                "app.config_store.detect_system_ui_language", return_value="zh-CN"
            ):
                config = load_config()

            self.assertEqual(config.target_language, "English")
            self.assertEqual(config.active_profile_name, "Default Gemini")
            self.assertEqual(config.api_profiles[0].api_keys, ["fallback-key"])

    def test_load_config_propagates_migration_errors_instead_of_recreating_config(self):
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text('{"target_language": "English"}', encoding="utf-8")

            with patch("app.config_store.CONFIG_PATH", config_path), patch(
                "app.config_store._migrate_legacy_config", side_effect=RuntimeError("migration boom")
            ), patch("app.config_store.show_startup_warning") as mock_warning:
                with self.assertRaisesRegex(RuntimeError, "migration boom"):
                    load_config()

            self.assertFalse(any(config_path.parent.glob("config.broken-*.json")))
            mock_warning.assert_not_called()

    def test_migrate_missing_target_language_follows_resolved_ui_language(self):
        with patch("app.config_store.detect_system_ui_language", return_value="zh-CN"):
            config = _migrate_legacy_config(
                {
                    "ui_language": "zh-TW",
                    "api_profiles": [{"name": "Default Gemini", "provider": "gemini", "api_keys": ["demo-key"]}],
                }
            )

        self.assertEqual(config.ui_language, "zh-TW")
        self.assertEqual(config.target_language, "繁體中文")

    def test_migrate_legacy_prompt_preset_names_to_bilingual_defaults(self):
        config = _migrate_legacy_config(
            {
                "active_prompt_preset_name": "解答",
                "prompt_presets": [
                    {"name": "翻譯", "builtin_id": "translate", "image_prompt": "img-1", "text_prompt": "txt-1"},
                    {"name": "解答", "builtin_id": "answer", "image_prompt": "img-2", "text_prompt": "txt-2"},
                    {"name": "潤色", "builtin_id": "polish", "image_prompt": "img-3", "text_prompt": "txt-3"},
                ],
                "api_profiles": [{"name": "Default Gemini", "provider": "gemini", "api_keys": ["demo-key"]}],
            }
        )

        self.assertEqual(config.active_prompt_preset_name, "解答 (Answer)")
        self.assertEqual([preset.name for preset in config.prompt_presets], ["翻譯 (Translate)", "解答 (Answer)", "潤色 (Polish)", "OCR 原文 (Raw OCR)"])
        self.assertEqual([preset.builtin_id for preset in config.prompt_presets], ["translate", "answer", "polish", "ocr_raw"])
        self.assertIn("Perform OCR", config.prompt_presets[3].image_prompt)
        self.assertIn("Return the provided text exactly as it was given", config.prompt_presets[3].text_prompt)


if __name__ == "__main__":
    unittest.main()
