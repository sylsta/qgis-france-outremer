# Guide d'utilisation

Le plugin crée une mise en page QGIS de la France hexagonale avec ses territoires d'outre-mer en encarts. Chaque carte est dans la projection locale de son territoire, avec une emprise et une échelle réglées automatiquement. Elle porte son nom et, si besoin, sa barre d'échelle.

Il s'utilise de deux façons :

- **avec sa fenêtre**, depuis le menu ou la barre d'outils ;
- **avec l'algorithme Processing** « Créer une mise en page France et outre-mer », dans un modèle, en traitement par lot ou depuis un script.

Dans les deux cas, la mise en page est ajoutée au projet. Les cartes affichent les couches du projet, quel que soit leur SCR : des données en EPSG:4326 conviennent.

![Une mise en page ouverte dans le composeur, avec les encarts en mer](../static/screenshots/fr/layout-sea.png)

Les données des captures de ce guide sont fictives.

## Ouvrir la fenêtre

- **Menu :** *Extensions > Carto France (hexagonale, DROM & COM) > Créer une mise en page…*
- **Barre d'outils :** le bouton du plugin, dans sa barre d'outils. Pour l'afficher, faites un clic droit dans une zone de barres d'outils et cochez « Carto France (hexagonale, DROM & COM) ».

