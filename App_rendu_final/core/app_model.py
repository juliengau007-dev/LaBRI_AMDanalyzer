from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AppState:
    """Modèle central de l'état métier, indépendant des widgets Qt."""

    last_results_csv_path: Path | None = None
    last_results_rows: list[dict[str, Any]] = field(default_factory=list)
    last_fundus_patch_selection: list[tuple[int, int]] = field(default_factory=list)
    last_fundus_patch_colors: dict[tuple[int, int], tuple[int, int, int, int]] = field(
        default_factory=dict
    )
    last_oct_patch_selections: list[list[tuple[int, int]]] = field(default_factory=list)
    last_oct_patch_colors: list[dict[tuple[int, int], tuple[int, int, int, int]]] = (
        field(default_factory=list)
    )
    undo_fundus_reset_stack: list[str] = field(default_factory=list)

    def clear_results(self) -> None:
        """Réinitialise tous les résultats d'analyse (CSV, lignes, patches et couleurs)."""
        self.last_results_csv_path = None
        self.last_results_rows = []
        self.last_fundus_patch_selection = []
        self.last_fundus_patch_colors = {}
        self.last_oct_patch_selections = []
        self.last_oct_patch_colors = []

    def clear_all(self) -> None:
        """Réinitialise les résultats ainsi que la pile d'annulation."""
        self.clear_results()
        self.undo_fundus_reset_stack = []

    @property
    def has_results(self) -> bool:
        """Indique si au moins une ligne de résultat est en mémoire."""
        return bool(self.last_results_rows)

    @property
    def has_saved_results(self) -> bool:
        """Indique si le CSV de résultats existe réellement sur le disque."""
        return bool(
            self.last_results_csv_path and Path(self.last_results_csv_path).exists()
        )
