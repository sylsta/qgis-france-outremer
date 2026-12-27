# Ta première carte

Cette page crée une carte des données de ton projet, avec les cinq DROM en encarts. Il faut un projet ouvert avec au moins une couche, dans n'importe quel SCR. Les données des captures sont fictives.

## 1. Ouvre la fenêtre du plugin

Menu *Extensions > Carto France Outre-mer (DROM & COM) > Créer une mise en page…*, ou le bouton du plugin dans sa barre d'outils.

![Le menu du plugin dans le menu Extensions, et sa barre d'outils](../static/screenshots/fr/menu.png)

## 2. Choisis les territoires

Dans l'onglet **Territoires**, coche les territoires à montrer en encarts : les cinq DROM le sont déjà. Choisis aussi la place de la Corse. « Rapprochée du continent » donne une carte de la métropole plus grande.

![La fenêtre du plugin dans QGIS, onglet Territoires](../static/screenshots/fr/tab-territories.png)

## 3. Choisis l'échelle et la disposition

Dans l'onglet **Échelle et disposition** :

- pour lire chaque île, prends les **échelles indépendantes** ;
- pour comparer les tailles, prends l'**échelle commune** : les petites îles deviennent alors minuscules ;
- place les encarts en colonne, en bandeau, ou **sur la carte principale, en mer**, comme ici.

![L'onglet Échelle et disposition](../static/screenshots/fr/tab-scale-window.png)

## 4. Écris les textes et règle la légende

Dans l'onglet **Habillage**, saisis le titre, les sources et l'auteur, puis coche les couches à montrer dans la légende.

![L'onglet Habillage](../static/screenshots/fr/tab-texts-window.png)

## 5. Choisis un fond de carte

Dans l'onglet **Fond de carte**, déplie la liste. Natural Earth convient bien à une carte thématique : il est téléchargé une seule fois, puis fonctionne sans connexion. L'attribution du fond est ajoutée à tes sources.

![La liste des fonds de carte](../static/screenshots/fr/basemaps-window.png)

## 6. Crée la mise en page

Clique sur **Créer la mise en page**. Elle est ajoutée au projet et s'ouvre dans le composeur de QGIS, où tout reste modifiable.

![La mise en page ouverte dans le composeur](../static/screenshots/fr/layout-sea.png)

## 7. Exporte la carte

Dans le composeur, le menu *Mise en page* exporte la carte en image, en SVG ou en PDF.

## Pour aller plus loin

- Pour refaire la même carte plus tard, enregistre tes choix dans un [préréglage](guide.md#préréglages).
- Pour changer une carte, une échelle ou un encart après coup, vois [Après la création](guide.md#après-la-création).
- Pour créer des cartes en série, utilise l'[algorithme Processing](guide.md#algorithme-processing).
