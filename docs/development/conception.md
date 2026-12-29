# Conception

*Statut : version 1.0.0. Les fonctions décrites ici sont en place, sauf celles de la section 6, « Pas encore fait ». Dernière mise à jour : 27 décembre 2026.*

## 0. Décisions prises

| Sujet | Décision |
|---|---|
| Nom affiché | Carto France (hexagonale, DROM & COM) |
| Paquet Python | `carto_france_outremer` |
| Dépôt | <https://github.com/sylsta/qgis-france-outremer> |
| Versions de QGIS | 3.40 LTR minimum, compatible QGIS 4.x (`qgisMaximumVersion=4.99`) |
| Licence | GPLv2+ |
| Structure | [QGIS Plugin Templater](https://oslandia.gitlab.io/qgis/template-qgis-plugin/) d'Oslandia, variante GitHub |
| Logique métier | Sous-paquet `core/`, ajouté au modèle Oslandia (dont les dossiers restent intacts) ; données dans `resources/data/` |
| Qualité | Flake8 et PyLint (`linters/pylintrc`), Black, isort, Ruff, pre-commit |
| IDE | Configuration PyCharm partagée dans `.idea/` (style, inspections, exécutions) |
| Publication | plugins.qgis.org à chaque tag, si les tests passent ; documentation sur Read the Docs, à chaque commit |
| Visibilité du dépôt | Public depuis le 27 décembre 2026, privé pendant le développement |
| SCR des Antilles | EPSG:5490 (RGAF09 / UTM 20N) |
| Intégration QGIS | Sous-menu dans le menu Extensions, barre d'outils propre, icône propre |

### Conséquences de la compatibilité QGIS 4 (Qt6)

- **Imports Qt :** toujours passer par `qgis.PyQt`, jamais par `PyQt5` directement.
- **Énumérations Qt :** utiliser les noms complets, par exemple `Qt.AlignmentFlag.AlignLeft` plutôt que `Qt.AlignLeft`.
- **Exécution des fenêtres :** utiliser `exec()`, pas `exec_()`.
- **Énumérations QGIS :** utiliser celles de `Qgis.*` (`Qgis.DistanceUnit.Kilometers`, `Qgis.LayoutUnit.Millimeters`…), et non les anciennes `QgsUnitTypes.*`.
- **Méthodes dépréciées :** n'utiliser aucune méthode dépréciée en 3.40. Par exemple, `setTextFormat` remplace `setFont` sur les étiquettes et la légende.
- **`metadata.txt` :** l'ancienne clé `supportsQt6` n'est plus reconnue. Seul `qgisMaximumVersion=4.99` déclare la compatibilité QGIS 4.
- **Intégration continue :** le workflow `linter.yml` lance le vérificateur PyQGIS 4 (`pyqt5_to_pyqt6.py`), et `tester.yml` exécute les tests QGIS sous 3.40, sous la dernière version publiée (`stable`) et, à titre d'avertissement, sous la version en développement (`latest`).

### Publication et visibilité du dépôt

- **La documentation** est construite par Read the Docs (`.readthedocs.yaml`).
- **GitHub Pages** ne garde que le dépôt d'extensions de la version de développement (`plugins.xml` et le paquet, déposés par `pages.yml`) et renvoie les anciennes adresses de la documentation vers Read the Docs. Pages n'est pas disponible pour un dépôt privé sur un compte gratuit : le job de paquet de `package_and_release.yml`, qui construit l'adresse `plugins.xml` à partir de Pages, ne s'exécute que si le dépôt est public.
- **Si le compte permet Pages sur un dépôt privé**, il suffit de créer la variable de dépôt `PAGES_ENABLED` avec la valeur `true` (*Settings > Secrets and variables > Actions*, onglet *Variables*) pour réactiver ces étapes.
- **Pour publier :** le dépôt est public, la source de Pages est « GitHub Actions » et les secrets `OSGEO_USER_NAME` et `OSGEO_USER_PASSWORD` sont nécessaires. plugins.qgis.org vérifie que les liens de `metadata.txt` (dépôt, tickets, page d'accueil) répondent : la documentation doit donc être en ligne avant le tag.
- **Les GitHub Actions** consomment un quota de minutes sur un dépôt privé. Les tests dans les images Docker de QGIS sont les plus coûteux.

## 1. Objectif

Créer en quelques clics une mise en page « France + outre-mer » qui fonctionne du premier coup : SCR, emprises, échelles, légende et sources réglés.

Tout est construit en PyQGIS, avec `setCrs`, des emprises reprojetées par QGIS et une échelle définie par expression.

### Leçons des premiers essais

- **Ne pas écrire le XML des .qpt à la main.** Un bloc `<crs>` incomplet (sans `srsid` valide ni WKT) laisse le cadre dans le SCR du projet. Avec des données en EPSG:4326, les emprises et les échelles deviennent alors fausses.
- **Barre d'échelle en km :** laisser le multiplicateur d'unité de l'étiquette (`mapUnitsPerScaleBarUnit`) à 1. QGIS convertit déjà les mètres en kilomètres, et une valeur de 1000 divise les distances une seconde fois.
- **Légende :** désactiver la mise à jour automatique et retirer les fonds de carte.
- **Emprises :** les calculer par `QgsCoordinateTransform.transformBoundingBox` à partir de limites en longitude et latitude.
- **Échelle commune :** utiliser une échelle définie par expression sur la variable `@layout_scale` pour chaque cadre, comme dans le modèle de Cédric Rossi (CC BY-SA 4.0).

## 2. Interface

### 2.1 Points d'entrée dans QGIS

- **Menu Extensions :** un sous-menu « Carto France (hexagonale, DROM & COM) » avec l'action principale « Créer une mise en page… », puis les réglages et l'aide fournis par le modèle Oslandia.
- **Barre d'outils propre :** elle porte le nom du plugin et contient un bouton avec l'icône du plugin, qui ouvre la fenêtre principale.
- **Menu Aide :** le lien vers la documentation, fourni par le modèle.
- **Réglages :** une page dans les options de QGIS, fournie par le modèle.

### 2.2 Fenêtre principale, en 4 onglets

#### Territoires

- **La Corse**, au choix :
  - à sa place ;
  - **rapprochée du continent :** décalée vers l'ouest, sous la Provence, à la même échelle que l'Hexagone, dans un encart sans cadre ni fond, avec un trait de séparation noir. Le cadre principal s'arrête avant la vraie Corse, ce qui agrandit l'Hexagone ;
  - dans un encart séparé, avec les autres encarts.
- **Les DROM** : Guadeloupe, Martinique, Guyane, La Réunion, Mayotte.
- **Les COM et territoires assimilés** : Saint-Pierre-et-Miquelon, Saint-Martin, Saint-Barthélemy, Wallis-et-Futuna, Polynésie française, Nouvelle-Calédonie.
- **Le cadrage de la Polynésie**, au choix : tout le territoire, l'archipel de la Société seul, ou Tahiti seule.

#### Échelle et disposition

Trois modes d'échelle :

- **Commune** : toutes les cartes à la même échelle (`@layout_scale`), avec une seule barre d'échelle.
- **Indépendante** : chaque encart est cadré au mieux et a sa propre barre d'échelle.
- **Mixte** : les DROM à l'échelle de l'Hexagone, les COM agrandies et signalées comme telles.

Il faut prévenir l'utilisateur qu'avec une échelle commune de 1:5 600 000 :

- la Polynésie entière mesure environ 450 mm et ne tient pas sur la page ;
- la Nouvelle-Calédonie mesure environ 95 × 70 mm ;
- Saint-Pierre-et-Miquelon et Saint-Martin–Saint-Barthélemy mesurent 5 à 9 mm.

Autres réglages :

- **Formats de page** : A4 ou A3 (portrait ou paysage), carré, 16:9.
- **Dispositions** : colonne à gauche, bandeau en bas, ou en mer, sur la carte principale.

#### Habillage

- **Les textes et éléments généraux** : titre, légende filtrée sur les couches choisies, sources et auteur, en HTML si besoin.
- **Les éléments de chaque cadre** : son nom, plus sa barre d'échelle si l'échelle n'est pas commune. Les deux sont groupés avec la carte.
- **Le choix des couches visibles** : un thème de cartes (map theme) à appliquer aux cadres.

#### Fond de carte

Voir la section 4.

### 2.3 Sorties

- **La mise en page**, créée dans le projet.
- **Un modèle .qpt**, en option, exporté dans `composer_templates` du profil actif.
- **Un algorithme Processing** « Créer une mise en page France et outre-mer » (`carto_france_outremer:create_layout`), pour l'utiliser dans un modèle, en traitement par lot ou depuis un script. Il propose les mêmes options que la fenêtre (les langues et les fonds y sont des identifiants fixes, pour que les modèles enregistrés restent valables quand la liste s'allonge), plus un modèle `.qpt` en sortie facultative, et il s'exécute dans le fil principal de QGIS, comme l'exige la création de mises en page.

  ```python
  processing.run(
      "carto_france_outremer:create_layout",
      {"NAME": "PAT", "CORSICA": 1, "FIT_PAGE": True, "OUTPUT_TEMPLATE": "/tmp/pat.qpt"},
  )
  ```

## 3. Architecture

### 3.1 Organisation du dépôt

Le dépôt suit la structure du modèle Oslandia. Le seul ajout prévu est le sous-paquet `core/`.

```text
carto_france_outremer/
├── __about__.py, __init__.py, metadata.txt, plugin_main.py   # modèle Oslandia
├── core/                 # logique métier
│   ├── territories.py    # lecture et validation de territoires.json (sans QGIS)
│   ├── composition.py    # taille et position des cadres, échelle commune (sans QGIS)
│   ├── sea.py            # encarts en mer, sur la carte principale (sans QGIS)
│   ├── layout_builder.py # création des objets QGIS (cartes, titres, échelles, groupes)
│   ├── basemaps.py       # fonds de carte : catalogue, couverture, couches, attributions
│   ├── presets.py        # préréglages : profil QGIS et fichiers JSON
│   ├── map_texts.py      # textes écrits sur les cartes, en anglais (sans QGIS)
│   └── map_language.py   # langue de ces textes, d'après les fichiers .qm
├── gui/                  # interface : dlg_main (fenêtre principale), dlg_settings (modèle)
├── processing/           # fournisseur Processing (modèle) et algorithme
├── resources/
│   ├── data/             # territoires.json, fonds_xyz.json
│   ├── help/, i18n/      # modèle Oslandia
│   └── images/           # icône du plugin (icon.svg, icon.png)
└── toolbelt/             # modèle Oslandia : journal, préférences
tests/
├── unit/                 # sans QGIS : territoires.json, calcul des tailles, placement
└── qgis/                 # avec QGIS : construction réelle des mises en page
```

`core/` est séparé de `gui/` pour que la fenêtre et l'algorithme Processing appellent le même moteur, et pour que les calculs puissent être testés sans QGIS.

Le choix de `core/` a été confirmé face à deux alternatives :

- **`processing/` :** son `__init__.py` importe le fournisseur, donc QGIS. Les modules purs (`territories.py`, `composition.py`) ne pourraient plus être testés sans QGIS. De plus, la fenêtre dépendrait alors de `processing/`, alors que les deux sont des points d'entrée parallèles vers le même moteur.
- **`toolbelt/` :** son `__init__.py` importe le journal et les préférences, qui dépendent de QGIS. Ce dossier est aussi réservé aux utilitaires génériques du modèle.

### 3.1 bis Calcul de la composition

`composition.py` reçoit la taille de chaque emprise en mètres, dans son SCR local, et rend des rectangles en millimètres :

1. **Zones de la page :** une marge, le titre en haut, une ligne de sources en bas, et le reste pour les cartes. La hauteur du titre va jusqu'au bas des lettres dessinées, puis il y a 3 mm, comme entre deux cartes. Si le titre prend plus de lignes au-dessus de cartes plus étroites que la page, la composition est refaite avec sa nouvelle hauteur.
2. **Place laissée par l'Hexagone :** la carte principale est d'abord calculée à sa taille maximale sur la page. La place qu'elle laisse sur le côté (ou en bas pour un bandeau) revient aux encarts, avec un minimum de 25 à 45 mm. En A4 paysage, cela fait environ 85 mm.
3. **Colonnes d'encarts :** les encarts sont répartis, dans l'ordre d'affichage, sur 1 à 4 sous-colonnes (sous-rangées dans un bandeau). Toutes les répartitions sont évaluées, et on garde celle qui donne les cartes les plus grandes : d'abord la plus grande échelle commune, puis les encarts indépendants les plus grands. À taille égale, on garde le moins de sous-colonnes possible, puis les longueurs les plus proches (`_Packing.imbalance`). Les sous-colonnes sont ensuite rangées de la plus courte, à gauche, à la plus haute, à côté de la carte principale (les sous-rangées d'un bandeau restent dans l'ordre d'affichage).
4. **Noms des petits encarts :** le nom d'un encart passe sur deux lignes s'il est plus large que son cadre. S'il ne tient toujours pas, ou s'il cache plus de 15 % de la carte (`MAX_NAME_SHARE`), il va au-dessus. La place du nom, mesurée par QGIS, est réservée avec celle du cadre : la « cellule » (`Composition.cells`) est ce qui compte pour les écarts, l'alignement et la légende, dans les trois dispositions. Le fond blanc est ajusté aux lettres dessinées (`_letters_box`), et non à la hauteur de ligne de la police, qui laisse trop de blanc dessous. Le nom y est centré : le blanc est le même à gauche et à droite.
5. **Épaisseur de la colonne :** elle part de la place que laisse l'Hexagone et s'agrandit, jusqu'à la moitié de la page, si les encarts n'y tiennent pas ou si cela permet une échelle commune plus grande. Les encarts cadrés indépendamment gardent si possible au moins 15 mm (`GOOD_FREE_SIZE_MM`).
6. **Largeur des sous-colonnes :** une sous-colonne d'encarts à l'échelle commune est juste assez large pour son encart le plus large. Le reste est partagé entre les sous-colonnes d'encarts cadrés indépendamment, qui en prennent toute la largeur.
7. **Si ça ne tient pas :** les encarts indépendants sont réduits d'abord, jusqu'à 30 %. Ensuite seulement, l'échelle commune est réduite pour toutes les cartes, et un avertissement le signale.
8. **Restitution :** la place que les encarts n'utilisent pas revient à la carte principale.
9. **Arrondis :** l'échelle commune est arrondie vers le haut à deux chiffres significatifs (1:7 200 000). Un encart dont le petit côté fait moins de 8 mm est signalé comme trop petit.

Le nom de la carte principale et sa barre d'échelle sont en haut à droite de son cadre, dans toutes les dispositions : ce coin ne montre pas la France, sauf si la carte est minuscule (environ 70 mm de large ou moins, avec tous les territoires à l'échelle commune).

Le cadre principal est ensuite resserré sur l'Hexagone à son échelle. L'ensemble des cartes est juste sous le titre, et centré dans la largeur de la page : il n'y a plus de bande vide entre les encarts et l'Hexagone. La légende va dans l'espace libre sous les encarts si elle y tient, sinon dans le coin bas gauche du cadre principal. L'option « Ajuster la page au contenu » remonte les sources juste sous les cartes, puis réduit la page autour de tous les éléments, avec une marge de 8 mm.

Les barres d'échelle ont une longueur ronde : la plus grande valeur de la forme 1, 2 ou 5 × 10ⁿ qui tient dans environ 30 % de la largeur du cadre, en km, ou en m sous 1 km.

**Ordre des encarts.** L'ordre de `LayoutOptions.territories` est l'ordre de lecture. La Corse y figure quand elle est en encart ; sinon, elle vient en tête. Dans la fenêtre, un territoire coché se place juste après celui qui le précède dans l'ordre par défaut (l'ordre du fichier), ou en tête si aucun ne le précède (`insert_at_default_place`).

