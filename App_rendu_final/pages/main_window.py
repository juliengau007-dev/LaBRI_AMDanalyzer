from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths, Qt, Slot
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
)

from .detached_viewer import DetachedViewerWindow
from .home_page import HomePage
from .interface import Interface
from .results_panel import ResultsPanel
from ..components.image_viewer import ImageViewerWidget
from ..core.app_controller import AppController
from ..core.app_model import AppState
from ..core.result_catalog import (
    DISEASES,
    DISEASE_LABELS,
    DEFAULT_THRESHOLDS,
    apply_saved_thresholds,
    filter_panel_data_by_modalities,
    get_thresholds,
    row_to_panel_data,
)
from ..core.image_services import IMAGE_EXTS
from ..styles.colors import C
from ..styles.theme import GLOBAL_QSS

PROJECT_DIR_NAME = "analyse_export"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        """Fenêtre principale : initialise l'état, le contrôleur, l'interface et le menu."""
        super().__init__()
        self.setWindowTitle("Oeil Analyzer")
        self.resize(1100, 700)
        self.setMinimumSize(800, 500)
        self.setStyleSheet(GLOBAL_QSS)

        self._model = AppState()
        self._controller = AppController(self._model)
        apply_saved_thresholds()

        self._build_central()
        self._build_menu()
        self._update_undo_action()

    def _build_central(self):
        """Construit le contenu central : page d'accueil et vue de travail (panneau de résultats + zones de dépôt)."""
        self.stack = QStackedWidget()

        self.home_page = HomePage(self.show_interface, self.open_file)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setStyleSheet(f"""
            QSplitter::handle {{
                background: {C.BORDER};
                width: 1px;
            }}
        """)
        self.splitter.setHandleWidth(1)

        self.results_panel = ResultsPanel()
        self.interface = Interface()

        self.interface.fundus_drop.before_import_hook = (
            self._prepare_import_replacing_results
        )
        self.interface.gallery_drop.before_import_hook = (
            self._prepare_import_replacing_results
        )
        self.interface.fundus_drop.open_viewer_hook = (
            self._open_detached_from_components
        )
        self.interface.gallery_drop.open_viewer_hook = (
            self._open_detached_from_components
        )

        self.interface.fundus_ready_changed.connect(self.results_panel.set_fundus_ready)
        self.interface.gallery_ready_changed.connect(
            self.results_panel.set_gallery_ready
        )
        self.results_panel.run_requested.connect(self.run_analysis)
        self.interface.fundus_drop.about_to_reset.connect(
            self._on_fundus_about_to_reset
        )

        self.splitter.addWidget(self.results_panel)
        self.splitter.addWidget(self.interface)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([380, 620])

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.splitter)
        self.setCentralWidget(self.stack)
        self.stack.setCurrentWidget(self.home_page)

    def _build_menu(self):
        """Construit la barre de menus (Fichier, Édition, Affichage) et leurs actions."""
        file_menu = self.menuBar().addMenu("&Fichier")
        edit_menu = self.menuBar().addMenu("&Édition")
        view_menu = self.menuBar().addMenu("&Affichage")

        def act(label, slot, menu, shortcut=None, sep_after=False):
            """Crée une QAction, la relie au slot et l'ajoute au menu donné."""
            action = QAction(label, self)
            action.triggered.connect(slot)
            if shortcut:
                action.setShortcut(shortcut)
            menu.addAction(action)
            if sep_after:
                menu.addSeparator()
            return action

        act("Nouveau...", self.new_file, file_menu, "Ctrl+N", True)
        act("Ouvrir...", self.open_file, file_menu, "Ctrl+O", True)
        act("Sauvegarder sous...", self.save_file, file_menu, "Ctrl+S", True)
        import_menu = file_menu.addMenu("Importer...")
        act("à partir de CFP", self.import_from_cfp, import_menu, "Ctrl+I")
        act("à partir de OCT", self.import_from_oct, import_menu)
        file_menu.addSeparator()
        preferences_menu = file_menu.addMenu("Préférences")
        act("Thresholds...", self.edit_thresholds, preferences_menu)
        act("Quitter", self.close, file_menu, "Ctrl+Q")

        self._undo_action = act("Annuler", self._undo, edit_menu, "Ctrl+Z")
        act("Supprimer les données importées", self.reset_data, edit_menu)
        act("Visualiser", self._open_detached_viewer, view_menu)
        self._grid_action = QAction("Afficher grille", self, checkable=True)
        self._grid_action.toggled.connect(
            lambda v: ImageViewerWidget.set_group_grid(v, "main")
        )
        view_menu.addAction(self._grid_action)
        self._legend_action = QAction("Afficher légende", self, checkable=True)
        self._legend_action.setChecked(True)
        self._legend_action.toggled.connect(self._set_legend)
        view_menu.addAction(self._legend_action)

    def new_file(self):
        """Crée un nouveau projet après confirmation si des résultats ne sont pas sauvegardés."""
        if not self._confirm_if_unsaved(
            "Nouveau projet",
            "Les résultats en cours ne sont pas sauvegardés et seront perdus. Continuer ?",
        ):
            return

        self._controller.clear_workspace_state()
        self.interface.fundus_drop.reset()
        self.interface.gallery_drop.reset()
        self.results_panel.reset()
        self.show_interface()

    def show_interface(self):
        """Affiche la vue de travail (zones de dépôt + résultats)."""
        self.stack.setCurrentWidget(self.splitter)

    def show_home(self):
        """Affiche la page d'accueil."""
        self.stack.setCurrentWidget(self.home_page)

    @Slot()
    def open_file(self):
        """Ouvre un dossier de projet sauvegardé et restaure images, résultats et patches."""
        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        dirname = QFileDialog.getExistingDirectory(
            self, "Ouvrir un dossier d'analyse", docs
        )
        if not dirname:
            return

        try:
            loaded = self._controller.load_project(Path(dirname))
        except FileNotFoundError as exc:
            QMessageBox.warning(self, "Dossier invalide", str(exc))
            return
        except Exception as exc:
            QMessageBox.critical(
                self, "Erreur", f"Impossible d'ouvrir le dossier : {exc}"
            )
            return

        self.results_panel.show_results(
            filter_panel_data_by_modalities(
                loaded.panel_data,
                has_fundus=bool(loaded.fundus_path),
                has_gallery=bool(loaded.oct_images),
            )
        )
        self.show_interface()

        if loaded.fundus_path:
            self.interface.fundus_drop._set_image(loaded.fundus_path)
            self.interface.fundus_drop.image_changed.emit(loaded.fundus_path)
        else:
            self.interface.fundus_drop.reset()

        if loaded.oct_images:
            self.interface.gallery_drop._show(loaded.oct_images)
        else:
            self.interface.gallery_drop.reset()

        # Les couleurs ne sont pas persistées dans patches.json :
        # on repasse None pour que la couleur par défaut soit appliquée.
        try:
            self.interface.fundus_drop.set_patch_selections(loaded.fundus_patches, None)
        except Exception:
            pass

        try:
            self.interface.gallery_drop.set_patch_selections(loaded.oct_patches, None)
        except Exception:
            pass

        msg = "Dossier chargé : %1"
        self.statusBar().showMessage(msg.replace("%1", str(loaded.project_dir)))

    @Slot()
    def save_file(self):
        """Sauvegarde le projet courant (CSV, images, patches.json) dans le dossier choisi."""
        if not self._controller.can_save_results():
            QMessageBox.information(
                self,
                "Aucun résultat",
                "Lancez l'analyse avant de sauvegarder.",
            )
            return

        fundus_path = self.interface.fundus_drop.image_path
        oct_images = self.interface.gallery_drop.images
        if not fundus_path and not oct_images:
            QMessageBox.warning(
                self,
                "Données incomplètes",
                "Chargez au moins une modalité avant de sauvegarder.",
            )
            return

        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        default_target = str(Path(docs) / PROJECT_DIR_NAME)
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Sauvegarder sous (dossier)",
            default_target,
            "Dossier (*)",
        )
        if not target:
            return

        try:
            self._controller.save_project(
                out_dir=Path(target),
                fundus_path=fundus_path,
                oct_images=list(oct_images),
            )
        except ValueError as exc:
            QMessageBox.information(self, "Aucun résultat", str(exc))
            return
        except Exception as exc:
            QMessageBox.critical(self, "Erreur", f"Échec de la sauvegarde : {exc}")
            return

        msg = "Projet sauvegardé : %1"
        self.statusBar().showMessage(msg.replace("%1", str(Path(target))))

    @Slot()
    def run_analysis(self):
        """Lance l'analyse sur les modalités sélectionnées et affiche résultats + surcouches."""
        use_fundus, use_gallery = self.results_panel.selected_modalities()
        fundus_path = self.interface.fundus_drop.image_path if use_fundus else None
        oct_images = list(self.interface.gallery_drop.images) if use_gallery else []
        if not fundus_path and not oct_images:
            QMessageBox.warning(
                self,
                "Données manquantes",
                "Sélectionnez au moins une modalité avant de lancer l'analyse.",
            )
            return

        try:
            result = self._controller.run_analysis(
                fundus_path=fundus_path,
                oct_images=list(oct_images),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Erreur", f"Échec de l'analyse : {exc}")
            return

        fundus_patches, oct_patches = self._controller.current_patch_selections()

        try:
            self.interface.fundus_drop.set_patch_selections(
                fundus_patches, getattr(result, "fundus_cell_colors", None)
            )
        except Exception:
            pass

        try:
            self.interface.gallery_drop.set_patch_selections(
                oct_patches, getattr(result, "oct_cell_colors", None)
            )
        except Exception:
            pass

        self.results_panel.show_results(
            filter_panel_data_by_modalities(
                row_to_panel_data(result.row),
                has_fundus=bool(fundus_path),
                has_gallery=bool(oct_images),
            )
        )
        msg = "Analyse terminée : %1"
        self.statusBar().showMessage(msg.replace("%1", str(result.csv_path)))

    def reset_data(self):
        """Vide les images et résultats après confirmation si nécessaire."""
        if not self._confirm_if_unsaved(
            "Réinitialiser",
            "Les résultats en cours ne sont pas sauvegardés et seront perdus. Continuer ?",
        ):
            return

        self.interface.reset()
        self.results_panel.reset()
        self._controller.clear_workspace_state()
        self.statusBar().showMessage("Données réinitialisées")

    def _set_legend(self, visible: bool):
        """Affiche/masque la légende et synchronise l'état de l'action de menu."""
        self.results_panel.set_legend_visible(visible)
        if (
            hasattr(self, "_legend_action")
            and self._legend_action.isChecked() != visible
        ):
            self._legend_action.blockSignals(True)
            self._legend_action.setChecked(visible)
            self._legend_action.blockSignals(False)

    def _on_fundus_about_to_reset(self, path: str):
        """Empile le fond d'œil sur le point d'être retiré pour permettre l'annulation."""
        self._controller.push_undo_fundus_reset(path)
        self._update_undo_action()

    def _undo(self):
        """Restaure le dernier fond d'œil retiré (Ctrl+Z)."""
        path = self._controller.pop_undo_fundus_reset()
        if not path:
            return

        restored = self.interface.fundus_drop.restore_image(path)
        if restored:
            self.statusBar().showMessage("Image restaurée (Annuler)")
        self._update_undo_action()

    def _update_undo_action(self):
        """Active/désactive l'action Annuler selon l'état de la pile."""
        if hasattr(self, "_undo_action"):
            self._undo_action.setEnabled(self._controller.can_undo)

    def _confirm_if_unsaved(self, title: str, text: str) -> bool:
        """Affiche une confirmation (Oui/Non) centrée si des résultats non sauvegardés seraient perdus."""
        if not self._controller.should_prompt_unsaved():
            return True

        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle(title)
        msg.setText(text)
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)
        msg.setWindowModality(Qt.WindowModal)
        msg.show()
        QApplication.processEvents()
        try:
            parent_geom = self.geometry()
            box_geom = msg.frameGeometry()
            x = parent_geom.x() + (parent_geom.width() - box_geom.width()) // 2
            y = parent_geom.y() + (parent_geom.height() - box_geom.height()) // 2
            msg.move(max(0, x), max(0, y))
        except Exception:
            pass
        res = msg.exec()
        return res == QMessageBox.Yes

    @Slot()
    def edit_thresholds(self):
        """Ouvre le dialogue d'édition des seuils et applique les nouvelles valeurs."""
        dialog = ThresholdsDialog(get_thresholds(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        thresholds = dialog.values()
        self._controller.apply_thresholds(thresholds)
        self.results_panel.update_thresholds(thresholds)
        self.statusBar().showMessage("Thresholds mis à jour")

    @Slot()
    def _open_detached_viewer(self):
        """Ouvre la fenêtre de visualisation détachée sur le fond d'œil + coupes OCT chargés."""
        fundus = self.interface.fundus_drop.image_path
        if not fundus:
            QMessageBox.information(
                self, "Aucun fond", "Aucun fond d'œil chargé à visualiser."
            )
            return
        payload = self._controller.prepare_detached_viewer(
            fundus_path=fundus,
            fundus_colors=dict(self.interface.fundus_drop.grid_cell_colors),
            oct_images=list(self.interface.gallery_drop.images),
            oct_colors=self.interface.gallery_drop.grid_cell_colors,
        )
        self._show_detached_viewer_payload(
            payload.images, payload.index, payload.image_kinds, payload.cell_colors
        )

    def _open_detached_from_components(
        self,
        images: list[str],
        index: int,
        image_kinds: list[str],
        cell_colors: list[dict],
    ):
        """Ouvre la fenêtre détachée à la demande d'une zone de dépôt (clic droit sur une image)."""
        _ = image_kinds
        _ = cell_colors
        payload = self._controller.prepare_detached_viewer(
            fundus_path=self.interface.fundus_drop.image_path,
            fundus_colors=dict(self.interface.fundus_drop.grid_cell_colors),
            oct_images=list(self.interface.gallery_drop.images),
            oct_colors=self.interface.gallery_drop.grid_cell_colors,
            requested_images=list(images),
            requested_index=index,
        )
        self._show_detached_viewer_payload(
            payload.images,
            payload.index,
            payload.image_kinds,
            payload.cell_colors,
        )

    def _show_detached_viewer_payload(
        self,
        images: list[str],
        index: int,
        image_kinds: list[str],
        cell_colors: list[dict[tuple[int, int], Any]],
    ):
        """Instancie et affiche la fenêtre de visualisation détachée avec les données préparées."""
        win = DetachedViewerWindow(
            images,
            index,
            image_kinds=image_kinds,
            cell_colors=cell_colors,
        )
        win.show()

    @Slot()
    def import_from_cfp(self):
        """Importe un fond d'œil via un dialogue de fichier et recherche le dossier OCT associé."""
        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Importer (à partir de CFP)",
            docs,
            "Images (*.jpg *.jpeg *.png *.gif *.bmp *.webp *.tif *.tiff);;Tous les fichiers (*)",
        )
        if not filename:
            return

        target = Path(filename)
        if target.suffix.lower() not in IMAGE_EXTS:
            QMessageBox.warning(
                self,
                "Type non pris en charge",
                "Sélectionnez une image de fond d'œil.",
            )
            return

        self.show_interface()

        if not self._prepare_import_replacing_results():
            return

        try:
            self.interface.fundus_drop._set_image(str(target))
            self.interface.fundus_drop.image_changed.emit(str(target))
        except Exception:
            pass

        imported = self._controller.import_fundus_image(str(target))
        if imported.oct_dir and imported.oct_images:
            self.interface.gallery_drop._show(imported.oct_images)
            msg = "Import : %1 + OCT trouvé (%2 images)"
            self.statusBar().showMessage(msg.replace("%1", target.name).replace("%2", str(len(imported.oct_images))))
            return

        QMessageBox.critical(
            self,
            "Complément introuvable",
            "Aucune image OCT complémentaire n'a été trouvée automatiquement. Vous pouvez continuer avec le fond d'oeil seul ou ajouter un dossier OCT manuellement.",
        )
        msg = "Import : %1 (aucun OCT trouvé automatiquement)"
        self.statusBar().showMessage(msg.replace("%1", target.name))

    @Slot()
    def import_from_oct(self):
        """Importe un dossier OCT via un dialogue et recherche le fond d'œil associé."""
        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )

        dirname = QFileDialog.getExistingDirectory(self, "Importer (dossier OCT)", docs)
        if not dirname:
            return

        self.show_interface()

        if not self._prepare_import_replacing_results():
            return

        imported_oct = self._controller.import_oct_directory(dirname)
        if not imported_oct.oct_images:
            QMessageBox.critical(
                self,
                "Dossier OCT invalide",
                "Aucune image OCT exploitable n'a été trouvée dans ce dossier.",
            )
            return

        self.interface.gallery_drop._show(imported_oct.oct_images)

        if imported_oct.fundus_path:
            try:
                self.interface.fundus_drop._set_image(imported_oct.fundus_path)
                self.interface.fundus_drop.image_changed.emit(imported_oct.fundus_path)
            except Exception:
                pass
            msg = "Import OCT : %1 (%2 images) + fond d'oeil trouvé"
            self.statusBar().showMessage(msg.replace("%1", Path(dirname).name).replace("%2", str(len(imported_oct.oct_images))))
            return

        QMessageBox.warning(
            self,
            "Fond d'oeil introuvable",
            "Le dossier OCT a été importé, mais le fond d'oeil associé est introuvable. Veuillez déposer le fond d'oeil manuellement.",
        )
        msg = "Import OCT : %1 (%2 images), fond introuvable"
        self.statusBar().showMessage(msg.replace("%1", Path(dirname).name).replace("%2", str(len(imported_oct.oct_images))))

    def _prepare_import_replacing_results(self) -> bool:
        """Avant un import : confirme la perte des résultats courants puis vide l'espace de travail."""
        if not self._controller.has_results():
            return True

        if not self._confirm_if_unsaved(
            "Importer des images",
            "Importer de nouvelles images effacera les résultats actuels. Continuer ?",
        ):
            return False

        self._controller.clear_workspace_state()
        self.results_panel.reset()
        return True

