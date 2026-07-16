from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QStandardPaths


def _config_path() -> Path:
    """Retourne le chemin du fichier de configuration JSON (créé dans le dossier de config de l'OS)."""
    cfg_dir = Path(
        QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation)
    )
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "oeil_analyzer_settings.json"


def load_settings() -> dict:
    """Charge les paramètres partagés de l'application."""

    cfg = _config_path()
    if not cfg.exists():
        return {}
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(settings: dict) -> None:
    """Enregistre les paramètres partagés de l'application."""

    cfg = _config_path()
    try:
        cfg.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def load_saved_thresholds() -> dict[str, float] | None:
    """Charge les seuils personnalisés sauvegardés, s'il y en a."""

    settings = load_settings()
    raw = settings.get("thresholds")
    if not isinstance(raw, dict):
        return None
    thresholds: dict[str, float] = {}
    for key, value in raw.items():
        try:
            thresholds[str(key)] = float(value)
        except Exception:
            continue
    return thresholds or None


def save_thresholds(thresholds: dict[str, float]) -> None:
    """Enregistre les seuils personnalisés pour le prochain lancement."""

    settings = load_settings()
    settings["thresholds"] = {str(key): float(value) for key, value in thresholds.items()}
    save_settings(settings)


def clear_saved_thresholds() -> None:
    """Supprime les seuils personnalisés pour revenir aux valeurs CSV."""

    settings = load_settings()
    settings.pop("thresholds", None)
    save_settings(settings)