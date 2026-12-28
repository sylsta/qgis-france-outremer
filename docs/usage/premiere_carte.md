# Première carte

Cette page crée une carte des données de votre projet, avec les cinq DROM en encarts. Il faut un projet ouvert avec au moins une couche, dans n'importe quel SCR. Les données des captures sont fictives.

## 1. Ouvrez la fenêtre du plugin

Menu *Extensions > Carto France (hexagonale, DROM & COM) > Créer une mise en page…*, ou le bouton du plugin dans sa barre d'outils.

![Le menu du plugin dans le menu Extensions, et sa barre d'outils](../static/screenshots/fr/menu.png)

## 2. Choisissez les territoires

Dans l'onglet **Territoires**, cochez les territoires à montrer en encarts : les cinq DROM le sont déjà. Choisissez aussi la place de la Corse. « Rapprochée du continent » donne une carte de l'Hexagone plus grande.

![La fenêtre du plugin dans QGIS, onglet Territoires](../static/screenshots/fr/tab-territories.png)

## 3. Choisissez l'échelle et la disposition

Dans l'onglet **Échelle et disposition** :

- pour lire chaque île, prenez les **échelles indépendantes** ;
- pour comparer les tailles, prenez l'**échelle commune** : les petites îles deviennent alors minuscules ;
- placez les encarts en colonne, en bandeau, ou **sur la carte principale, en mer**, comme ici.

![L'onglet Échelle et disposition](../static/screenshots/fr/tab-scale-window.png)

## 4. Écrivez les textes et réglez la légende

Dans l'onglet **Habillage**, saisissez le titre, les sources et l'auteur, puis cochez les couches à montrer dans la légende.

![L'onglet Habillage](../static/screenshots/fr/tab-texts-window.png)

## 5. Choisissez un fond de carte

Dans l'onglet **Fond de carte**, dépliez la liste. Natural Earth convient bien à une carte thématique : il est téléchargé une seule fois, puis fonctionne sans connexion. L'attribution du fond est ajoutée à vos sources.

![La liste des fonds de carte](../static/screenshots/fr/basemaps-window.png)

## 6. Créez la mise en page

Cliquez sur **Créer la mise en page**. Elle est ajoutée au projet et s'ouvre dans le composeur de QGIS, où tout reste modifiable.

![La mise en page ouverte dans le composeur](../static/screenshots/fr/layout-sea.png)

## 7. Exportez la carte

Dans le composeur, le menu *Mise en page* exporte la carte en image, en SVG ou en PDF.

## Pour aller plus loin

- Pour refaire la même carte plus tard, enregistrez vos choix dans un [préréglage](guide.md#préréglages).
- Pour changer une carte, une échelle ou un encart après coup, voyez [Après la création](guide.md#après-la-création).
- Pour créer des cartes en série, utilisez l'[algorithme Processing](guide.md#algorithme-processing).
