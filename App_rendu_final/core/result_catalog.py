from __future__ import annotations

"""Catalogue des maladies et helpers CSV de l'application finale.

Ce module centralise les libellés, les seuils et les fonctions de conversion
utilisés par l'interface. Il ne contient plus aucune donnée de démonstration ni
aucun résultat de prédiction exemple.
"""

from collections import defaultdict
from dataclasses import dataclass
import csv
import logging
from pathlib import Path

from .settings_store import clear_saved_thresholds, load_saved_thresholds, save_thresholds

logger = logging.getLogger(__name__)

_THRESHOLDS_CSV_PATH = Path(__file__).resolve().parents[1] / "thresholds.csv"
_DISEASE_NAMES_CSV_PATH = Path(__file__).resolve().parents[1] / "nom_complet_labels.csv"

_FRENCH_LABELS: dict[str, str] = {
    "DSINT": "Rétinopathie diabétique",
    "DSD": "Glaucome",
    "DSIND": "Dégénérescence maculaire",
    "DRET": "Rétinite / atteinte rétinienne",
    "SURFD": "Surface oculaire",
}


def _load_disease_names(csv_path: Path) -> dict[str, str]:
    """Charge le CSV `label -> nom complet` des maladies ; dictionnaire vide si le fichier est absent."""
    if not csv_path.exists():
        return {}

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        names: dict[str, str] = {}
        for row in reader:
            label = (row.get("label") or "").strip()
            name = (row.get("nom complet") or "").strip()
            if label and name:
                names[label] = name
        return names


def _load_threshold_rows(csv_path: Path) -> list[dict[str, str]]:
    """Lit les lignes brutes du CSV des seuils (thresholds.csv)."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _safe_float(value: str | None, default: float) -> float:
    """Convertit une valeur en float avec repli sur une valeur par défaut (et avertissement en log)."""
    try:
        if value is None or str(value).strip() == "":
            return default
        return float(value)
    except Exception:
        logger.warning("Valeur numérique invalide dans thresholds.csv : %r", value)
        return default


_threshold_rows = _load_threshold_rows(_THRESHOLDS_CSV_PATH)
_clean_rows: list[dict[str, str | float]] = []
for row in _threshold_rows:
    label = (row.get("label") or "").strip()
    if not label:
        logger.warning("Ligne ignorée dans thresholds.csv (label vide) : %r", row)
        continue

    best_t = _safe_float(row.get("best_t"), 0.5)
    t_low = _safe_float(row.get("t_low"), max(0.0, best_t - 0.2))
    t_high = _safe_float(row.get("t_high"), min(1.0, best_t + 0.2))

    _clean_rows.append(
        {
            "label": label,
            "best_t": best_t,
            "t_low": t_low,
            "t_high": t_high,
            "modality": (row.get("modality") or "").strip(),
        }
    )

DISEASES: tuple[str, ...] = tuple(str(row["label"]) for row in _clean_rows)
_DISEASE_NAMES = _load_disease_names(_DISEASE_NAMES_CSV_PATH)

DISEASE_LABELS: dict[str, str] = {
    row["label"]: _DISEASE_NAMES.get(
        row["label"], _FRENCH_LABELS.get(row["label"], row["label"])
    )
    for row in _clean_rows
}

DISEASE_METADATA: dict[str, dict[str, str | float]] = {
    row["label"]: {
        "label": DISEASE_LABELS[row["label"]],
        "best_t": float(row["best_t"]),
        "t_low": float(row["t_low"]),
        "t_high": float(row["t_high"]),
        "modality": str(row.get("modality", "")),
    }
    for row in _clean_rows
}

THRESHOLDS: dict[str, float] = {
    disease: float(DISEASE_METADATA[disease]["best_t"]) for disease in DISEASES
}

DEFAULT_THRESHOLDS: dict[str, float] = dict(THRESHOLDS)

CSV_COLUMNS: tuple[str, ...] = ("image_id", "dataset", "patient_id") + tuple(
    column for disease in DISEASES for column in (f"pred_{disease}", f"prob_{disease}")
)


@dataclass(frozen=True)
class PanelData:
    """Structure utilisée par le panneau de résultats."""

    prob: float
    threshold: float
    t_low: float
    t_high: float


def set_thresholds(thresholds: dict[str, float]) -> None:
    """Met à jour les seuils actifs en mémoire."""

    for disease in DISEASES:
        if disease not in thresholds:
            continue
        threshold = max(0.0, min(1.0, float(thresholds[disease])))
        THRESHOLDS[disease] = threshold
        DISEASE_METADATA[disease]["best_t"] = threshold
    save_thresholds(THRESHOLDS)


def reset_thresholds() -> None:
    """Restaure les seuils d'origine définis dans le premier CSV."""

    for disease in DISEASES:
        threshold = DEFAULT_THRESHOLDS[disease]
        THRESHOLDS[disease] = threshold
        DISEASE_METADATA[disease]["best_t"] = threshold
    clear_saved_thresholds()


def get_thresholds() -> dict[str, float]:
    """Retourne une copie des seuils actifs."""

    return {disease: THRESHOLDS[disease] for disease in DISEASES}


