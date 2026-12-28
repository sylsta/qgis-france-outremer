# {{ title }}

Ce plugin QGIS crée en quelques clics une mise en page de la France métropolitaine avec ses territoires d'outre-mer (DROM et COM) en encarts. Chaque carte est dans la projection locale de son territoire, avec une emprise et une échelle réglées automatiquement. La page a un titre, une légende et une ligne de sources, où l'attribution du fond de carte est ajoutée automatiquement.

![Une mise en page créée par le plugin : la France métropolitaine et les cinq DROM en encarts sur la mer (données fictives)](static/screenshots/fr/layout-sea-page.png)

## Par où commencer

- [Installer le plugin](usage/installation.md) dans QGIS.
- [Créer une première carte](usage/premiere_carte.md), pas à pas.
- [Le guide d'utilisation](usage/guide.md) décrit chaque option de la fenêtre et l'algorithme Processing.
- Une question ou un problème ? [Ouvrez un ticket](https://github.com/sylsta/qgis-france-outremer/issues) sur GitHub.

## En bref

| | |
|---|---|
| Version | {{ release_version }} |
| QGIS | à partir de {{ qgis_version_min }}, QGIS 4 compris |
| Licence | GPLv2+ |
| Auteur | {{ author }} |
| Code source | {{ repo_url }} |
| Documentation mise à jour le | {{ date_update }} |

```{toctree}
---
caption: Utilisation
maxdepth: 1
---
Installation <usage/installation>
Première carte <usage/premiere_carte>
usage/guide
usage/settings
```

```{toctree}
---
caption: Développement
maxdepth: 1
---
development/conception
development/code_of_conduct
development/contribute
development/environment
development/documentation
development/translation
development/packaging
development/testing
development/history
```
