from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .result_catalog import DISEASES, THRESHOLDS, write_results_csv

logger = logging.getLogger(__name__)

ModelRunner = Callable[[dict[str, object]], dict[str, object]]

_HEATMAP_ALPHA = 0.8
_BLUE_STOPS: tuple[tuple[float, tuple[int, int, int]], ...] = (
    (0.0, (247, 251, 255)),
    (0.35, (222, 235, 247)),
    (0.6, (158, 202, 225)),
    (1.0, (8, 48, 107)),
)


def _clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    """Borne une valeur flottante dans l'intervalle [lower, upper]."""

    return max(lower, min(upper, value))


def _lerp_channel(start: int, end: int, ratio: float) -> int:
    """Interpoler un canal couleur (0..255) entre deux bornes."""

    return int(round(start + (end - start) * ratio))


def _blend_rgb(
    start: tuple[int, int, int], end: tuple[int, int, int], ratio: float
) -> tuple[int, int, int]:
    """Mélange deux couleurs RGB selon un ratio linéaire."""

    return tuple(_lerp_channel(s, e, ratio) for s, e in zip(start, end, strict=True))


def _blues_rgba(value: float, alpha: float = _HEATMAP_ALPHA) -> tuple[int, int, int, int]:
    """Transforme une intensité d'attention en couleur RGBA (palette bleue)."""

    normalized = _clamp(float(value))
    for stop_index, (stop_value, stop_color) in enumerate(_BLUE_STOPS):
        if normalized <= stop_value:
            if stop_index == 0:
                rgb = stop_color
            else:
                prev_value, prev_color = _BLUE_STOPS[stop_index - 1]
                ratio = (
                    0.0
                    if stop_value <= prev_value
                    else (normalized - prev_value) / (stop_value - prev_value)
                )
                rgb = _blend_rgb(prev_color, stop_color, ratio)
            break
    else:
        rgb = _BLUE_STOPS[-1][1]

    return (*rgb, int(round(_clamp(alpha) * 255)))


def _matrix_to_coords(matrix: object) -> list[tuple[int, int]]:
    """Convertit une matrice de sélection en liste de cellules actives.

    Toute valeur strictement positive est considérée comme sélectionnée.
    """

    coords: list[tuple[int, int]] = []
    if not isinstance(matrix, list):
        return coords

    for row_index, row in enumerate(matrix):
        if not isinstance(row, list):
            continue
        for col_index, raw_value in enumerate(row):
            try:
                value = float(raw_value)
            except Exception:
                continue
            if value > 0.0:
                coords.append((row_index, col_index))
    return coords


def _attention_matrix_to_colors(
    matrix: object,
) -> tuple[list[tuple[int, int]], dict[tuple[int, int], tuple[int, int, int, int]]]:
    """Extrait les cellules actives d'une matrice d'attention et leur couleur.

    Les couleurs sont dérivées directement des valeurs d'attention.
    """

    coords: list[tuple[int, int]] = []
    cell_colors: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    if not isinstance(matrix, list):
        return coords, cell_colors

    for row_index, row in enumerate(matrix):
        if not isinstance(row, list):
            continue
        for col_index, raw_value in enumerate(row):
            try:
                value = float(raw_value)
            except Exception:
                continue
            if value <= 0.0:
                continue
            coord = (row_index, col_index)
            coords.append(coord)
            cell_colors[coord] = _blues_rgba(value)
    return coords, cell_colors


def _oct_slices_to_overlay(
    slices: object,
) -> tuple[
    list[list[tuple[int, int]]], list[dict[tuple[int, int], tuple[int, int, int, int]]]
]:
    """Convertit les slices OCT JSON en patches UI ordonnés par index.

    Le format attendu est `slices["<index>"].selection`.
    """

    oct_patches: list[list[tuple[int, int]]] = []
    oct_cell_colors: list[dict[tuple[int, int], tuple[int, int, int, int]]] = []
    if not isinstance(slices, dict):
        return oct_patches, oct_cell_colors

    def sort_key(item: str) -> tuple[int, str]:
        """Clé de tri : indices numériques d'abord (ordre croissant), puis clés non numériques."""
        return (int(item), "") if item.isdigit() else (10**9, item)

    for slice_key in sorted(slices.keys(), key=sort_key):
        slice_data = slices.get(slice_key)
        if not isinstance(slice_data, dict):
            oct_patches.append([])
            oct_cell_colors.append({})
            continue

        coords = _matrix_to_coords(slice_data.get("selection"))
        oct_patches.append(coords)
        oct_cell_colors.append({coord: _blues_rgba(1.0) for coord in coords})

    return oct_patches, oct_cell_colors


@dataclass
class AnalysisResult:
    row: dict
    fundus_patches: list[tuple[int, int]]
    oct_patches: list[list[tuple[int, int]]]
    csv_path: Path
    fundus_cell_colors: dict[tuple[int, int], tuple[int, int, int, int]] | None = None
    oct_cell_colors: list[dict[tuple[int, int], tuple[int, int, int, int]]] | None = (
        None
    )


