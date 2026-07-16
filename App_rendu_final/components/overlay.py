from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QBrush, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem

ResizeMode = Literal["stretch", "fundus_canvas"]


@dataclass(frozen=True)
class OverlayGrid:
    """Description logique de la grille et de son canevas de prétraitement.

    La grille est définie dans l'espace du modèle, pas dans l'espace de
    l'image affichée. Le calculateur de projection la remappe vers l'image
    d'origine tout en conservant la vraie transformation de prétraitement.
    """

    rows: int
    cols: int
    cell_w: float
    cell_h: float
    target_w: int
    target_h: int
    resize_mode: ResizeMode = "stretch"
    name: str = ""

    @property
    def logical_w(self) -> float:
        """Largeur logique de la grille (colonnes × largeur de cellule)."""
        return self.cols * self.cell_w

    @property
    def logical_h(self) -> float:
        """Hauteur logique de la grille (lignes × hauteur de cellule)."""
        return self.rows * self.cell_h

    @classmethod
    def fundus(cls) -> "OverlayGrid":
        """Grille 12×12 du fond d'œil (canevas de prétraitement 1536×1536, mode `fundus_canvas`)."""
        return cls(
            rows=12,
            cols=12,
            cell_w=128.0,
            cell_h=128.0,
            target_w=1536,
            target_h=1536,
            resize_mode="fundus_canvas",
            name="fundus",
        )

    @classmethod
    def oct(cls) -> "OverlayGrid":
        """Grille 4×4 des coupes OCT (canevas 512×512, mode `stretch`)."""
        return cls(
            rows=4,
            cols=4,
            cell_w=128.0,
            cell_h=128.0,
            target_w=512,
            target_h=512,
            resize_mode="stretch",
            name="oct",
        )


@dataclass(frozen=True)
class GridProjection:
    """Projection d'une grille dans les coordonnées de la scène."""

    grid: OverlayGrid
    image_w: int
    image_h: int
    scene_rect: QRectF
    image_rect: QRectF
    x_positions: tuple[float, ...]
    y_positions: tuple[float, ...]
    mask_rects: tuple[QRectF, ...] = field(default_factory=tuple)
    cell_rects: tuple[tuple[QRectF, ...], ...] = field(default_factory=tuple)