#### Encarts en mer (`core/sea.py`)

Les encarts se posent partout où la carte principale ne montre pas la France. Le contour de l'Hexagone et celui de la Corse sont dans `territoires.json` (`outline`). Le calcul reste en Python pur, testable sans QGIS.

**Grille.** Le cadre est découpé en cases de 1 mm : un entier par rangée, un bit par case (`Grid`). La France, élargie de 3 mm, le coin haut droit (titre et barre d'échelle) et les bords y sont marqués occupés. Trouver une place libre pour un rectangle revient à des opérations sur ces entiers.

**Rangements essayés.** Un rangement est un ordre des encarts et une règle, qui dit s'il vaut mieux aller à droite ou descendre. Cinq ordres triés et douze ordres mélangés, toujours les mêmes, sont combinés à cinq règles : au plus 85 essais. L'ordre choisi par l'utilisateur n'est pas strict.

Le calcul suit ces étapes :

1. **Emprise :** l'Hexagone est aussi grand que la page le permet et son emprise s'agrandit jusqu'à la forme de la page. 2/3 de l'agrandissement horizontal vont à l'ouest, ou tout quand la Corse est rapprochée. La carte ne dépasse pas une limite à l'est, 10 km avant la vraie Corse, quand l'île est ailleurs (`east_limit`). En hauteur, trois partages sont essayés : moitié-moitié, tout au nord, tout au sud.
2. **Taille des encarts :** les encarts à l'échelle commune ont l'échelle de la carte principale. Les autres ont le même grand côté, le plus grand qui tient, entre 14 % et 32 % du petit côté des cartes (`SEA_PREFERRED_SIZE`, `SEA_MAX_SIZE`). Des tailles différentes ne feraient presque rien gagner.
3. **Échelle de l'Hexagone :** elle peut être réduite de 5 ou 10 % (`SEA_ZOOMS`), si la surface des encarts augmente au moins d'autant. Au-delà, seulement si les encarts ne tiennent pas (`SEA_FALLBACK_ZOOMS`, jusqu'à × 1,7).
4. **Mer coupée :** le cadre est réduit au minimum où les encarts tiennent encore, plus 5 mm pour pouvoir les aligner, puis placé sous le titre et centré dans la largeur de la page.
5. **Mise au propre :** parmi les rangements qui tiennent, les encarts glissent vers le haut puis vers la gauche, montent sur la première ligne s'ils le peuvent et s'alignent sur leurs voisins à moins de 9 mm. Le rangement gardé est celui qui a le moins de bords différents, le plus d'encarts sur la première ligne et l'ordre le plus proche de celui de l'utilisateur (`_disorder`).
6. **Débordement :** si cela ne tient toujours pas, `InsetsDoNotFitError` (puis `SeaOverflowError` côté constructeur, et la fenêtre propose de déborder). Avec débordement, les derniers encarts vont dans une colonne à gauche (composition classique), et les autres en mer.

La légende est mesurée avant la composition par le moteur de rendu de QGIS (`QgsLegendRenderer.minimumSize`), car l'élément de mise en page n'a pas de taille avant d'être dessiné. Elle est placée après les encarts, au plus près d'un coin, et compte dans la recherche : un rangement où elle ne tient pas est refusé, sauf si aucun ne convient jusqu'à × 1,35. Elle va alors dans le coin bas gauche de la carte principale, avec un avertissement.

Le calcul prend moins d'une seconde et demie en A4 paysage avec tous les territoires, et quelques secondes au pire (A3 en portrait).

#### Corse rapprochée

La carte de la Corse est découpée par un polygone invisible, son contour élargi de 1 mm sur la page (`CORSICA_COAST_MM`) pour ne pas couper les symboles des villes côtières. Sans cela, la mer d'un fond de carte ne se raccorderait pas à celle de la carte principale, et le bord du cadre se verrait.

### 3.2 `territoires.json`

C'est le seul endroit à maintenir. Chaque territoire y a une fiche : son nom, son groupe (DROM ou COM), son code EPSG local, ses limites en longitude et latitude, et ses sous-parties (archipels, Saint-Martin et Saint-Barthélemy).

L'Hexagone et la Corse ont aussi un contour simplifié (`outline`), en Lambert-93. Il vient de Natural Earth (1:10 000 000, domaine public) : les îles proches sont réunies à la côte (fermeture de 4 km), puis le tracé est simplifié à 3 km pour l'Hexagone et à 1 km pour la Corse.

SCR prévus :

| Territoire | EPSG |
|---|---|
| Hexagone, Corse | 2154 (Lambert-93) |
| Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy | 5490 (RGAF09 / UTM 20N) |
| Guyane | 2972 (RGFG95 / UTM 22N) |
| La Réunion | 2975 (RGR92 / UTM 40S) |
| Mayotte | 4471 (RGM04 / UTM 38S) |
| Saint-Pierre-et-Miquelon | 4467 (RGSPM06 / UTM 21N) |
| Wallis-et-Futuna | 32701 (générique) ou le SCR RGWF96 local, à vérifier |
| Polynésie française | 3297 (RGPF / UTM 6S), à revoir si la Polynésie est affichée en entier |
| Nouvelle-Calédonie | 3163 (RGNC91-93 / Lambert NC) |

Limites en longitude et latitude déjà utilisées dans le script de test :

| Territoire | lon min | lat min | lon max | lat max |
|---|---|---|---|---|
| Hexagone, Corse | -5,2 | 41,3 | 9,6 | 51,15 |
| Guadeloupe | -61,82 | 15,83 | -60,99 | 16,52 |
| Martinique | -61,24 | 14,38 | -60,80 | 14,89 |
| Guyane | -54,62 | 2,11 | -51,60 | 5,78 |
| La Réunion | 55,21 | -21,40 | 55,84 | -20,86 |
| Mayotte | 45,01 | -13,02 | 45,31 | -12,63 |
| Saint-Pierre-et-Miquelon | -56,42 | 46,74 | -56,12 | 47,15 |
| Saint-Martin, Saint-Barthélemy | -63,16 | 17,86 | -62,78 | 18,13 |
| Wallis-et-Futuna | -178,20 | -14,37 | -176,11 | -13,18 |
| Polynésie française | -154,8 | -27,7 | -134,4 | -7,8 |
| Nouvelle-Calédonie | 163,55 | -22,75 | 168,15 | -19,5 |

### 3.3 Préréglages

Un préréglage est un jeu d'options nommé (« DROM seuls A4 », « France + COM A3 »…). Il exclut les couches de légende et le thème de carte, qui dépendent du projet (`core/presets.py`). Les préréglages sont gardés dans le profil QGIS (`plugins/carto_france_outremer/presets`). Ils s'échangent par fichiers JSON (`format: carto_france_outremer.presets`, `version: 1`). À la lecture, une clé inconnue est ignorée, et chaque valeur est vérifiée : un préréglage inutilisable est refusé avec un message qui cite l'option en cause. Un préréglage du profil que cette version ne sait pas lire est gardé tel quel. Un fichier d'une version plus récente est refusé. Les derniers choix de l'utilisateur sont gardés dans le profil (`plugins/carto_france_outremer/last_options`), avec la même conversion.

**Traductions.** pylupdate5 n'extrait pas un appel `translate()` écrit sur plusieurs lignes avec une virgule finale, la forme que Black impose aux longues chaînes. Ces appels tiennent donc sur une ligne marquée `# fmt: skip`. `tests/unit/test_translations.py` vérifie cette forme pour chaque appel, ainsi que la présence de la traduction française.

## 4. Fonds de carte

### A. Fonds vectoriels légers, à privilégier pour une carte thématique

- **Natural Earth**, dans le domaine public.
  - Il couvre le monde entier, COM comprises, et sert pour les pays voisins grisés et le trait de côte.
  - Son niveau de détail est faible pour les petites îles.
- **ADMIN EXPRESS (IGN)**, sous Licence ouverte Etalab 2.0.
  - Il donne les limites des communes, départements et régions de l'Hexagone, de la Corse et des DROM, très précises.
  - Il ne couvre a priori pas les COM, à vérifier.
- **La distribution des contours** : un petit GeoPackage de contours simplifiés fourni pour fonctionner hors connexion, ou téléchargé à la première utilisation pour garder le plugin léger.
- **Des styles tout prêts** : gris neutre, mer bleutée, sombre.

### B. Tuiles en ligne, pour du contexte ou une vue rapide

- **La Géoplateforme de l'IGN** : Plan IGN (aussi en tuiles vectorielles) et les orthophotos. C'est un service ouvert, qui couvre bien l'Hexagone, la Corse et les DROM.
- **OpenStreetMap** : sa politique d'usage des tuiles est restrictive. Le plugin doit le signaler.
- **CARTO (Positron, Dark Matter), Esri, Stadia (ex-Stamen)** : chacun a ses conditions, une attribution obligatoire et parfois une clé d'API. Le plugin affiche ces conditions au moment du choix.

### C. Relief

Un estompage IGN ou Esri, en surimpression transparente.

### Ce qui est en place (version 1)

| Fond | Source | Couverture | Remarques |
|---|---|---|---|
| Natural Earth - pays | `ne_10m_admin_0_countries.zip` (naciscdn.org), domaine public | monde | téléchargé une fois dans `<profil>/cache/carto_france_outremer/` ; styles gris neutre, mer bleutée, sombre ; la France (avec l'outre-mer) se distingue des autres pays ; la mer est la couleur de fond des cadres |
| Plan IGN (tuiles vectorielles) | `https://data.geopf.fr/tms/1.0.0/PLAN.IGN/{z}/{x}/{y}.pbf`, style `standard.json` | Hexagone, Corse, DROM, Saint-Pierre-et-Miquelon, Saint-Martin, Saint-Barthélemy (à confirmer) | net à toutes les échelles |
| Plan IGN v2 (tuiles raster) | WMTS `GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2`, `image/png` | idem | peut être flou à l'impression |
| Orthophotographies IGN | WMTS `ORTHOIMAGERY.ORTHOPHOTOS`, `image/jpeg` | idem | |

Principes de mise en œuvre :

- **Rangement :** les couches de fond sont ajoutées dans un groupe « Fonds de carte (Carto France) », en bas de l'arbre des couches.
- **Marquage :** elles portent la propriété `carto_france_outremer/basemap`. Elles sont ainsi exclues de la légende et de la liste des couches de la fenêtre, et réutilisées au lieu d'être ajoutées deux fois.
- **Un seul fond visible :** le fond choisi remplace le précédent, qui est décoché. Une couche transparente se pose sur le fond affiché.
- **Thème de carte :** si le thème ne montre pas le fond choisi, les cartes suivent une copie du thème avec ce fond. Le thème de l'utilisateur n'est pas modifié.
- **Attribution :** les sources citent les fonds que les cartes montrent vraiment, qu'elles suivent le projet ou un thème.
- **Grilles de l'IGN :** les capacités du WMTS rattachent les couches à une grille limitée à leurs niveaux de zoom (`PM_0_19`). Le plugin la demande d'abord, puis `PM`, l'ancien nom.
- **Couverture :** un avertissement signale les encarts que le fond ne couvre pas.

### Pièges

- **Reprojection** : les tuiles raster sont en EPSG:3857. Reprojetées dans les SCR locaux, elles se déforment, surtout les étiquettes. Les tuiles vectorielles et les fonds vectoriels n'ont pas ce problème.
- **Impression** : à 300 dpi, les tuiles raster peuvent paraître floues ou avoir des libellés minuscules.
- **Couverture** : elle est inégale outre-mer. Il faut une matrice « fond × territoire » pour griser les combinaisons qui ne marchent pas.
- **Attribution** : elle est obligatoire pour la plupart des sources, et le plugin l'écrit automatiquement dans les sources.

## 5. Points encore ouverts

1. **L'usage principal** : impression, diapositives ou web. La réponse change les formats par défaut et la place des tuiles raster.
2. **La reprise du modèle de Cédric Rossi** : il est sous CC BY-SA 4.0, alors que le plugin est sous GPLv2+. Si on reprend sa disposition, il faut le citer, et idéalement lui demander son accord.
3. **Wallis-et-Futuna** : utiliser le SCR local RGWF96 plutôt que l'UTM générique.

## 6. Pas encore fait

Pistes notées en cours de route, sans engagement :

- les TAAF et Clipperton ;
- le SCR local RGWF96 pour Wallis-et-Futuna ;
- l'option « Seulement les territoires où la couche X a des entités », pour éviter les cadres vides ;
- une colonne d'encarts à droite ;
- des contours simplifiés fournis avec le plugin, pour un fond sans connexion ;
- un estompage du relief en surimpression.
