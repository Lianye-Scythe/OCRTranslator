import json
import shutil
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtWidgets import QApplication

from .app_defaults import (
    DEFAULT_BASE_URL,
    DEFAULT_CAPTURE_HOTKEY,
    DEFAULT_INPUT_HOTKEY,
    DEFAULT_MODEL,
    default_overlay_font_family,
    DEFAULT_SELECTION_HOTKEY,
    DEFAULT_THEME_MODE,
    DEFAULT_UI_LANGUAGE,
    default_target_language_for_ui_language,
    normalize_theme_mode,
)
from .default_prompts import (
    PREVIOUS_TRANSLATION_IMAGE_PROMPT,
    PREVIOUS_TRANSLATION_TEXT_PROMPT,
    canonical_prompt_preset_name,
    canonical_prompt_preset_name_for_builtin,
)
from .i18n import detect_system_ui_language, normalize_ui_language
from .models import ApiProfile, AppConfig, PromptPreset, default_prompt_presets
from .profile_utils import (
    default_base_url_for_provider,
    default_model_for_provider,
    normalize_model_value,
    normalize_provider_name,
    unique_non_empty,
)
from .runtime_paths import CONFIG_PATH, FALLBACK_CONFIG_PATH
from .ui.message_boxes import show_warning_message


def show_startup_warning(message: str):
    created_app = QApplication.instance() is None
    app = QApplication.instance() or QApplication([])
    show_warning_message(None, "OCRTranslator", message)
    if created_app:
        app.quit()


def _default_profile() -> ApiProfile:
    return ApiProfile()


def _default_app_config() -> AppConfig:
    ui_language = detect_system_ui_language()
    default_target_language = default_target_language_for_ui_language(ui_language)
    return AppConfig(
        ui_language=ui_language,
        target_language=default_target_language,
        manual_input_target_language=default_target_language,
        overlay_font_family=default_overlay_font_family(default_target_language),
        theme_mode=DEFAULT_THEME_MODE,
    )


def _default_prompt_preset() -> PromptPreset:
    return default_prompt_presets()[0]


def _config_to_dict(config: AppConfig) -> dict:
    data = asdict(config)
    # Unpinned overlay widths are runtime/session-only; always serialize them as
    # cleared values so they never survive an application restart.
    data["overlay_unpinned_width"] = None
    data["overlay_unpinned_width_source"] = ""
    data["api_profiles"] = [asdict(profile) for profile in config.api_profiles]
    data["prompt_presets"] = [asdict(preset) for preset in config.prompt_presets]
    return data


def _coerce_text(value, default: str) -> str:
    text = str(value).strip() if value is not None else ""
    return text or default


def _coerce_int(value, default: int, *, min_value: int | None = None, max_value: int | None = None) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        result = default
    if min_value is not None:
        result = max(min_value, result)
    if max_value is not None:
        result = min(max_value, result)
    return result


def _coerce_optional_int(value, *, min_value: int | None = None, max_value: int | None = None) -> int | None:
    if value is None:
        return None
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    if min_value is not None:
        result = max(min_value, result)
    if max_value is not None:
        result = min(max_value, result)
    return result


def _coerce_float(value, default: float, *, min_value: float | None = None, max_value: float | None = None) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        result = default
    if min_value is not None:
        result = max(min_value, result)
    if max_value is not None:
        result = min(max_value, result)
    return result


def _coerce_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off", ""}:
        return False
    return default


def _coerce_str_list(value) -> list[str]:
    if value is None:
        raw_values = []
    elif isinstance(value, str):
        raw_values = value.splitlines() if any(sep in value for sep in ("\n", "\r")) else [value]
    elif isinstance(value, (list, tuple, set)):
        raw_values = list(value)
    else:
        raw_values = [value]
    return unique_non_empty(raw_values)


def _normalize_active_profile_name(profiles: list[ApiProfile], active_name: str | None) -> str:
    if not profiles:
        return _default_profile().name
    names = {profile.name for profile in profiles}
    if active_name in names:
        return active_name
    return profiles[0].name


def _normalize_active_prompt_preset_name(presets: list[PromptPreset], active_name: str | None) -> str:
    if not presets:
        return _default_prompt_preset().name
    names = {preset.name for preset in presets}
    active_name = canonical_prompt_preset_name(active_name)
    if active_name in names:
        return active_name
    return presets[0].name


