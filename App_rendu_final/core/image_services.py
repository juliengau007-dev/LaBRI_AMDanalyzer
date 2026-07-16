from __future__ import annotations

from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif"}


def find_images_in_path(path: str) -> list[str]:
    """Liste (triée) toutes les images d'un dossier (récursif) ou retourne le fichier s'il est une image."""
    p = Path(path)
    if p.is_dir():
        return sorted(
            str(f)
            for f in p.rglob("*")
            if f.suffix.lower() in IMAGE_EXTS and f.is_file()
        )
    if p.suffix.lower() in IMAGE_EXTS:
        return [str(p)]
    return []


def is_enface_image(path: str | Path) -> bool:
    """Détecte une image « enface » d'après son nom de fichier (exclue des coupes OCT)."""
    p = Path(path)
    return "enface" in p.stem.lower()


def filter_oct_images(images: list[str]) -> list[str]:
    """Filtre une liste d'images pour ne garder que les coupes OCT (exclut les images enface)."""
    return [img for img in images if not is_enface_image(img)]


def resolve_images_from_path(path: str) -> list[str]:
    """Retourne la liste des images exploitables à partir d'un chemin.

    Accepte un dossier (parcours récursif) ou un fichier image unique.
    Tout autre type de chemin (archive, fichier non image) renvoie une
    liste vide.
    """
    p = Path(path)
    if p.is_dir():
        return find_images_in_path(path)

    if p.suffix.lower() in IMAGE_EXTS:
        return [path]

    return []


def _candidate_oct_folder_names(fundus_stem: str) -> list[str]:
    """Retourne les noms de dossiers OCT candidats correspondant au nom du fond d'œil."""
    name = fundus_stem.strip()
    if not name:
        return []
    return [name]


def _direct_child_directory(root: Path, names: list[str]) -> Path | None:
    """Retourne le sous-dossier direct de `root` dont le nom correspond (insensible à la casse), ou None."""
    if not root.exists() or not root.is_dir():
        return None

    wanted = {name.lower() for name in names}
    try:
        for child in root.iterdir():
            if child.is_dir() and child.name.lower() in wanted:
                return child
    except PermissionError:
        return None
    return None


def _find_named_ancestor(path: Path, directory_name: str) -> Path | None:
    """Remonte l'arborescence pour trouver un dossier portant le nom donné (insensible à la casse)."""
    wanted = directory_name.lower()
    for ancestor in [path] + list(path.parents):
        if ancestor.name.lower() == wanted:
            return ancestor
    return None


def _find_fundus_image_in_dir(cfp_dir: Path, candidate_stem: str) -> str | None:
    """Cherche dans un dossier l'image de fond d'œil dont le nom (sans extension) correspond au candidat."""
    if not cfp_dir.exists() or not cfp_dir.is_dir():
        return None

    wanted = candidate_stem.lower()
    for img in sorted(
        img
        for img in cfp_dir.rglob("*")
        if img.is_file() and img.suffix.lower() in IMAGE_EXTS
    ):
        if img.stem.lower() == wanted:
            return str(img)

    return None


def find_matching_oct_folder_for_cfp(
    cfp_image_path: str, search_root: str | None = None
) -> tuple[str | None, list[str]]:
    """À partir d'un fond d'œil (CFP), localise automatiquement le dossier OCT associé et ses images."""
    p = Path(cfp_image_path)
    candidates = _candidate_oct_folder_names(p.stem)
    if not candidates:
        return None, []

    roots = (
        [Path(search_root)]
        if search_root
        else [p.parent, p.parent.parent if p.parent.parent != p.parent else None]
    )

    for root in roots:
        if root is None:
            continue

        try:
            # Ne pas faire correspondre sous la racine CFP pour éviter de renvoyer le dossier fond d'œil.
            if root.name.lower() != "cfp":
                direct_match = _direct_child_directory(root, candidates)
                if direct_match:
                    images = filter_oct_images(find_images_in_path(str(direct_match)))
                    if images:
                        return str(direct_match), images

            oct_root = _direct_child_directory(root, ["oct"])
            if oct_root:
                nested_match = _direct_child_directory(oct_root, candidates)
                if nested_match:
                    images = filter_oct_images(find_images_in_path(str(nested_match)))
                    if images:
                        return str(nested_match), images
        except PermissionError:
            continue

    # Cas explicite : .../image/CFP/<id>/<image> -> .../image/OCT/<id>
    cfp_ancestor = _find_named_ancestor(p.parent, "cfp")
    if cfp_ancestor:
        image_root = cfp_ancestor.parent
        oct_root = _direct_child_directory(image_root, ["oct"])
        if oct_root:
            nested_match = _direct_child_directory(oct_root, candidates)
            if nested_match:
                images = filter_oct_images(find_images_in_path(str(nested_match)))
                if images:
                    return str(nested_match), images

    return None, []


def find_matching_cfp_for_oct_folder(
    oct_folder_path: str, search_root: str | None = None
) -> tuple[str | None, str | None]:
    """À partir d'un dossier OCT, localise automatiquement l'image de fond d'œil (CFP) associée."""
    p = Path(oct_folder_path)
    candidate = p.name.strip()
    if not candidate or candidate.lower() == "oct":
        return None, None

    roots = (
        [Path(search_root)]
        if search_root
        else [p.parent, p.parent.parent if p.parent.parent != p.parent else None]
    )

    for root in roots:
        if root is None:
            continue

        try:
            # Cas 1 : image fond d'œil directement dans le même dossier parent que le dossier OCT.
            direct_img = _find_fundus_image_in_dir(root, candidate)
            if direct_img:
                return direct_img, str(Path(direct_img).parent)

            # Cas 2 : dossier frère nommé <candidate> contenant l'image fond d'œil.
            sibling = _direct_child_directory(root, [candidate])
            if sibling and sibling.resolve() != p.resolve():
                img = _find_fundus_image_in_dir(sibling, candidate)
                if img:
                    return img, str(sibling)

            # Cas 3 : parent avec des dossiers de modalités .../CFP et .../OCT.
            cfp_root = _direct_child_directory(root, ["cfp"])
            if cfp_root:
                cfp_case_dir = _direct_child_directory(cfp_root, [candidate])
                if cfp_case_dir:
                    img = _find_fundus_image_in_dir(cfp_case_dir, candidate)
                    if img:
                        return img, str(cfp_case_dir)

                img = _find_fundus_image_in_dir(cfp_root, candidate)
                if img:
                    return img, str(Path(img).parent)
        except PermissionError:
            continue

    # Cas miroir explicite : .../image/OCT/<id> -> .../image/CFP/<id>/<image>
    oct_ancestor = _find_named_ancestor(p, "oct")
    if oct_ancestor:
        image_root = oct_ancestor.parent
        cfp_root = _direct_child_directory(image_root, ["cfp"])
        if cfp_root:
            cfp_case_dir = _direct_child_directory(cfp_root, [candidate])
            if cfp_case_dir:
                img = _find_fundus_image_in_dir(cfp_case_dir, candidate)
                if img:
                    return img, str(cfp_case_dir)

            img = _find_fundus_image_in_dir(cfp_root, candidate)
            if img:
                return img, str(Path(img).parent)

    return None, None