class GridProjectionCalculator:
    """Calcule la projection de la grille du modèle vers la scène.

    La transformation est découpée en deux étapes :
    1. grille logique -> canevas de prétraitement
    2. canevas de prétraitement -> mise en scène

    Ce découpage garde l'implémentation cohérente et extensible.
    """

    def project(self, grid: OverlayGrid, image_w: int, image_h: int) -> GridProjection:
        """Projette la grille logique du modèle dans les coordonnées de la scène pour une image donnée."""
        if image_w <= 0 or image_h <= 0:
            empty_rect = QRectF()
            return GridProjection(
                grid=grid,
                image_w=image_w,
                image_h=image_h,
                scene_rect=empty_rect,
                image_rect=empty_rect,
                x_positions=tuple(),
                y_positions=tuple(),
            )

        logical_w = max(1.0, grid.logical_w)
        logical_h = max(1.0, grid.logical_h)
        scale_x = grid.target_w / logical_w
        scale_y = grid.target_h / logical_h

        canvas_x = [index * grid.cell_w * scale_x for index in range(grid.cols + 1)]
        canvas_y = [index * grid.cell_h * scale_y for index in range(grid.rows + 1)]

        if grid.resize_mode == "stretch":
            scene_rect = QRectF(0.0, 0.0, float(image_w), float(image_h))
            image_rect = QRectF(0.0, 0.0, float(image_w), float(image_h))
            x_positions = tuple(
                position * image_w / grid.target_w for position in canvas_x
            )
            y_positions = tuple(
                position * image_h / grid.target_h for position in canvas_y
            )
            mask_rects: tuple[QRectF, ...] = tuple()
        elif grid.resize_mode == "fundus_canvas":
            scene_rect = QRectF(0.0, 0.0, float(grid.target_w), float(grid.target_h))
            image_x = (float(grid.target_w) - float(image_w)) / 2.0
            image_y = float(grid.target_h) - float(image_h)
            image_rect = QRectF(image_x, image_y, float(image_w), float(image_h))

            x_positions = tuple(float(position) for position in canvas_x)
            y_positions = tuple(float(position) for position in canvas_y)

            mask_rects_list: list[QRectF] = []
            visible_left = max(scene_rect.left(), image_rect.left())
            visible_right = min(scene_rect.right(), image_rect.right())

            if image_rect.left() > scene_rect.left():
                mask_rects_list.append(
                    QRectF(
                        scene_rect.left(),
                        scene_rect.top(),
                        image_rect.left() - scene_rect.left(),
                        scene_rect.height(),
                    )
                )
            if image_rect.right() < scene_rect.right():
                mask_rects_list.append(
                    QRectF(
                        image_rect.right(),
                        scene_rect.top(),
                        scene_rect.right() - image_rect.right(),
                        scene_rect.height(),
                    )
                )
            if image_rect.top() > scene_rect.top() and visible_right > visible_left:
                mask_rects_list.append(
                    QRectF(
                        visible_left,
                        scene_rect.top(),
                        visible_right - visible_left,
                        image_rect.top() - scene_rect.top(),
                    )
                )
            if (
                image_rect.bottom() < scene_rect.bottom()
                and visible_right > visible_left
            ):
                mask_rects_list.append(
                    QRectF(
                        visible_left,
                        image_rect.bottom(),
                        visible_right - visible_left,
                        scene_rect.bottom() - image_rect.bottom(),
                    )
                )

            crop_strip = 20.0
            if image_rect.left() < scene_rect.left():
                mask_rects_list.append(
                    QRectF(
                        scene_rect.left(),
                        scene_rect.top(),
                        crop_strip,
                        scene_rect.height(),
                    )
                )
            if image_rect.right() > scene_rect.right():
                mask_rects_list.append(
                    QRectF(
                        scene_rect.right() - crop_strip,
                        scene_rect.top(),
                        crop_strip,
                        scene_rect.height(),
                    )
                )
            if image_rect.top() < scene_rect.top():
                mask_rects_list.append(
                    QRectF(
                        scene_rect.left(),
                        scene_rect.top(),
                        scene_rect.width(),
                        crop_strip,
                    )
                )
            if image_rect.bottom() > scene_rect.bottom():
                mask_rects_list.append(
                    QRectF(
                        scene_rect.left(),
                        scene_rect.bottom() - crop_strip,
                        scene_rect.width(),
                        crop_strip,
                    )
                )

            mask_rects = tuple(mask_rects_list)
        else:
            raise ValueError(f"Unsupported resize mode: {grid.resize_mode}")

        cell_rects = self._build_cell_rects(
            x_positions,
            y_positions,
            scene_rect,
        )
        return GridProjection(
            grid=grid,
            image_w=image_w,
            image_h=image_h,
            scene_rect=scene_rect,
            image_rect=image_rect,
            x_positions=tuple(x_positions),
            y_positions=tuple(y_positions),
            mask_rects=mask_rects,
            cell_rects=cell_rects,
        )

    def _build_cell_rects(
        self,
        x_positions: list[float],
        y_positions: list[float],
        scene_rect: QRectF,
    ) -> tuple[tuple[QRectF, ...], ...]:
        """Pré-calcule les rectangles de chaque cellule de la grille (recadrés à la scène)."""
        rows: list[tuple[QRectF, ...]] = []

        for row_index in range(max(0, len(y_positions) - 1)):
            row_cells: list[QRectF] = []
            y0 = y_positions[row_index]
            y1 = y_positions[row_index + 1]
            top = min(y0, y1)
            height = abs(y1 - y0)
            for col_index in range(max(0, len(x_positions) - 1)):
                x0 = x_positions[col_index]
                x1 = x_positions[col_index + 1]
                left = min(x0, x1)
                width = abs(x1 - x0)
                rect = QRectF(left, top, width, height).intersected(scene_rect)
                row_cells.append(rect)
            rows.append(tuple(row_cells))

        return tuple(rows)