def _dict_to_profile(data: dict) -> ApiProfile:
    source = data if isinstance(data, dict) else {}
    defaults = asdict(_default_profile())
    merged = {**defaults, **source}
    provider = normalize_provider_name(str(merged.get("provider", "gemini")).strip().lower())
    available_models = _coerce_str_list(merged.get("available_models", []))

    model_value = str(merged.get("model", "")).strip()
    normalized_model = normalize_model_value(model_value, provider) if model_value else ""
    normalized_models = unique_non_empty(normalize_model_value(model, provider) for model in available_models)

    if not normalized_model and normalized_models:
        normalized_model = normalized_models[0]
    if not normalized_model:
        normalized_model = default_model_for_provider(provider)
    if normalized_model and normalized_model not in normalized_models:
        normalized_models.append(normalized_model)

    return ApiProfile(
        name=_coerce_text(merged.get("name"), defaults["name"]),
        provider=provider,
        base_url=_coerce_text(merged.get("base_url"), default_base_url_for_provider(provider)),
        api_keys=_coerce_str_list(merged.get("api_keys", [])),
        model=normalized_model,
        available_models=normalized_models,
        retry_count=_coerce_int(merged.get("retry_count"), defaults["retry_count"], min_value=0, max_value=10),
        retry_interval=_coerce_float(merged.get("retry_interval"), defaults["retry_interval"], min_value=0, max_value=60),
        reasoning_effort=_coerce_text(merged.get("reasoning_effort"), "default").lower(),
        use_default_temperature=_coerce_bool(merged.get("use_default_temperature"), True),
    )


def _dict_to_prompt_preset(data: dict) -> PromptPreset:
    source = data if isinstance(data, dict) else {}
    default_map = {preset.builtin_id: preset for preset in default_prompt_presets()}
    builtin_id = str(source.get("builtin_id", "")).strip()
    default_preset = default_map.get(builtin_id, _default_prompt_preset())
    defaults = asdict(default_preset)
    merged = {**defaults, **source}
    if builtin_id == "translate":
        for key, previous in (
            ("image_prompt", PREVIOUS_TRANSLATION_IMAGE_PROMPT),
            ("text_prompt", PREVIOUS_TRANSLATION_TEXT_PROMPT),
        ):
            if _coerce_text(merged.get(key), "").replace("\r\n", "\n") == previous:
                merged[key] = defaults[key]
    return PromptPreset(
        name=canonical_prompt_preset_name_for_builtin(builtin_id, _coerce_text(merged.get("name"), defaults["name"])),
        builtin_id=str(merged.get("builtin_id", builtin_id or defaults.get("builtin_id", ""))).strip(),
        image_prompt=_coerce_text(merged.get("image_prompt"), defaults["image_prompt"]),
        text_prompt=_coerce_text(merged.get("text_prompt"), defaults["text_prompt"]),
    )


def _merge_missing_builtin_prompt_presets(presets: list[PromptPreset]) -> list[PromptPreset]:
    merged = list(presets)
    existing_builtin_ids = {preset.builtin_id for preset in merged if preset.builtin_id}
    for default_preset in default_prompt_presets():
        if default_preset.builtin_id and default_preset.builtin_id not in existing_builtin_ids:
            merged.append(default_preset)
            existing_builtin_ids.add(default_preset.builtin_id)
    return merged


def _migrate_legacy_config(data: dict) -> AppConfig:
    source = data if isinstance(data, dict) else {}

    if "api_profiles" in source:
        profiles_data = source.get("api_profiles", [])
        if not isinstance(profiles_data, list):
            profiles_data = [profiles_data]
        profiles = [_dict_to_profile(item) for item in profiles_data] or [_default_profile()]
    else:
        profiles = [
            _dict_to_profile(
                {
                    "name": "Default Gemini",
                    "provider": "gemini",
                    "base_url": source.get("base_url", DEFAULT_BASE_URL),
                    "api_keys": [source.get("api_key", "")] if source.get("api_key") else [],
                    "model": source.get("model", DEFAULT_MODEL),
                    "available_models": [source.get("model", DEFAULT_MODEL)],
                }
            )
        ]

    if "prompt_presets" in source:
        presets_data = source.get("prompt_presets", [])
        if not isinstance(presets_data, list):
            presets_data = [presets_data]
        prompt_presets = _merge_missing_builtin_prompt_presets([_dict_to_prompt_preset(item) for item in presets_data])
    else:
        prompt_presets = default_prompt_presets()
    if not profiles:
        profiles = [_default_profile()]
    if not prompt_presets:
        prompt_presets = default_prompt_presets()

    ui_language = normalize_ui_language(
        source.get("ui_language"),
        default=detect_system_ui_language() if "ui_language" not in source else DEFAULT_UI_LANGUAGE,
    )
    mode = str(source.get("mode", "book_lr")).strip()
    target_language = _coerce_text(source.get("target_language"), default_target_language_for_ui_language(ui_language))
    manual_input_target_language = _coerce_text(source.get("manual_input_target_language"), target_language)

    return AppConfig(
        target_language=target_language,
        manual_input_target_language=manual_input_target_language,
        mode=mode if mode in {"book_lr", "web_ud"} else "book_lr",
        temperature=_coerce_float(source.get("temperature"), 0.2, min_value=0, max_value=2),
        overlay_width=_coerce_int(source.get("overlay_width"), 440, min_value=240, max_value=1600),
        overlay_height=_coerce_int(source.get("overlay_height"), 520, min_value=220, max_value=1600),
        margin=_coerce_int(source.get("margin"), 18, min_value=8, max_value=120),
        overlay_auto_expand_top_margin=_coerce_int(source.get("overlay_auto_expand_top_margin"), 42, min_value=0, max_value=200),
        overlay_auto_expand_bottom_margin=_coerce_int(source.get("overlay_auto_expand_bottom_margin"), 24, min_value=8, max_value=200),
        toast_duration_seconds=_coerce_float(source.get("toast_duration_seconds"), 1.5, min_value=0, max_value=10),
        stream_responses=_coerce_bool(source.get("stream_responses", True), True),
        render_markdown=_coerce_bool(source.get("render_markdown", False), False),
        overlay_copy_mode="plain" if source.get("overlay_copy_mode") == "plain" else "original",
        debug_logging_enabled=_coerce_bool(source.get("debug_logging_enabled", False), False),
        check_updates_on_startup=_coerce_bool(source.get("check_updates_on_startup", False), False),
        ui_language=ui_language,
        theme_mode=normalize_theme_mode(source.get("theme_mode"), default=DEFAULT_THEME_MODE),
        hotkey=_coerce_text(source.get("hotkey"), DEFAULT_CAPTURE_HOTKEY),
        selection_hotkey=_coerce_text(source.get("selection_hotkey"), DEFAULT_SELECTION_HOTKEY),
        input_hotkey=_coerce_text(source.get("input_hotkey"), DEFAULT_INPUT_HOTKEY),
        overlay_font_family=_coerce_text(source.get("overlay_font_family"), default_overlay_font_family(target_language)),
        overlay_font_size=_coerce_int(source.get("overlay_font_size"), 16, min_value=10, max_value=32),
        overlay_opacity=_coerce_int(source.get("overlay_opacity"), 95, min_value=1, max_value=100),
        overlay_pinned=_coerce_bool(source.get("overlay_pinned", False), False),
        overlay_pinned_x=_coerce_optional_int(source.get("overlay_pinned_x")),
        overlay_pinned_y=_coerce_optional_int(source.get("overlay_pinned_y")),
        overlay_pinned_width=_coerce_optional_int(source.get("overlay_pinned_width"), min_value=240, max_value=1600),
        overlay_pinned_height=_coerce_optional_int(source.get("overlay_pinned_height"), min_value=220, max_value=1600),
        overlay_unpinned_width=None,
        overlay_unpinned_width_source="",
        close_to_tray_on_close=_coerce_bool(source.get("close_to_tray_on_close", False), False),
        active_profile_name=_normalize_active_profile_name(profiles, str(source.get("active_profile_name", "")).strip() or None),
        active_prompt_preset_name=_normalize_active_prompt_preset_name(
            prompt_presets,
            str(source.get("active_prompt_preset_name", "")).strip() or None,
        ),
        api_profiles=profiles,
        prompt_presets=prompt_presets,
    )


