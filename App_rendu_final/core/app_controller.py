from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .analysis_service import AnalysisResult, AnalysisService
from .app_model import AppState
from .result_catalog import read_results_csv, read_results_csv_rows, rewrite_results_csv, set_thresholds
from .image_services import (
    IMAGE_EXTS,
    filter_oct_images,
    find_matching_cfp_for_oct_folder,
    find_matching_oct_folder_for_cfp,
    resolve_images_from_path,
)

RESULTS_FILE_NAME = "results.csv"


@dataclass
class ProjectLoadData:
    project_dir: Path
    panel_data: dict[str, dict]
    fundus_path: str | None
    oct_images: list[str]
    fundus_patches: list[tuple[int, int]]
    oct_patches: list[list[tuple[int, int]]]


@dataclass
class ImportImageData:
    fundus_path: str
    oct_dir: str | None
    oct_images: list[str]


@dataclass
class ImportOctData:
    oct_dir: str
    oct_images: list[str]
    fundus_path: str | None


@dataclass
class DetachedViewerData:
    images: list[str]
    index: int
    image_kinds: list[str]
    cell_colors: list[dict[tuple[int, int], Any]]


class AppController:
    """Contrôleur métier qui orchestre les cas d'usage sans dépendre directement de Qt."""

    def __init__(
        self, state: AppState, analysis_service: AnalysisService | None = None
    ):
        """Initialise le contrôleur avec l'état applicatif et le service d'analyse (créé par défaut si absent)."""
        self.state = state
        self.analysis_service = analysis_service or AnalysisService()

    def clear_workspace_state(self) -> None:
        """Efface tous les résultats de l'espace de travail courant."""
        self.state.clear_results()

    def run_analysis(
        self, *, fundus_path: str, oct_images: list[str]
    ) -> AnalysisResult:
        """Lance une analyse via AnalysisService puis mémorise les résultats (patches, CSV) dans l'état."""
        image_name = self._resolve_primary_image_id(
            fundus_path=fundus_path, oct_images=oct_images
        )
        patient_id, dataset = self._parse_image_metadata(image_name)
        result = self.analysis_service.run(
            image_id=image_name,
            fundus_path=fundus_path,
            oct_images=list(oct_images),
            dataset=dataset,
            patient_id=patient_id,
        )

        self.state.last_fundus_patch_selection = list(result.fundus_patches)
        self.state.last_oct_patch_selections = [list(p) for p in result.oct_patches]
        self.state.last_results_csv_path = result.csv_path
        self.state.last_results_rows = [result.row]
        return result

    def _resolve_primary_image_id(
        self, *, fundus_path: str | None, oct_images: list[str]
    ) -> str:
        """Détermine l'identifiant principal de l'examen à partir du fond d'œil, sinon de la première coupe OCT."""
        if fundus_path:
            return Path(fundus_path).stem

        if oct_images:
            return Path(oct_images[0]).stem

        raise ValueError("At least one modality is required")

    def _parse_image_metadata(self, image_name: str) -> tuple[str, str]:
        """Extrait (patient_id, dataset) du nom d'image au format `patient-dataset-...` ; valeurs par défaut sinon."""
        parts = [part for part in image_name.split("-") if part]
        if len(parts) >= 2:
            return parts[0], parts[1]
        if parts:
            return parts[0], "LOCAL"
        return image_name, "LOCAL"

    def load_project(self, project_dir: Path) -> ProjectLoadData:
        """Charge un projet sauvegardé : CSV de résultats, images (fond d'œil + OCT) et patches.json."""
        results_csv = project_dir / RESULTS_FILE_NAME
        image_dir = project_dir / "image"
        oct_dir = image_dir / "oct"

        if not results_csv.exists():
            raise FileNotFoundError(
                f"Le fichier {RESULTS_FILE_NAME} est introuvable dans ce dossier."
            )

        panel_data = read_results_csv(results_csv)
        self.state.last_results_csv_path = results_csv
        self.state.last_results_rows = read_results_csv_rows(results_csv)

        fundus_path = self._find_first_image(image_dir, exclude_dir=oct_dir)
        oct_images = [str(p) for p in self._collect_images(oct_dir)]

        fundus_patches: list[tuple[int, int]] = []
        oct_patches: list[list[tuple[int, int]]] = []
        patches_file = project_dir / "patches.json"
        if patches_file.exists():
            with open(patches_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            fundus_patches = [tuple(p) for p in data.get("fundus", [])]
            oct_patches = [[tuple(c) for c in lst] for lst in data.get("oct", [])]

        self.state.last_fundus_patch_selection = list(fundus_patches)
        self.state.last_oct_patch_selections = [list(lst) for lst in oct_patches]

        return ProjectLoadData(
            project_dir=project_dir,
            panel_data=panel_data,
            fundus_path=str(fundus_path) if fundus_path else None,
            oct_images=oct_images,
            fundus_patches=fundus_patches,
            oct_patches=oct_patches,
        )

    def save_project(
        self, *, out_dir: Path, fundus_path: str, oct_images: list[str]
    ) -> None:
        """Sauvegarde le projet courant : copie le CSV, les images et écrit patches.json dans `out_dir`."""
        if (
            not self.state.last_results_csv_path
            or not Path(self.state.last_results_csv_path).exists()
        ):
            raise ValueError("Lancez l'analyse avant de sauvegarder.")

        out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.state.last_results_csv_path, out_dir / RESULTS_FILE_NAME)

        image_dir = out_dir / "image"
        oct_dir = image_dir / "oct"
        image_dir.mkdir(parents=True, exist_ok=True)
        oct_dir.mkdir(parents=True, exist_ok=True)

        fundus_src = Path(fundus_path)
        if fundus_src.exists():
            shutil.copy2(fundus_src, image_dir / fundus_src.name)

        for img in oct_images:
            src = Path(img)
            if src.exists():
                shutil.copy2(src, oct_dir / src.name)

        patches = {
            "fundus": [list(p) for p in self.state.last_fundus_patch_selection],
            "oct": [
                [list(c) for c in lst] for lst in self.state.last_oct_patch_selections
            ],
        }
        with open(out_dir / "patches.json", "w", encoding="utf-8") as fh:
            json.dump(patches, fh, ensure_ascii=False, indent=2)

    def apply_thresholds(self, thresholds: dict[str, float]) -> None:
        """Applique de nouveaux seuils de décision et réécrit le CSV de résultats si un projet est chargé."""
        set_thresholds(thresholds)
        if self.state.last_results_csv_path and self.state.last_results_rows:
            rewrite_results_csv(
                self.state.last_results_csv_path,
                self.state.last_results_rows,
                thresholds,
            )

    def import_fundus_image(self, fundus_path: str) -> ImportImageData:
        """Importe un fond d'œil et recherche automatiquement le dossier OCT associé."""
        oct_dir, oct_images = find_matching_oct_folder_for_cfp(fundus_path)
        return ImportImageData(
            fundus_path=fundus_path,
            oct_dir=oct_dir,
            oct_images=oct_images,
        )

    def import_oct_directory(self, directory: str) -> ImportOctData:
        """Importe un dossier OCT et recherche automatiquement le fond d'œil associé."""
        oct_images = filter_oct_images(resolve_images_from_path(directory))
        fundus_path, _ = find_matching_cfp_for_oct_folder(directory)
        return ImportOctData(
            oct_dir=directory,
            oct_images=oct_images,
            fundus_path=fundus_path,
        )

    def import_gallery_from_dir(self, directory: str) -> list[str]:
        """Retourne la liste des images OCT exploitables d'un dossier."""
        return filter_oct_images(resolve_images_from_path(directory))

    def has_results(self) -> bool:
        """Indique si des résultats d'analyse existent dans l'état courant."""
        return self.state.has_results

    def can_save_results(self) -> bool:
        """Indique si les résultats courants sont sauvegardables (CSV présent sur disque)."""
        return bool(self.state.last_results_csv_path and self.state.has_saved_results)

    def current_patch_selections(
        self,
    ) -> tuple[list[tuple[int, int]], list[list[tuple[int, int]]]]:
        """Retourne des copies des sélections de patches (fond d'œil, coupes OCT) mémorisées."""
        return (
            list(self.state.last_fundus_patch_selection),
            [list(x) for x in self.state.last_oct_patch_selections],
        )

    def push_undo_fundus_reset(self, path: str) -> None:
        """Empile le chemin du fond d'œil retiré pour permettre l'annulation (Ctrl+Z)."""
        if path:
            self.state.undo_fundus_reset_stack.append(path)

    def pop_undo_fundus_reset(self) -> str | None:
        """Dépile et retourne le dernier fond d'œil retiré, ou None si la pile est vide."""
        if not self.state.undo_fundus_reset_stack:
            return None
        return self.state.undo_fundus_reset_stack.pop()

    @property
    def can_undo(self) -> bool:
        """Indique si une annulation de suppression de fond d'œil est possible."""
        return bool(self.state.undo_fundus_reset_stack)

    def should_prompt_unsaved(self) -> bool:
        """Indique s'il faut avertir l'utilisateur de résultats non sauvegardés avant une action destructive."""
        return self.state.has_results and not self.state.has_saved_results

    def prepare_detached_viewer(
        self,
        *,
        fundus_path: str | None,
        fundus_colors: dict[tuple[int, int], Any],
        oct_images: list[str],
        oct_colors: dict[int, dict[tuple[int, int], Any]],
        requested_images: list[str] | None = None,
        requested_index: int = 0,
    ) -> DetachedViewerData:
        """Prépare les données (images, index, types, couleurs) pour la fenêtre de visualisation détachée."""
        if requested_images:
            images = list(requested_images)
            index = requested_index
        elif fundus_path:
            images = [fundus_path] + list(oct_images)
            index = 0
        else:
            images = list(oct_images)
            index = min(requested_index, max(0, len(images) - 1)) if images else 0

        if fundus_path and images and images[0] == fundus_path:
            image_kinds = ["fundus"] + ["oct"] * max(0, len(images) - 1)
            cell_colors = [dict(fundus_colors)]
            for i in range(len(images) - 1):
                cell_colors.append(dict(oct_colors.get(i, {})))
        else:
            image_kinds = ["oct"] * len(images)
            cell_colors = [dict(oct_colors.get(i, {})) for i in range(len(images))]

        index = max(0, min(index, len(images) - 1)) if images else 0
        return DetachedViewerData(
            images=images,
            index=index,
            image_kinds=image_kinds,
            cell_colors=cell_colors,
        )

    def _collect_images(self, folder: Path) -> list[Path]:
        """Collecte récursivement les images OCT exploitables d'un dossier."""
        if not folder.exists() or not folder.is_dir():
            return []
        filtered = filter_oct_images(
            [
                str(p)
                for p in folder.rglob("*")
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS
            ]
        )
        return [Path(p) for p in filtered]

    def _find_first_image(
        self, folder: Path, exclude_dir: Path | None = None
    ) -> Path | None:
        """Retourne la première image d'un dossier (tri alphabétique), en excluant éventuellement un sous-dossier."""
        if not folder.exists() or not folder.is_dir():
            return None

        excluded_root: Path | None = None
        if exclude_dir:
            try:
                excluded_root = exclude_dir.resolve()
            except FileNotFoundError:
                excluded_root = None

        for p in sorted(folder.rglob("*")):
            if not (p.is_file() and p.suffix.lower() in IMAGE_EXTS):
                continue
            if excluded_root:
                try:
                    if excluded_root in p.resolve().parents:
                        continue
                except FileNotFoundError:
                    pass
            return p
        return None