class GridOverlayItem(QGraphicsItem):
    """Superposition de grille dessinée au-dessus de l'image dans la scène."""

    def __init__(
        self,
        projection: GridProjection | None = None,
        parent=None,
    ):
        """Initialise l'item de surcouche (couleurs par défaut, z-value élevée, souris ignorée)."""
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(10_000)
        self._projection = projection
        self._grid_color = QColor(61, 214, 200, 96)
        self._fill_color = QColor(61, 214, 200, 24)
        self._mask_color = QColor(255, 255, 255, 28)
        self._mask_edge_color = QColor(255, 255, 255, 70)
        self._thickness = 1.0
        self._cell_colors: dict[tuple[int, int], QColor] = {}

    def set_projection(self, projection: GridProjection | None) -> None:
        """Remplace la projection de grille et redessine."""
        self.prepareGeometryChange()
        self._projection = projection
        self.update()

    def set_cell_colors(self, cell_colors: dict[tuple[int, int], QColor]) -> None:
        """Définit les couleurs des cellules à surligner et redessine."""
        self._cell_colors = dict(cell_colors)
        self.update()

    def set_grid_color(self, color: QColor) -> None:
        """Change la couleur des lignes de la grille."""
        self._grid_color = QColor(color)
        self.update()

    def set_fill_color(self, color: QColor) -> None:
        """Change la couleur de remplissage par défaut des cellules."""
        self._fill_color = QColor(color)
        self.update()

    def boundingRect(self) -> QRectF:
        """Rectangle englobant de la surcouche (scène + marge de 1 px)."""
        if self._projection is None:
            return QRectF()
        return self._projection.scene_rect.adjusted(-1.0, -1.0, 1.0, 1.0)

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        """Dessine les masques hors-image, les cellules colorées puis les lignes de la grille."""
        if self._projection is None:
            return

        painter.save()
        painter.setClipRect(self._projection.scene_rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        if self._projection.mask_rects:
            mask_brush = QBrush(self._mask_color, Qt.BrushStyle.Dense4Pattern)
            edge_pen = QPen(self._mask_edge_color)
            edge_pen.setWidthF(1.0)
            painter.setPen(edge_pen)
            for rect in self._projection.mask_rects:
                if rect.isEmpty():
                    continue
                painter.fillRect(rect, mask_brush)
                painter.drawRect(rect)

        if self._cell_colors:
            for (row_index, col_index), color in self._cell_colors.items():
                try:
                    rect = self._projection.cell_rects[row_index][col_index]
                except Exception:
                    continue
                if rect.isEmpty():
                    continue
                fill = QColor(color)
                if fill.alpha() == 255:
                    fill.setAlpha(self._fill_color.alpha())
                painter.fillRect(rect, QBrush(fill))

        pen = QPen(self._grid_color)
        pen.setWidthF(self._thickness)
        painter.setPen(pen)

        scene_rect = self._projection.scene_rect
        bottom = scene_rect.bottom()
        right = scene_rect.right()

        for x_pos in self._projection.x_positions:
            painter.drawLine(x_pos, 0.0, x_pos, bottom)

        for y_pos in self._projection.y_positions:
            if y_pos < 0.0 or y_pos > scene_rect.height():
                continue
            painter.drawLine(0.0, y_pos, right, y_pos)

        painter.restore()


FUNDUS_GRID = OverlayGrid.fundus()
OCT_GRID = OverlayGrid.oct()