def _directory_is_writable(path: Path) -> bool:
    target_dir = Path(path)
    probe_path = target_dir / f".ocrtranslator-write-test-{time.time_ns()}"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        probe_path.write_text("", encoding="utf-8")
    except OSError:
        return False
    finally:
        try:
            if probe_path.exists():
                probe_path.unlink()
        except OSError:
            pass
    return True


def _resolved_config_path() -> Path:
    portable_path = Path(CONFIG_PATH)
    fallback_path = Path(FALLBACK_CONFIG_PATH)
    if portable_path.exists():
        return portable_path
    if fallback_path.exists():
        return fallback_path
    if portable_path == fallback_path:
        return portable_path
    if _directory_is_writable(portable_path.parent):
        return portable_path
    return fallback_path


def _recover_broken_config_file(config_path: Path) -> None:
    backup_path = config_path.with_suffix(f".broken-{time.strftime('%Y%m%d-%H%M%S')}.json")
    try:
        shutil.copy2(config_path, backup_path)
    except Exception:  # noqa: BLE001
        backup_path = None
    message = f"Failed to load {config_path.name}. A fresh config will be created."
    if config_path != Path(CONFIG_PATH):
        message += f" Active path: {config_path.parent}"
    if backup_path:
        message += f" Backup: {backup_path.name}"
    try:
        show_startup_warning(message)
    except Exception:  # noqa: BLE001
        pass


def load_config() -> AppConfig:
    config = _default_app_config()
    config_path = _resolved_config_path()

    if config_path.exists():
        try:
            raw_payload = config_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            _recover_broken_config_file(config_path)
            save_config(config, path=config_path)
            return config

        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            _recover_broken_config_file(config_path)
            save_config(config, path=config_path)
            return config

        return _migrate_legacy_config(payload)

    save_config(config, path=config_path)
    return config


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f"{path.name}.tmp-{time.time_ns()}")
    try:
        temp_path.write_text(content, encoding="utf-8")
        temp_path.replace(path)
    except Exception:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except Exception:  # noqa: BLE001
            pass
        raise


def save_config(config: AppConfig, *, path: Path | None = None) -> None:
    _write_config_payload(Path(path) if path is not None else _resolved_config_path(), _config_to_dict(config))


def save_theme_mode(theme_mode: str) -> None:
    path = _resolved_config_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        payload = _config_to_dict(_default_app_config())
    if not isinstance(payload, dict):
        raise ValueError("Settings file must contain a JSON object.")
    payload["theme_mode"] = normalize_theme_mode(theme_mode)
    _write_config_payload(path, payload)


def _write_config_payload(path: Path, payload: dict) -> None:
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