class ThresholdsDialog(QDialog):
    def __init__(self, thresholds: dict[str, float], parent=None):
        """Dialogue modal d'édition des seuils de décision (un spinbox par maladie)."""
        super().__init__(parent)
        self.setWindowTitle("Thresholds")
        self.setModal(True)
        self.setMinimumWidth(420)
        self._defaults = dict(DEFAULT_THRESHOLDS)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        info = QLabel("Régler les seuils utilisés pour les verdicts POS / NEG.")
        info.setWordWrap(True)
        root.addWidget(info)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)

        self._spins: dict[str, QDoubleSpinBox] = {}
        for disease in DISEASES:
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 1.0)
            spin.setSingleStep(0.01)
            spin.setDecimals(2)
            spin.setValue(thresholds.get(disease, 0.5))
            spin.setPrefix(" ")
            spin.setMinimumWidth(110)
            self._spins[disease] = spin
            form.addRow(DISEASE_LABELS.get(disease, disease), spin)

        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._reset_btn = buttons.addButton("Réinitialiser", QDialogButtonBox.ButtonRole.ResetRole)
        self._reset_btn.clicked.connect(self._reset_values)
        root.addWidget(buttons)

    def values(self) -> dict[str, float]:
        """Retourne les seuils saisis, indexés par label de maladie."""
        return {disease: spin.value() for disease, spin in self._spins.items()}

    def _reset_values(self) -> None:
        """Restaure les seuils d'origine (valeurs du CSV) dans les spinbox."""
        for disease, spin in self._spins.items():
            spin.setValue(self._defaults.get(disease, 0.5))