class AnalysisService:
    """Orchestre l'appel au modèle IA et normalise la sortie pour l'interface.

    Contrat d'intégration du modèle :
    - Entrées transmises au `model_runner` :
            - `eye_id` : identifiant principal de l'examen.
            - `image_id` : alias rétrocompatible de `eye_id`.
            - `modality` : modalité de l'analyse (`CFP`, `OCT` ou `CFP/OCT`).
      - `dataset` : source ou jeu de données.
      - `patient_id` : identifiant du patient.
      - `fundus_path` : chemin du fond d'œil, ou `None`.
      - `oct_images` : liste des coupes OCT chargées.
    - Sorties attendues du `model_runner` :
      - `probabilities` : dictionnaire `{label: score}` pour chaque maladie.
      - `fundus_patches` : liste des cellules à surligner sur le fond d'œil.
      - `oct_patches` : liste de listes de cellules à surligner sur les coupes OCT.
            - ou bien le même payload que les fichiers `output_model/*.json`, avec
                `attention_high` pour le fond d'œil et `slices[*].selection` pour les
                coupes OCT. Les couleurs sont alors dérivées automatiquement.

    Utilisation des sorties :
    - `row` alimente le panneau de résultats via `row_to_panel_data`.
    - `fundus_patches` et `oct_patches` sont réinjectés dans les vues d'overlay.
    - `csv_path` pointe vers le `results.csv` sauvegardé dans le répertoire de travail.
    """

    def __init__(
        self,
        work_dir: Optional[Path] = None,
        model_runner: ModelRunner | None = None,
    ) -> None:
        """Initialise le service avec un répertoire de travail (temporaire par défaut) et le `model_runner` à brancher."""
        if work_dir:
            self.work_dir = Path(work_dir)
        else:
            self.work_dir = Path(tempfile.gettempdir()) / "amd_analyzer"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.model_runner = model_runner
        logger.debug("AnalysisService using work_dir=%s", self.work_dir)

    def run(
        self,
        *,
        image_id: str,
        fundus_path: str | None = None,
        oct_images: list[str] | None = None,
        modality: str = "UNKNOWN",
        dataset: str = "LOCAL",
        patient_id: str = "unknown",
    ) -> AnalysisResult:
        """Exécute le modèle IA et normalise toutes les sorties pour l'UI.

        Cette méthode:
        - valide les entrées minimales,
        - délègue le calcul au `model_runner`,
        - convertit les attentions/sélections en overlays exploitables,
        - écrit un CSV conforme au format client.
        """
        oct_images = list(oct_images or [])
        if not fundus_path and not oct_images:
            raise ValueError("At least one modality is required")

        if self.model_runner is None:
            raise RuntimeError(
                "Aucun modèle IA n'est branché. Fournissez `model_runner` à AnalysisService."
            )

        model_inputs: dict[str, object] = {
            "eye_id": image_id,
            "image_id": image_id,
            "modality": modality,
            "dataset": dataset,
            "patient_id": patient_id,
            "fundus_path": fundus_path,
            "oct_images": list(oct_images),
        }

        model_output = self.model_runner(model_inputs)
        if not isinstance(model_output, dict):
            raise TypeError("Le modèle doit renvoyer un dictionnaire.")

        probabilities = model_output.get("probabilities")
        if not isinstance(probabilities, dict):
            raise ValueError("Le modèle doit renvoyer une clé 'probabilities'.")

        resolved_id = str(model_output.get("eye_id", model_output.get("image_id", image_id)))
        row: dict[str, str | int | float] = {
            # `image_id` est la colonne effectivement écrite dans le CSV client ;
            # `eye_id` est conservé comme alias pour le modèle IA.
            "image_id": resolved_id,
            "eye_id": resolved_id,
            "modality": str(model_output.get("modality", modality)),
            "dataset": str(model_output.get("dataset", dataset)),
            "patient_id": str(model_output.get("patient_id", patient_id)),
        }
        for disease in DISEASES:
            prob = max(0.0, min(1.0, float(probabilities.get(disease, 0.0))))
            row[f"prob_{disease}"] = prob
            row[f"pred_{disease}"] = int(prob >= THRESHOLDS[disease])

        fundus_patches, fundus_cell_colors = _attention_matrix_to_colors(
            model_output.get("attention_high")
        )
        if not fundus_patches:
            fundus_patches = [
                tuple(cell) for cell in model_output.get("fundus_patches", []) or []
            ]
            explicit_fundus_colors = model_output.get("fundus_cell_colors")
            if isinstance(explicit_fundus_colors, dict):
                fundus_cell_colors = explicit_fundus_colors
            elif fundus_patches:
                fundus_cell_colors = {
                    coord: _blues_rgba(1.0) for coord in fundus_patches
                }

        oct_patches, oct_cell_colors = _oct_slices_to_overlay(
            model_output.get("slices")
        )
        if not oct_patches:
            oct_patches = [
                [tuple(cell) for cell in patch]
                for patch in model_output.get("oct_patches", []) or []
            ]
            explicit_oct_colors = model_output.get("oct_cell_colors")
            if isinstance(explicit_oct_colors, list):
                oct_cell_colors = [dict(colors) for colors in explicit_oct_colors]
            elif oct_patches:
                oct_cell_colors = [
                    {coord: _blues_rgba(1.0) for coord in patch}
                    for patch in oct_patches
                ]

        csv_path = write_results_csv(self.work_dir / "results.csv", row)
        logger.info("Analysis complete; results written to %s", csv_path)

        return AnalysisResult(
            row=row,
            fundus_patches=list(fundus_patches),
            oct_patches=[list(p) for p in oct_patches],
            fundus_cell_colors=fundus_cell_colors,
            oct_cell_colors=oct_cell_colors,
            csv_path=csv_path,
        )
