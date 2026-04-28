from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    db_path: Path
    storage_root: Path
    template_root: Path
    style_guide_root: Path
    default_style_guide: str
    openai_api_key: str
    openai_base_url: str
    openai_model: str


def _resolve_path(base_dir: Path, raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return (base_dir / path).resolve()


def get_settings() -> Settings:
    base_dir = Path(__file__).resolve().parent.parent
    db_path = _resolve_path(base_dir, os.getenv("ARCHTECH_DB_PATH", "./data/archtech_v3.db"))
    storage_root = _resolve_path(base_dir, os.getenv("ARCHTECH_STORAGE_ROOT", "./data/storage"))
    template_root = _resolve_path(base_dir, os.getenv("ARCHTECH_TEMPLATE_ROOT", "./templates"))
    style_guide_root = _resolve_path(base_dir, os.getenv("ARCHTECH_STYLE_GUIDE_ROOT", "./style_guides"))
    return Settings(
        base_dir=base_dir,
        db_path=db_path,
        storage_root=storage_root,
        template_root=template_root,
        style_guide_root=style_guide_root,
        default_style_guide=os.getenv("ARCHTECH_DEFAULT_STYLE_GUIDE", "office_default"),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
    )

