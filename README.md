# Oeil Analyzer

Application de bureau (PySide6) d'aide à l'analyse ophtalmique. L'utilisateur charge
un fond d'œil (CFP) et/ou un dossier de coupes OCT, lance l'analyse, puis l'interface
affiche les probabilités par maladie et surligne les zones de focus du modèle sur les
images. Les résultats sont exportés en CSV et les zones surlignées en JSON.

**État actuel : l'interface est complète mais aucun modèle IA n'est branché.**
Toutes les fonctions de démonstration ont été retirées : lancer une analyse sans
`model_runner` lève une `RuntimeError` explicite. Le point d'intégration est décrit
ci-dessous.

## Installation et lancement

```bash
pip install -r requirements.txt
python -m App_rendu_final.main    # depuis la racine du dépôt
```

## Structure

- `App_rendu_final/main.py` — point d'entrée.
- `App_rendu_final/core/` — cœur métier :
  - `analysis_service.py` — **point d'intégration du modèle IA** ;
  - `app_controller.py` — orchestration des cas d'usage (analyse, sauvegarde, imports) ;
  - `app_model.py` — état applicatif, indépendant de Qt ;
  - `result_catalog.py` — catalogue des maladies, seuils et helpers CSV ;
  - `image_services.py` — découverte et appariement automatique CFP ↔ OCT ;
  - `settings_store.py` — persistance des préférences (seuils personnalisés).
- `App_rendu_final/components/` — widgets réutilisables (zones de dépôt, visionneuse,
  surcouche de grille, barre de probabilité).
- `App_rendu_final/pages/` — écrans (accueil, vue de travail, panneau de résultats,
  visionneuse détachée).
- `App_rendu_final/styles/` — thème visuel commun.
- `App_rendu_final/thresholds.csv` — seuils de décision par maladie (`label`, `best_t`,
  `t_low`, `t_high`, `modality`).
- `App_rendu_final/nom_complet_labels.csv` — noms complets affichés pour chaque label.

## Contrat d'intégration du modèle IA

Le point d'intégration unique est `core/analysis_service.py`. Il suffit de fournir un
`model_runner` (un callable) au constructeur d'`AnalysisService` :

```python
from App_rendu_final.core.analysis_service import AnalysisService

service = AnalysisService(model_runner=mon_modele)
```

`AppController` accepte un `AnalysisService` en paramètre, ce qui permet d'injecter le
service configuré au démarrage (voir `pages/main_window.py`, création du contrôleur).

### Entrées reçues par le `model_runner`

Un dictionnaire unique avec :

- `eye_id` — identifiant principal de l'examen ;
- `image_id` — alias rétrocompatible de `eye_id` ;
- `modality` — `CFP`, `OCT` ou `CFP/OCT` ;
- `dataset` — source ou jeu de données ;
- `patient_id` — identifiant du patient ;
- `fundus_path` — chemin du fond d'œil, ou `None` ;
- `oct_images` — liste des chemins des coupes OCT chargées.

### Sorties attendues du `model_runner`

Un dictionnaire avec au minimum :

- `probabilities` — `{label: score}` pour chaque maladie (labels de `thresholds.csv`) ;

et, pour les zones de focus, **l'un des deux formats** :

1. **Format JSON du modèle** (recommandé) : la matrice `attention_high` pour le fond
   d'œil et le bloc `slices["<index>"].selection` pour les coupes OCT. Les couleurs de
   surlignage sont alors dérivées automatiquement des valeurs d'attention
   (palette bleue).
2. **Format explicite** : `fundus_patches` (liste de cellules `(ligne, colonne)`) et
   `oct_patches` (liste de listes de cellules, une par coupe), avec en option
   `fundus_cell_colors` et `oct_cell_colors`.

Les grilles utilisées sont définies dans `components/overlay.py` : 12×12 sur un canevas
1536×1536 pour le fond d'œil, 4×4 sur 512×512 pour les coupes OCT.

### Consommation des sorties

- `pages/results_panel.py` — affichage des verdicts (POSITIF/NÉGATIF par maladie) ;
- `components/drop_zones.py` et `components/image_viewer.py` — surcouches visuelles ;
- `core/app_controller.py` — sauvegarde/chargement du projet (`results.csv`,
  `patches.json`, copie des images) ;
- `pages/main_window.py` — pilotage du flux utilisateur.

Le CSV de résultats contient les colonnes `image_id`, `dataset`, `patient_id`, puis
`pred_<label>` et `prob_<label>` pour chaque maladie.
