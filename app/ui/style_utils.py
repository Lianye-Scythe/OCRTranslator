from functools import lru_cache
from importlib import resources

from .theme_tokens import style_tokens


def _render_style_tokens(content: str, *, theme_name: str | None = None) -> str:
    rendered = content
    for key, value in style_tokens(theme_name).items():
        rendered = rendered.replace(f"{{{{{key}}}}}", value)
    return rendered


@lru_cache(maxsize=None)
def _style_sheet_source(filename: str) -> str:
    return resources.files("app.ui.styles").joinpath(filename).read_text(encoding="utf-8")


def preload_style_sheets(*filenames: str) -> None:
    for filename in filenames:
        _style_sheet_source(filename)


@lru_cache(maxsize=None)
def load_style_sheet(filename: str, theme_name: str | None = None) -> str:
    return _render_style_tokens(_style_sheet_source(filename), theme_name=theme_name)