def apply_saved_thresholds() -> None:
    """Recharge en mémoire les seuils sauvegardés par l'utilisateur."""

    saved_thresholds = load_saved_thresholds()
    if not saved_thresholds:
        return

    for disease in DISEASES:
        if disease not in saved_thresholds:
            continue
        threshold = max(0.0, min(1.0, float(saved_thresholds[disease])))
        THRESHOLDS[disease] = threshold
        DISEASE_METADATA[disease]["best_t"] = threshold


def _normalize_modalities(modality: str) -> set[str]:
    """Normalise une chaîne de modalités (`CFP/OCT`) en ensemble de tokens majuscules."""
    return {
        token.strip().upper()
        for token in modality.replace(" ", "").split("/")
        if token.strip()
    }


def disease_is_available(disease: str, *, has_fundus: bool, has_gallery: bool) -> bool:
    """Indique si une maladie peut être affichée avec les modalités chargées."""

    modality = str(DISEASE_METADATA.get(disease, {}).get("modality", ""))
    available_modalities = _normalize_modalities(modality)

    if not available_modalities:
        return True
    if has_fundus and "CFP" in available_modalities:
        return True
    if has_gallery and "OCT" in available_modalities:
        return True
    return False


def filter_panel_data_by_modalities(
    data: dict[str, dict[str, float]],
    *,
    has_fundus: bool,
    has_gallery: bool,
) -> dict[str, dict[str, float]]:
    """Filtre les résultats selon les modalités réellement disponibles."""

    return {
        disease: values
        for disease, values in data.items()
        if disease_is_available(disease, has_fundus=has_fundus, has_gallery=has_gallery)
    }


def write_results_csv(csv_path: str | Path, row: dict[str, str | int | float]) -> Path:
    """Écrit un CSV standardisé pour les résultats du modèle."""

    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    normalized: dict[str, str | int | float] = {}
    for column in CSV_COLUMNS:
        normalized[column] = row.get(column, "")

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerow(normalized)

    return path


def csv_rows_to_panel_data(rows: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    """Convertit les lignes CSV en données directement exploitables par l'UI."""

    if not rows:
        return {
            disease: {
                "prob": 0.0,
                "threshold": THRESHOLDS[disease],
                "t_low": float(DISEASE_METADATA[disease]["t_low"]),
                "t_high": float(DISEASE_METADATA[disease]["t_high"]),
            }
            for disease in DISEASES
        }

    buckets: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        for disease in DISEASES:
            key = f"prob_{disease}"
            raw = row.get(key)
            if raw in (None, ""):
                continue
            try:
                value = float(raw)
            except ValueError:
                continue
            buckets[disease].append(max(0.0, min(1.0, value)))

    data: dict[str, dict[str, float]] = {}
    for disease in DISEASES:
        values = buckets.get(disease, [])
        prob = sum(values) / len(values) if values else 0.0
        data[disease] = {
            "prob": prob,
            "threshold": THRESHOLDS[disease],
            "t_low": float(DISEASE_METADATA[disease]["t_low"]),
            "t_high": float(DISEASE_METADATA[disease]["t_high"]),
        }

    return data


def read_results_csv(csv_path: str | Path) -> dict[str, dict[str, float]]:
    """Lit un CSV résultat et prépare le format attendu par le panneau."""

    path = Path(csv_path)
    if not path.exists():
        return csv_rows_to_panel_data([])

    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return csv_rows_to_panel_data(rows)


def read_results_csv_rows(csv_path: str | Path) -> list[dict[str, str]]:
    """Récupère les lignes brutes du CSV de résultats."""

    path = Path(csv_path)
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def rewrite_results_csv(
    csv_path: str | Path,
    rows: list[dict[str, str | int | float]],
    thresholds: dict[str, float] | None = None,
) -> Path:
    """Réécrit les prédictions en appliquant les seuils actifs."""

    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    active_thresholds = thresholds or THRESHOLDS

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()

        for row in rows:
            normalized: dict[str, str | int | float] = {
                "image_id": row.get("image_id", ""),
                "dataset": row.get("dataset", ""),
                "patient_id": row.get("patient_id", ""),
            }
            for disease in DISEASES:
                raw_prob = row.get(f"prob_{disease}", 0.0)
                prob = max(0.0, min(1.0, float(raw_prob)))
                normalized[f"prob_{disease}"] = prob
                normalized[f"pred_{disease}"] = int(prob >= active_thresholds[disease])
            writer.writerow(normalized)

    return path


def row_to_panel_data(row: dict[str, str | int | float]) -> dict[str, dict[str, float]]:
    """Convertit une ligne de résultat unique en données de panneau."""

    out: dict[str, dict[str, float]] = {}
    for disease in DISEASES:
        raw = row.get(f"prob_{disease}", 0.0)
        prob = float(raw)
        out[disease] = {
            "prob": max(0.0, min(1.0, prob)),
            "threshold": THRESHOLDS[disease],
            "t_low": float(DISEASE_METADATA[disease]["t_low"]),
            "t_high": float(DISEASE_METADATA[disease]["t_high"]),
        }
    return out
