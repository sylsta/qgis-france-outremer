# Réglages

Les options d'une carte se règlent dans la fenêtre du plugin, décrite dans le [guide](guide.md). Les réglages du plugin lui-même sont dans les options de QGIS : menu *Préférences > Options…*, page **Carto France (hexagonale, DROM & COM)**. Le menu du plugin y mène aussi.

![La page du plugin dans les options de QGIS](../static/screenshots/fr/settings-window.png)

- **Aide** ouvre cette documentation, et **Signaler un problème** ouvre un ticket sur GitHub.
- **Mode débogage** écrit plus de détails dans le journal des messages de QGIS. Activez-le seulement pour chercher la cause d'un problème, car il ralentit le plugin.
- **Rétablir les paramètres par défaut** remet ces réglages à zéro.

## Variable d'environnement

Le mode débogage peut aussi être fixé par une variable d'environnement. Un service informatique peut ainsi le régler pour plusieurs postes, par exemple avec [QGIS Deployment Toolbelt](https://qgis-deployment.github.io/qgis-deployment-toolbelt-cli/jobs/environment_variables.html).

| Réglage | Variable d'environnement | Valeur par défaut |
|---|---|---|
| Mode débogage | `QGIS_CARTO_FRANCE_OUTREMER_DEBUG_MODE` | `False` |

- **Pour un profil QGIS :** *Préférences > Options… > Système > Environnement*.
- **Pour une seule session, sous Linux ou macOS :** `QGIS_CARTO_FRANCE_OUTREMER_DEBUG_MODE=true qgis` dans un terminal.
- **Pour toutes vos sessions, sous Linux :** ajoutez `export QGIS_CARTO_FRANCE_OUTREMER_DEBUG_MODE="true"` à votre fichier `.profile`.
- **Sous Windows :** cherchez « variables d'environnement » dans le menu Démarrer.
