# Carto France Outre-mer (DROM & COM) - plugin QGIS

[![Linter](https://github.com/sylsta/qgis-france-outremer/actions/workflows/linter.yml/badge.svg)](https://github.com/sylsta/qgis-france-outremer/actions/workflows/linter.yml)
[![Tester](https://github.com/sylsta/qgis-france-outremer/actions/workflows/tester.yml/badge.svg)](https://github.com/sylsta/qgis-france-outremer/actions/workflows/tester.yml)
[![Package & Release](https://github.com/sylsta/qgis-france-outremer/actions/workflows/package_and_release.yml/badge.svg)](https://github.com/sylsta/qgis-france-outremer/actions/workflows/package_and_release.yml)
[![Documentation](https://readthedocs.org/projects/qgis-france-outremer/badge/?version=latest)](https://qgis-france-outremer.readthedocs.io/)

[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Imports: isort](https://img.shields.io/badge/%20imports-isort-%231674b1?style=flat&labelColor=ef8336)](https://pycqa.github.io/isort/)
[![flake8](https://img.shields.io/badge/linter-flake8-green)](https://flake8.pycqa.org/)
[![pylint](https://img.shields.io/badge/linter-pylint-yellowgreen)](https://pylint.readthedocs.io/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)

Plugin QGIS qui crée en quelques clics une mise en page de la France métropolitaine avec ses territoires d'outre-mer (DROM et COM) en encarts. Chaque carte est dans la projection locale de son territoire, avec une emprise et une échelle réglées automatiquement. La page a un titre, une légende et une ligne de sources, où l'attribution du fond de carte est ajoutée automatiquement.

![Une mise en page créée par le plugin : la France métropolitaine, la Corse rapprochée et les cinq DROM en encarts sur la mer (données fictives)](docs/static/screenshots/fr/layout-sea-page.png)

> **État du projet :** version 1.0.0, la première. Une question ou un problème : [ouvrez un ticket](https://github.com/sylsta/qgis-france-outremer/issues).

## Fonctionnalités

- **Territoires :** la métropole, les 5 DROM et les COM (Saint-Pierre-et-Miquelon, Saint-Martin et Saint-Barthélemy, Wallis-et-Futuna, Polynésie française, Nouvelle-Calédonie), dans l'ordre de votre choix. La Corse est à sa place, rapprochée du continent ou dans un encart.
- **Projection :** chaque encart est dans son SCR local (Lambert-93, RGAF09 / UTM 20N, RGFG95 / UTM 22N…).
- **Trois modes d'échelle :**
  - commune, avec toutes les cartes à la même échelle et une seule barre d'échelle ;
  - indépendante, avec une barre d'échelle par encart ;
  - mixte.
- **Dispositions et formats :** encarts en colonne, en bandeau ou en mer, sur la carte principale ; formats A4, A3, carré et 16:9.
- **Habillage :** titre, légende filtrée, sources et auteur, en HTML si besoin, en français ou en anglais.
- **Fonds de carte :** Natural Earth, IGN (Géoplateforme), OpenStreetMap, CARTO, OpenTopoMap et Esri, avec l'attribution écrite automatiquement dans les sources.
- **Préréglages :** des jeux d'options enregistrés, à partager en JSON.
- **Sorties :** une mise en page dans le projet, un export en modèle .qpt, et l'algorithme Processing « Créer une mise en page France et outre-mer », utilisable en modèle, par lot ou en script.

![La fenêtre du plugin, onglet Territoires](docs/static/screenshots/fr/tab-territories-window.png)

La [documentation](https://qgis-france-outremer.readthedocs.io/) montre comment créer [une première carte](https://qgis-france-outremer.readthedocs.io/fr/latest/usage/premiere_carte.html) et décrit [chaque option](https://qgis-france-outremer.readthedocs.io/fr/latest/usage/guide.html). Les choix techniques sont dans la [conception](docs/development/conception.md).

## Compatibilité

- QGIS 3.40 LTR et versions suivantes, y compris QGIS 4.x (Qt6).
- Licence : [GPLv2+](LICENSE).

## Installation

Dans QGIS, menu *Extensions > Installer/Gérer les extensions…*, cherchez « Carto France Outre-mer » et cliquez sur **Installer l'extension**. La [documentation](https://qgis-france-outremer.readthedocs.io/) décrit aussi l'installation de la version de développement.

## Développement

La structure du dépôt suit le [QGIS Plugin Templater](https://oslandia.gitlab.io/qgis/template-qgis-plugin/) d'Oslandia (variante GitHub).

- **Code :** dossier [`carto_france_outremer/`](carto_france_outremer/).
- **Documentation :** Sphinx et MyST, dossier [`docs/`](docs/), publiée sur [Read the Docs](https://qgis-france-outremer.readthedocs.io/).
- **Tests :** `tests/unit` pour les tests sans QGIS, `tests/qgis` pour ceux qui ont besoin de QGIS.
- **Qualité :** Black, isort, Ruff, Flake8 et PyLint ([`linters/pylintrc`](linters/pylintrc)), appliqués par pre-commit.
- **PyCharm :** le dossier `.idea/` partage le style de code, le profil d'inspections, les outils externes Flake8 et PyLint, et les configurations d'exécution des tests. Les réglages propres à chaque poste, comme l'interpréteur, ne sont pas versionnés.

Mise en place de l'environnement : voir [docs/development/environment.md](docs/development/environment.md), puis :

```sh
python -m pip install -U -r requirements/development.txt
pre-commit install
pre-commit run -a
```

### Intégration et publication continues

- **Linter :** Flake8, plus le vérificateur de compatibilité PyQGIS 4.
- **Tester :** les tests unitaires, puis les tests QGIS dans les images Docker `qgis/qgis` : 3.40 (version minimale), `stable` (dernière version publiée, QGIS 4.x) et `latest` (version en développement, à titre d'avertissement : un échec n'y bloque pas).
- **Package & Release :** un paquet à chaque commit sur `main`. À chaque tag, une release GitHub et la publication sur plugins.qgis.org, seulement si les tests passent et si le `CHANGELOG.md` a une section pour cette version.
- **Documentation :** construite et publiée par Read the Docs à chaque commit sur `main` et à chaque tag.
- **Development repository :** GitHub Pages garde le paquet de la version de développement et son `plugins.xml`, et renvoie les anciennes adresses de la documentation vers Read the Docs.

La publication sur plugins.qgis.org demande d'enregistrer les identifiants OSGeo comme secrets du dépôt, sous les noms `OSGEO_USER_NAME` et `OSGEO_USER_PASSWORD`. Pour la version de développement, la source de GitHub Pages doit être réglée sur « GitHub Actions ».

## Auteur

Sylvain Théry - CNRS - UMR 5281 ART-Dev - <sylvain.thery@cnrs.fr>