![Le menu du plugin dans le menu Extensions, et sa barre d'outils](../static/screenshots/fr/menu.png)

La fenêtre a quatre onglets. Le bouton **Créer la mise en page** construit la mise en page et l'ouvre dans le composeur. Vos choix sont mémorisés pour la fois suivante, sauf les couches de la légende et le thème de carte, qui sont propres à chaque projet.

Les deux boutons **Aide**, en haut à droite et en bas à gauche, et la touche F1 ouvrent ce guide à la section de l'onglet affiché.

## Préréglages

Un préréglage enregistre toutes les options de la fenêtre sous un nom, par exemple « DROM seuls A4 » ou « France + COM A3 ». Les couches de la légende et le thème de carte n'en font pas partie, car ils dépendent du projet.

- **Choisir un préréglage** dans la liste en haut de la fenêtre remplit tous les onglets. Vous pouvez encore modifier les options avant de créer la mise en page.
- **Le bouton Enregistrer**, à droite de la liste, enregistre les options actuelles sous un nom. Si ce nom existe déjà, la fenêtre demande confirmation avant de remplacer le préréglage.

  ![Le nom du préréglage à enregistrer](../static/screenshots/fr/preset-save-window.png)

- **Le bouton « … »** ouvre un menu pour mettre à jour, renommer ou supprimer le préréglage choisi, et pour importer ou exporter des préréglages.

![La liste des préréglages, le bouton Enregistrer et le menu « … »](../static/screenshots/fr/presets-window.png)

Les préréglages sont gardés dans le profil QGIS : ils sont disponibles dans tous les projets. Pour les partager, exportez-les dans un fichier `.json`, puis importez ce fichier sur un autre poste. À l'import, si des préréglages portent déjà le même nom, la fenêtre propose de les remplacer ou de les garder et d'importer seulement les autres.

## Onglet Territoires

![L'onglet Territoires](../static/screenshots/fr/tab-territories-window.png)

### La Corse

| Choix | Résultat |
|---|---|
| À sa place | La Corse est dans la carte principale, à sa position réelle. |
| Rapprochée du continent (même échelle) | La Corse est décalée vers l'ouest, sous la Provence, à sa latitude réelle et à l'échelle de l'Hexagone. Elle est dessinée dans un encart sans cadre ni fond, séparé du continent par un trait noir. La carte est découpée le long de la côte, pour que la mer d'un fond de carte ne montre pas de raccord. Le cadre principal s'arrête avant la vraie Corse : l'Hexagone est donc plus grand. |
| Dans un encart séparé | La Corse rejoint les autres encarts, avec son propre cadre. |

### Les DROM et les COM

Cochez les territoires à afficher en encarts. Par défaut, les cinq DROM sont cochés : Guadeloupe, Martinique, Guyane, La Réunion, Mayotte. Les COM disponibles sont Saint-Pierre-et-Miquelon, Saint-Martin et Saint-Barthélemy (dans un seul encart), Wallis-et-Futuna, la Polynésie française et la Nouvelle-Calédonie.

Chaque territoire utilise son SCR local :

| Territoire | SCR |
|---|---|
| Hexagone, Corse | EPSG:2154 (Lambert-93) |
| Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy | EPSG:5490 (RGAF09 / UTM 20N) |
| Guyane | EPSG:2972 (RGFG95 / UTM 22N) |
| La Réunion | EPSG:2975 (RGR92 / UTM 40S) |
| Mayotte | EPSG:4471 (RGM04 / UTM 38S) |
| Saint-Pierre-et-Miquelon | EPSG:4467 (RGSPM06 / UTM 21N) |
| Wallis-et-Futuna | EPSG:32701 (WGS 84 / UTM 1S) |
| Polynésie française | EPSG:3297 (RGPF / UTM 6S) |
| Nouvelle-Calédonie | EPSG:3163 (RGNC91-93 / Lambert NC) |

### L'ordre des encarts

La liste **Ordre des encarts**, à droite de l'onglet, montre les encarts dans leur ordre de lecture : de haut en bas dans une colonne, puis une autre colonne ; de gauche à droite dans un bandeau, puis la rangée suivante. Les colonnes elles-mêmes sont rangées de la plus courte à la plus haute, qui est à côté de la carte principale : le premier encart de la liste n'est donc pas toujours dans la colonne de gauche. La Corse y figure quand elle est dans un encart séparé.

- Pour changer l'ordre, faites glisser un territoire dans la liste, ou sélectionnez-le et utilisez les flèches.
- Un territoire que vous cochez se place juste après celui qui le précède dans l'ordre par défaut (Corse, puis les DROM, puis les COM, comme dans les cases à cocher). Si aucun territoire de la liste ne le précède, il se place en tête.
- Le bouton **Ordre par défaut** remet tous les encarts dans cet ordre.

L'ordre est mémorisé avec les autres choix et dans les préréglages.

### Le cadrage de la Polynésie

La Polynésie s'étend sur environ 2 500 km : en entier, ses îles sont minuscules. Quand elle est cochée, vous pouvez choisir de la cadrer en entier, sur les îles de la Société, ou sur Tahiti et Moorea.

## Onglet Échelle et disposition

![L'onglet Échelle et disposition](../static/screenshots/fr/tab-scale-window.png)

### Le mode d'échelle

| Mode | Usage |
|---|---|
| Échelle commune | Toutes les cartes à la même échelle, avec une seule barre d'échelle : les tailles sont comparables. Les petites îles deviennent minuscules, et le plugin signale celles qui font moins de 8 mm. |
| Échelles indépendantes | Chaque encart est cadré au mieux, avec sa propre barre d'échelle. |
| Mixte | L'Hexagone, la Corse et les DROM à l'échelle commune, les COM cadrées au mieux avec leur propre barre d'échelle. |

![Échelle commune : les noms des petites îles sont au-dessus de leur cadre](../static/screenshots/fr/layout-common-page.png)

Quand un encart est trop petit, un message le signale dans QGIS après la création :

![Le message signale que Mayotte est très petit à l'échelle commune](../static/screenshots/fr/messages-panel.png)

L'échelle commune est portée par la variable de mise en page `layout_scale`. Pour la changer après coup, ouvrez le panneau **Mise en page** du composeur, dépliez **Variables** et modifiez cette variable : toutes les cartes à l'échelle commune suivent.

![La variable layout_scale dans le panneau Mise en page du composeur](../static/screenshots/fr/layout-scale-panel.png)

### La disposition des encarts

- **En colonne à gauche :** les encarts occupent la place que l'Hexagone laisse sur le côté, sur une à quatre sous-colonnes. Le plugin essaie toutes les répartitions possibles, dans l'ordre d'affichage, et garde celle qui donne les cartes les plus grandes. Si plusieurs donnent la même taille, il prend la plus équilibrée, celle dont les colonnes ont les hauteurs les plus proches. Il range ensuite les colonnes de la plus courte, à gauche, à la plus haute, à côté de la carte principale. La place libre est ainsi en bas à gauche, où va la légende si elle y tient.

  ![Encarts en colonne à gauche : tous les territoires sur une page A3](../static/screenshots/fr/layout-column-page.png)

- **En bandeau en bas :** même principe, sous la carte principale. Ce choix convient mieux aux pages en portrait.

  ![Encarts en bandeau en bas d'une page A4 en portrait](../static/screenshots/fr/layout-band-page.png)

Le nom de la carte principale est en haut à droite de son cadre, avec sa barre d'échelle juste dessous. Le nom d'un encart est dans son cadre, en haut à gauche. S'il est plus large que le cadre, il passe sur deux lignes. S'il est encore trop large, ou s'il cache plus de 15 % de la carte, il va au-dessus : c'est le cas des petites îles à l'échelle commune.

La carte principale est placée à 3 mm des encarts, le même écart qu'entre deux encarts. Les cartes commencent aussi à 3 mm sous le titre, qu'il tienne sur une ou plusieurs lignes, et l'ensemble est centré dans la largeur de la page. Le titre et les sources s'alignent sur le bord gauche des cartes.

- **Sur la carte principale, en mer :** les encarts se posent sur la carte de l'Hexagone, là où il n'y a pas la France : la mer et les pays voisins.

  ![Encarts en mer, sur la carte principale](../static/screenshots/fr/layout-sea-page.png)

Pour les encarts en mer, le plugin essaie de nombreux rangements et garde celui qui donne les encarts les plus grands, puis le mieux aligné. Une même sélection donne toujours la même page.

- **Première ligne :** les encarts du haut sont tous alignés sur le haut du cadre.
- **Ordre des encarts :** il est libre dans cette disposition. L'ordre choisi dans l'onglet Territoires sert seulement à départager deux rangements équivalents.
- **Taille des encarts :** les encarts à l'échelle commune ont l'échelle de la carte principale. Les autres ont tous le même grand côté, au plus un tiers environ de la hauteur des cartes en paysage.
- **Taille de l'Hexagone :** il est aussi grand que la page le permet. Avec beaucoup de territoires, il rétrécit de 10 % au plus, et seulement si les encarts y gagnent davantage. Si la place manque vraiment, il est réduit par étapes, jusqu'à 1,7 fois.
- **Mer inutile :** elle est coupée. Avec peu de territoires, le cadre est plus étroit que la page et centré. Cochez **Ajuster la page au contenu** pour réduire aussi la page.
- **Si cela ne suffit pas :** la fenêtre l'indique et propose de placer les derniers encarts dans une colonne à gauche de la carte principale.

  ![La question posée quand des encarts ne tiennent pas en mer](../static/screenshots/fr/sea-overflow-window.png)

La légende se place dans un coin libre, sans couvrir d'encart. S'il n'y a vraiment pas de place, elle va en bas à gauche de la carte principale et un message le signale. Les encarts couvrent les pays voisins et, le cas échéant, le fond de carte à ces endroits.

Quand la Corse est rapprochée ou dans un encart, la carte s'arrête avant la vraie Corse, pour que l'île n'apparaisse pas deux fois.

### Format et orientation

Formats : A4, A3, carré et 16:9 (diapositive), en paysage ou en portrait.

La case **Ajuster la page au contenu** réduit la page autour des cartes, de la légende et des textes, avec une marge de 8 mm. Un titre ou des sources trop longs restent sur plusieurs lignes.

## Onglet Habillage

![L'onglet Habillage](../static/screenshots/fr/tab-texts-window.png)

- **Nom de la mise en page :** si ce nom existe déjà dans le projet, un numéro est ajouté, par exemple « (2) ».
- **Langue de la carte :** langue des noms des territoires, des textes par défaut (titre, sources, auteur, légende) et des unités des barres d'échelle. La liste propose l'anglais et les langues dont l'extension a un fichier de traduction. Quand vous changez de langue, un texte resté à sa valeur par défaut passe dans la nouvelle langue ; un texte que vous avez saisi est conservé.
- **Titre** et **Sources :** l'attribution du fond de carte est ajoutée automatiquement sous les sources.
- **Auteur :** affiché en bas à droite de la page, sur la même ligne que les sources, qui prennent le reste de la largeur. Laissez le champ vide pour ne rien afficher.
- **Textes en HTML :** le titre, les sources et l'auteur sont lus comme du HTML, avec les balises du moteur de texte de QGIS : `<b>`, `<i>`, `<u>`, `<br>`, `<span style="color:…; font-size:…">`, etc. Par exemple : `<b>Sources :</b> Insee 2024<br><i>Traitement : UMR ART-Dev</i>`. L'attribution du fond de carte est alors ajoutée après un `<br>`. Les noms des cartes et le titre de la légende restent en texte simple.
- **Légende :** elle est liée à la carte principale et ne montre que les couches cochées dans la liste. Les couches de fond de carte n'y apparaissent jamais. Si vous cochez la légende en laissant son titre vide, le titre prend la plus petite taille de police, sans marge.
- **Thème de carte :** toutes les cartes suivent le thème choisi. Si vous choisissez aussi un fond de carte que le thème ne montre pas, les cartes suivent une copie du thème avec ce fond, par exemple « Mon thème + OpenStreetMap » ; votre thème n'est pas modifié. Avec « (couches actuelles) », elles affichent les couches visibles du projet.
- **Verrouiller les couches :** chaque carte garde les couches visibles au moment de la création, dans leur ordre d'affichage, fond de carte compris. Masquer ou afficher une couche ensuite ne change plus la mise en page. Indisponible avec un thème de carte, qui décide déjà des couches.
- **Verrouiller les styles des couches :** les cartes gardent aussi les styles actuels des couches. Nécessite de verrouiller les couches.

La légende se place sous les encarts si elle y tient, sinon dans le coin bas gauche de la carte principale.

## Onglet Fond de carte

![L'onglet Fond de carte](../static/screenshots/fr/tab-basemap-window.png)

| Fond | Source et licence | Couverture | Remarques |
|---|---|---|---|
| Aucun | Les couches du projet seulement | | |
| Natural Earth - pays | Natural Earth, domaine public | Monde | Téléchargé une seule fois (environ 5 Mo) dans le cache du profil QGIS. Trois styles : gris neutre, mer bleutée, sombre. La mer devient la couleur de fond des cartes. |
| IGN - Plan IGN (tuiles vectorielles) | © IGN - Géoplateforme, Licence Ouverte 2.0 | Hexagone, Corse, DROM, Saint-Pierre-et-Miquelon, Saint-Martin, Saint-Barthélemy | Net à toutes les échelles. Nécessite une connexion réseau. |
| IGN - Plan IGN v2 (tuiles raster) | Idem | Idem | Peut être flou à l'impression. |
| IGN - orthophotographies | Idem | Idem | |
| CARTO Positron, CARTO Dark Matter | © CARTO, données © les contributeurs d'OpenStreetMap (ODbL) | Monde | Tuiles raster. Nécessite une connexion réseau. |
| OpenStreetMap, OpenStreetMap H.O.T., OpenTopoMap | Données © les contributeurs d'OpenStreetMap (ODbL) ; OpenTopoMap sous CC BY-SA | Monde | Tuiles raster. Les serveurs d'OpenStreetMap limitent les usages intensifs : convient à un usage ponctuel. |
| Esri : Standard, Topo World, Terrain, Ocean, National Geographic, Gray (clair et sombre), Satellite | © Esri et ses fournisseurs de données | Monde | Tuiles raster. Les conditions d'utilisation d'Esri s'appliquent : un compte ArcGIS peut être nécessaire, notamment pour un usage commercial. |
| Esri Boundaries Places, Esri Transportation | Idem | Monde | Couches transparentes (noms, limites, routes), posées sur le fond déjà affiché. |

Les fonds en tuiles XYZ sont décrits dans `resources/data/fonds_xyz.json`. L'attribution de chaque fond est ajoutée sous les sources, dans la langue de la carte pour les fonds intégrés.

Les couches de fond sont rangées dans le groupe « Fonds de carte (Carto France) », en bas de l'arbre des couches. Elles sont réutilisées si elles existent déjà.

**Un seul fond est visible à la fois.** Le fond choisi remplace le précédent, qui est décoché, pas supprimé. Avec « Aucun », tous les fonds du plugin sont décochés. Pour superposer une couche transparente d'Esri à un fond, créez d'abord la mise en page avec le fond, puis choisissez la couche transparente : les deux sont affichés et cités dans les sources.

**Les mises en page déjà créées changent aussi de fond**, car elles suivent les couches visibles du projet ; un message les cite. Pour qu'une mise en page garde son fond, cochez **Verrouiller les couches** quand vous la créez.

Un message signale les encarts que le fond choisi ne couvre pas, par exemple la Nouvelle-Calédonie avec un fond IGN.

## Après la création

La mise en page est une mise en page QGIS ordinaire, modifiable dans le composeur :

- **Groupes :** chaque carte est groupée avec son titre et, s'il y en a une, sa barre d'échelle, pour se déplacer d'un bloc.

  ![L'encart de la Guadeloupe, sélectionné avec son titre et sa barre d'échelle](../static/screenshots/fr/layout-group.png)

- **Barres d'échelle :** leur longueur est une valeur ronde (1, 2 ou 5 × 10ⁿ, en km, ou en m sous 1 km).
- **Modèle :** la case **Enregistrer aussi comme modèle de mise en page** l'enregistre en `.qpt` dans le dossier `composer_templates` du profil QGIS. Le modèle est ensuite proposé dans le gestionnaire de mises en page.

## Algorithme Processing

Dans la boîte à outils Traitements : groupe *Carto France (hexagonale, DROM & COM)*, algorithme **Créer une mise en page France et outre-mer** (`carto_france_outremer:create_layout`).

![L'algorithme dans la boîte à outils de traitements](../static/screenshots/fr/toolbox.png)

Un double-clic ouvre sa fenêtre :

![La fenêtre de l'algorithme](../static/screenshots/fr/processing-window.png)

Ses paramètres reprennent les options de la fenêtre :

| Paramètre | Valeurs |
|---|---|
| `PRESET` | Nom d'un préréglage (facultatif). S'il est indiqué, ses options remplacent tous les paramètres ci-dessous, sauf `LEGEND_LAYERS`, `MAP_THEME`, `LOCK_LAYERS`, `LOCK_STYLES`, `SEA_OVERFLOW` et `OUTPUT_TEMPLATE` |
| `NAME` | Nom de la mise en page |
| `TERRITORIES` | Liste d'indices des DROM et COM, dans l'ordre de la fenêtre (les 5 DROM par défaut) |
| `INSET_ORDER` | Ordre des encarts : identifiants séparés par des virgules, par exemple `mayotte, guadeloupe` (facultatif). Les territoires non cités suivent, dans l'ordre par défaut ; `corse` place la Corse quand elle est en encart. Identifiants : `corse`, `guadeloupe`, `martinique`, `guyane`, `reunion`, `mayotte`, `saint_pierre_et_miquelon`, `saint_martin_saint_barthelemy`, `wallis_et_futuna`, `polynesie_francaise`, `nouvelle_caledonie` |
| `CORSICA` | 0 : à sa place ; 1 : rapprochée ; 2 : encart séparé |
| `POLYNESIA_VIEW` | 0 : tout le territoire ; 1 : îles de la Société ; 2 : Tahiti et Moorea |
| `SCALE_MODE` | 0 : commune ; 1 : indépendantes ; 2 : mixte |
| `ARRANGEMENT` | 0 : colonne à gauche ; 1 : bandeau en bas ; 2 : sur la carte principale, en mer |
| `SEA_OVERFLOW` | En mer : placer dans une colonne à gauche les encarts qui ne tiennent pas (oui par défaut ; sinon l'algorithme échoue) |
| `PAGE_FORMAT` | 0 : A4 ; 1 : A3 ; 2 : carré ; 3 : 16:9 |
| `ORIENTATION` | 0 : paysage ; 1 : portrait |
| `FIT_PAGE` | Ajuster la page au contenu |
| `LANGUAGE` | Langue des cartes : `"fr"` (par défaut) ou `"en"`. Les textes restés aux valeurs par défaut françaises passent dans cette langue |
| `TITLE`, `SOURCES`, `AUTHOR` | Textes ; un auteur vide n'affiche rien |
| `HTML_LABELS` | Titre, sources et auteur en HTML (non par défaut) |
| `LOCK_LAYERS`, `LOCK_STYLES` | Verrouiller les couches visibles, et leurs styles (non par défaut ; sans effet avec `MAP_THEME`) |
| `LEGEND`, `LEGEND_TITLE` | Légende et son titre |
| `LEGEND_LAYERS` | Couches de la légende (toutes les couches vecteur si vide) |
| `MAP_THEME` | Thème de carte (facultatif) |
| `BASEMAP` | Identifiant du fond : `"none"` (aucun, par défaut), `"natural_earth"`, `"plan_ign_vector"`, `"plan_ign_raster"`, `"ign_orthophotos"`, `"carto_positron"`, `"carto_dark_matter"`, `"openstreetmap"`, `"openstreetmap_hot"`, `"opentopomap"`, `"esri_standard"`, `"esri_topo"`, `"esri_terrain"`, `"esri_ocean"`, `"esri_national_geographic"`, `"esri_gray_light"`, `"esri_gray_dark"`, `"esri_satellite"`, `"esri_boundaries_places"`, `"esri_transportation"` |
| `BASEMAP_STYLE` | 0 : gris neutre ; 1 : mer bleutée ; 2 : sombre |
| `OUTPUT_TEMPLATE` | Modèle `.qpt` à enregistrer (facultatif) |

Exemple depuis la console Python :

```python
processing.run(
    "carto_france_outremer:create_layout",
    {
        "NAME": "PAT",
        "CORSICA": 1,
        "SCALE_MODE": 1,
        "FIT_PAGE": True,
        "BASEMAP": "esri_ocean",
        "TITLE": "Projets alimentaires territoriaux",
        "OUTPUT_TEMPLATE": "/tmp/pat.qpt",
    },
)
```

Les avertissements (encart trop petit, territoire non couvert par le fond) s'affichent dans le journal du traitement.

## Limites connues

- **Légende modifiée après coup :** la légende est placée d'après sa taille à la création. Si vous ajoutez des couches ou des classes ensuite, elle s'agrandit vers le haut et peut couvrir une carte. Il suffit alors de la déplacer.
- **Corse rapprochée :** le découpage est calculé pour l'échelle de départ. Si vous changez l'échelle ou la taille de la carte de la Corse après coup, déplacez ou supprimez l'élément « Côte de la Corse », qui sert de découpe.
- **Tuiles raster :** reprojetées dans les SCR locaux, elles peuvent se déformer légèrement, surtout leurs étiquettes.
