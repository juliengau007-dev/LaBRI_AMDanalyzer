from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QScrollArea,
    QSizePolicy,
)
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt, Signal

from ..components.probability_bar import ProbabilityBar
from ..core.result_catalog import DISEASE_LABELS
from ..styles.colors import C
from ..styles.fonts import F


class LegendWidget(QFrame):
    def __init__(self, parent=None):
        """Encart de légende expliquant les couleurs de la barre et les indicateurs."""
        super().__init__(parent)
        self.setStyleSheet(f"""
            QFrame {{
                background: {C.BG_CARD};
                border: 1px solid {C.BORDER};
                border-radius: 8px;
            }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        title = QLabel("LÉGENDE")
        title.setFont(F.SMALL)
        title.setStyleSheet(f"color: {C.CYAN}; letter-spacing: 2px;")
        layout.addWidget(title)

        entries = [
            (C.BAR_G_DARK, "Absence: confiance élevée"),
            (C.BAR_G_MID, "Absence: confiance modérée"),
            (C.BAR_YELLOW, "Incertain"),
            (C.BAR_R_MID, "Présence: confiance modérée"),
            (C.BAR_R_DARK, "Présence: confiance élevée"),
            (C.WHITE, "── ── Seuil de décision"),
            (C.WHITE, "——  Verdict du modèle"),
        ]

        for color, text in entries:
            row = QHBoxLayout()
            row.setSpacing(8)

            swatch = QLabel()
            swatch.setFixedSize(14, 10)
            swatch.setStyleSheet(f"background: {color}; border-radius: 2px;")

            label = QLabel(text)
            label.setFont(F.SMALL)
            label.setStyleSheet(f"color: {C.TXT_MID};")

            row.addWidget(swatch)
            row.addWidget(label)
            row.addStretch()
            layout.addLayout(row)


class DiseaseRow(QWidget):
    def __init__(self, name: str, prob: float, threshold: float, parent=None):
        """Ligne de résultat pour une maladie : nom, verdict POSITIF/NÉGATIF et barre de probabilité."""
        super().__init__(parent)
        self._name = name
        self._prob = prob
        self._threshold = threshold
        is_positive = prob >= threshold
        result_color = C.POS if is_positive else C.NEG
        result_text = "POSITIF" if is_positive else "NÉGATIF"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        self._name_label = QLabel(DISEASE_LABELS.get(name, name))
        self._name_label.setFont(F.LABEL_B)
        self._name_label.setStyleSheet(f"color: {C.TXT_HI};")

        self._result_label = QLabel(result_text)
        self._result_label.setFont(F.BADGE)
        self._result_label.setStyleSheet(f"""
            color: {result_color};
            border: 1px solid {result_color};
            border-radius: 4px;
            padding: 1px 6px;
        """)

        header.addWidget(self._name_label)
        header.addStretch()
        header.addWidget(self._result_label)

        self.bar = ProbabilityBar(prob, threshold)
        layout.addLayout(header)
        layout.addWidget(self.bar)

        self.setStyleSheet(f"""
            DiseaseRow, QWidget {{
                background: {C.BG_CARD};
                border-radius: 8px;
            }}
        """)

    def set_threshold(self, threshold: float):
        """Met à jour le seuil de la ligne et recalcule le verdict affiché."""
        self._threshold = max(0.0, min(1.0, threshold))
        self.bar.threshold = self._threshold
        is_positive = self._prob >= self._threshold
        result_color = C.POS if is_positive else C.NEG
        result_text = "POSITIF" if is_positive else "NÉGATIF"
        self._result_label.setText(result_text)
        self._result_label.setStyleSheet(f"""
            color: {result_color};
            border: 1px solid {result_color};
            border-radius: 4px;
            padding: 1px 6px;
        """)

    @property
    def threshold(self) -> float:
        """Seuil de décision courant de la ligne."""
        return self._threshold


class ResultsPanel(QWidget):
    run_requested = Signal()

    def __init__(self, parent=None):
        """Panneau latéral des résultats : cases des modalités, bouton d'analyse et liste des verdicts."""
        super().__init__(parent)
        self._fundus_available = False
        self._gallery_available = False
        self._fundus_selected = False
        self._gallery_selected = False
        self._legend_visible = True
        self._rows: dict[str, DiseaseRow] = {}
        self._build()

    def _build(self):
        """Construit l'interface : en-tête, cases à cocher des modalités, bouton LANCER et zone défilante."""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setStyleSheet(f"""
            QFrame {{
                background: {C.BG_PANEL};
            }}
        """)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(16, 14, 16, 14)
        header_layout.setSpacing(4)

        section_label = QLabel("RÉSULTATS")
        section_label.setFont(F.SMALL)
        section_label.setStyleSheet(f"color: {C.CYAN}; letter-spacing: 2px;")

        title = QLabel("Analyse ophtalmique")
        title.setFont(F.TITLE)
        title.setStyleSheet(f"color: {C.TXT_HI};")

        header_layout.addWidget(section_label)
        header_layout.addWidget(title)
        root.addWidget(header)

        check_frame = QFrame()
        check_frame.setStyleSheet(f"""
            background: {C.BG_PANEL};
            border-top: 1px solid {C.BORDER};
        """)
        check_layout = QVBoxLayout(check_frame)
        check_layout.setContentsMargins(16, 10, 16, 10)
        check_layout.setSpacing(5)
        self._chk_fundus = _CheckItem("Fond d'œil")
        self._chk_gallery = _CheckItem("OCT (19 coupes)")
        self._chk_fundus.changed.connect(self.set_fundus_selected)
        self._chk_gallery.changed.connect(self.set_gallery_selected)
        check_layout.addWidget(self._chk_fundus)
        check_layout.addWidget(self._chk_gallery)
        root.addWidget(check_frame)

        run_frame = QFrame()
        run_frame.setStyleSheet(
            f"background: {C.BG_PANEL}; border-bottom: 1px solid {C.BORDER};"
        )
        run_layout = QHBoxLayout(run_frame)
        run_layout.setContentsMargins(16, 12, 16, 12)
        self.run_btn = RunButton()
        self.run_btn.clicked.connect(self._on_run)
        run_layout.addWidget(self.run_btn)
        root.addWidget(run_frame)

        self._results_scroll = QScrollArea()
        self._results_scroll.setWidgetResizable(True)
        self._results_scroll.setFrameShape(QFrame.NoFrame)
        self._results_scroll.setStyleSheet(
            f"QScrollArea {{ background: {C.BG_DEEP}; border: none; }}"
        )

        self._results_container = QWidget()
        self._results_container.setStyleSheet(f"background: {C.BG_DEEP};")
        self._results_layout = QVBoxLayout(self._results_container)
        self._results_layout.setContentsMargins(12, 12, 12, 12)
        self._results_layout.setSpacing(8)

        self._legend = LegendWidget()
        self._results_layout.addWidget(_Placeholder())
        self._results_layout.addStretch()
        self._results_layout.addWidget(self._legend)

        self._results_scroll.setWidget(self._results_container)
        root.addWidget(self._results_scroll, stretch=1)

    def set_fundus_ready(self, ready: bool):
        """Signale que le fond d'œil est chargé (ou non) et met à jour la case et le bouton."""
        self._fundus_available = ready
        self._fundus_selected = ready
        self._chk_fundus.set_ready(ready, available=ready)
        self._update_run_btn()

    def set_gallery_ready(self, ready: bool):
        """Signale que la galerie OCT est complète (ou non) et met à jour la case et le bouton."""
        self._gallery_available = ready
        self._gallery_selected = ready
        self._chk_gallery.set_ready(ready, available=ready)
        self._update_run_btn()

    def show_results(self, data: dict[str, dict]):
        """Affiche une ligne de résultat par maladie à partir des données du panneau."""
        self._clear_results()
        self._rows = {}
        for name, values in data.items():
            row = DiseaseRow(name, values["prob"], values["threshold"])
            self._rows[name] = row
            self._results_layout.insertWidget(
                self._results_layout.count() - 2,
                row,
            )

    def update_thresholds(self, thresholds: dict[str, float]):
        """Répercute de nouveaux seuils sur les lignes de résultats affichées."""
        for disease, row in self._rows.items():
            if disease in thresholds:
                row.set_threshold(thresholds[disease])

    def set_legend_visible(self, visible: bool):
        """Affiche ou masque la légende."""
        self._legend_visible = visible
        self._legend.setVisible(visible)

    def reset(self):
        """Réinitialise le panneau : cases décochées, résultats effacés, message d'attente affiché."""
        self._fundus_available = False
        self._gallery_available = False
        self._fundus_selected = False
        self._gallery_selected = False
        self._chk_fundus.set_ready(False, available=False)
        self._chk_gallery.set_ready(False, available=False)
        self._update_run_btn()
        self._clear_results()
        self._rows = {}
        self._results_layout.insertWidget(0, _Placeholder())

    def _update_run_btn(self):
        """Active le bouton LANCER si au moins une modalité est sélectionnée."""
        self.run_btn.setEnabled(self._fundus_selected or self._gallery_selected)

    def selected_modalities(self) -> tuple[bool, bool]:
        """Retourne (fond d'œil sélectionné, galerie OCT sélectionnée)."""
        return self._fundus_selected, self._gallery_selected

    def set_fundus_selected(self, selected: bool):
        """Coche/décoche la modalité fond d'œil si elle est disponible."""
        if not self._fundus_available:
            return
        self._fundus_selected = selected
        self._chk_fundus.set_ready(selected, available=True)
        self._update_run_btn()

    def set_gallery_selected(self, selected: bool):
        """Coche/décoche la modalité OCT si elle est disponible."""
        if not self._gallery_available:
            return
        self._gallery_selected = selected
        self._chk_gallery.set_ready(selected, available=True)
        self._update_run_btn()

    def _on_run(self):
        """Relaye le clic sur LANCER via le signal `run_requested`."""
        self.run_requested.emit()

    def _clear_results(self):
        """Supprime toutes les lignes de résultats (conserve la légende et l'espaceur)."""
        while self._results_layout.count() > 2:
            item = self._results_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()


class RunButton(QPushButton):
    def __init__(self, parent=None):
        """Bouton principal « LANCER L'ANALYSE » avec styles activé/désactivé."""
        super().__init__("▶  LANCER L'ANALYSE", parent)
        self.setFont(QFont("Courier New", 10, QFont.Bold))
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._refresh_style()

    def setEnabled(self, enabled: bool):
        """Active/désactive le bouton et rafraîchit son style."""
        super().setEnabled(enabled)
        self._refresh_style()

    def _refresh_style(self):
        """Applique le style dégradé (activé) ou grisé (désactivé)."""
        if self.isEnabled():
            self.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                        stop:0 {C.CYAN_DIM}, stop:1 #1f5c57);
                    color: {C.BG_DEEP};
                    border: none;
                    border-radius: 7px;
                    font-weight: 700;
                    letter-spacing: 1px;
                }}
                QPushButton:hover {{
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                        stop:0 {C.CYAN}, stop:1 {C.CYAN_DIM});
                }}
                QPushButton:pressed {{ background: {C.CYAN_DIM}; }}
            """)
        else:
            self.setStyleSheet(f"""
                QPushButton {{
                    background: {C.BG_CARD};
                    color: {C.TXT_LO};
                    border: 1px solid {C.BORDER};
                    border-radius: 7px;
                    letter-spacing: 1px;
                }}
            """)


class _CheckItem(QWidget):
    changed = Signal(bool)

    def __init__(self, label: str, parent=None):
        """Case à cocher stylisée (pastille colorée + libellé) pour une modalité."""
        super().__init__(parent)
        self._available = False
        self._selected = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._dot = QPushButton()
        self._dot.setFixedSize(14, 14)
        self._dot.setFlat(True)
        self._dot.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dot.clicked.connect(self._toggle)
        self._lbl = QLabel(label)
        self._lbl.setFont(F.LABEL)
        layout.addWidget(self._dot)
        layout.addWidget(self._lbl)
        layout.addStretch()
        self.set_ready(False, available=False)

    def _toggle(self):
        """Inverse la sélection au clic si la modalité est disponible, puis émet `changed`."""
        if not self._available:
            return
        self.set_ready(not self._selected, available=True)
        self.changed.emit(self._selected)

    def set_ready(self, ok: bool, *, available: bool | None = None):
        """Met à jour l'état (disponible/sélectionné) et la couleur de la pastille."""
        if available is not None:
            self._available = available
        if not self._available:
            self._selected = False
        else:
            self._selected = ok

        if not self._available:
            color = "#000000"
            label_color = C.TXT_LO
        elif self._selected:
            color = C.NEG
            label_color = C.TXT_MID
        else:
            color = C.YELLOW
            label_color = C.TXT_LO

        self._dot.setEnabled(self._available)
        self._dot.setStyleSheet(f"""
            QPushButton {{
                background: {color};
                border: none;
                border-radius: 7px;
            }}
            QPushButton:disabled {{
                background: {color};
            }}
        """)
        self._lbl.setStyleSheet(f"color: {label_color};")


class _Placeholder(QLabel):
    def __init__(self, parent=None):
        """Message d'attente affiché tant qu'aucune analyse n'a été lancée."""
        super().__init__(
            "En attente des données…\n\n"
            "Déposez le fond d'œil\n"
            "et le dossier OCT,\n"
            "puis lancez l'analyse.",
            parent,
        )
        self.setAlignment(Qt.AlignCenter)
        self.setFont(F.LABEL)
        self.setStyleSheet(f"color: {C.TXT_LO};")
        self.setMinimumHeight(120)
