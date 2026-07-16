from __future__ import annotations

from PySide6.QtWidgets import QWidget, QVBoxLayout, QFrame, QLabel, QSplitter
from PySide6.QtCore import Qt, Signal

from ..components.drop_zones import GalleryDropZone, SingleImageDropZone
from ..styles.colors import C
from ..styles.fonts import F


class Interface(QWidget):
    fundus_ready_changed = Signal(bool)
    gallery_ready_changed = Signal(bool)

    def __init__(self, parent=None):
        """Vue « Données » : zones de dépôt du fond d'œil et du dossier OCT."""
        super().__init__(parent)
        self._build()

    def _build(self):
        """Construit l'en-tête et le splitter vertical contenant les deux zones de dépôt."""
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

        section_label = QLabel("DONNÉES")
        section_label.setFont(F.SMALL)
        section_label.setStyleSheet(f"color: {C.CYAN}; letter-spacing: 2px;")

        title = QLabel("Éléments à analyser")
        title.setFont(F.TITLE)
        title.setStyleSheet(f"color: {C.TXT_HI};")

        header_layout.addWidget(section_label)
        header_layout.addWidget(title)
        root.addWidget(header)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setStyleSheet(f"""
            QSplitter::handle {{
                background: {C.BORDER};
                height: 1px;
            }}
        """)

        fundus_w = QWidget()
        fundus_w.setStyleSheet(f"background: {C.BG_DEEP};")
        fundus_layout = QVBoxLayout(fundus_w)
        fundus_layout.setContentsMargins(12, 10, 12, 6)
        fundus_layout.setSpacing(6)

        fundus_title = _SectionLabel("Fond d'œil")
        self.fundus_drop = SingleImageDropZone()
        self.fundus_drop.image_changed.connect(self._on_fundus_changed)

        fundus_layout.addWidget(fundus_title)
        fundus_layout.addWidget(self.fundus_drop, stretch=1)

        gallery_w = QWidget()
        gallery_w.setStyleSheet(f"background: {C.BG_DEEP};")
        gallery_layout = QVBoxLayout(gallery_w)
        gallery_layout.setContentsMargins(12, 6, 12, 10)
        gallery_layout.setSpacing(6)

        gallery_title = _SectionLabel("OCT — 19 coupes")
        self.gallery_drop = GalleryDropZone()
        self.gallery_drop.images_changed.connect(self._on_gallery_changed)

        gallery_layout.addWidget(gallery_title)
        gallery_layout.addWidget(self.gallery_drop, stretch=1)

        splitter.addWidget(fundus_w)
        splitter.addWidget(gallery_w)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        root.addWidget(splitter, stretch=1)

    def _on_fundus_changed(self, path: str):
        """Relaye le chargement/retrait du fond d'œil via `fundus_ready_changed`."""
        self.fundus_ready_changed.emit(bool(path))

    def _on_gallery_changed(self, images: list):
        """Relaye l'état de la galerie : prête seulement si le nombre attendu de coupes est chargé."""
        self.gallery_ready_changed.emit(len(images) == GalleryDropZone.EXPECTED)

    def reset(self):
        """Réinitialise les deux zones de dépôt."""
        self.fundus_drop.reset()
        self.gallery_drop.reset()


class _SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        """Titre de section en majuscules avec soulignement fin."""
        super().__init__(text.upper(), parent)
        self.setFont(F.BADGE)
        self.setStyleSheet(f"""
            color: {C.TXT_MID};
            letter-spacing: 1px;
            padding-bottom: 2px;
            border-bottom: 1px solid {C.BORDER};
        """)
