# ARMA — Optimisation de la collecte avec Valhalla
pour ayman assamar

Réécriture du [projet d'origine d'Aymane Amr](https://github.com/aymaneaamr/camion-arma), sans Streamlit. Flask + Google OR-Tools + Valhalla + Leaflet. Interface française. Aucun compte ni clé API de routage nécessaires en auto-hébergement.

## Démarrage local Windows (uv + Docker Desktop)

Prérequis : `uv`, Docker Desktop démarré en mode conteneurs Linux (WSL2), Internet lors de la première installation, espace disque pour les données et les graphes routiers.

Ouvrir PowerShell à la racine de ce projet :

```powershell
docker compose up -d valhalla
docker compose logs -f valhalla
```

Au premier lancement, Valhalla télécharge l'extrait OpenStreetMap du Maroc et construit les graphes routiers. Le fichier PBF et les graphes restent dans le volume Docker `valhalla-data`. Cette opération dépend de la mémoire, du CPU et du débit disponibles. Ne pas interrompre la construction. `Ctrl+C` quitte uniquement le suivi des logs. Vérifier ensuite le service :

```powershell
Invoke-RestMethod http://localhost:8002/status
```

Test réel d'un trajet (les coordonnées sont des exemples) :

```powershell
$body = @{costing='truck'; units='kilometers'; locations=@(@{lat=33.5869;lon=-7.632},@{lat=33.5917;lon=-7.678})} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Uri http://localhost:8002/route -Method Post -ContentType 'application/json' -Body $body
```

Dans PowerShell, lancer l'application :

```powershell
uv run --python 3.12 --with-requirements requirements.txt python app.py
```

Ouvrir http://localhost:8000. Le mode Valhalla poids lourd est sélectionné par défaut. Le serveur Python contacte `http://127.0.0.1:8002`. Le bouton Calculer ne produit pas d'estimation silencieuse lorsque Valhalla est indisponible.

Autre possibilité : `START.bat` lance le moteur Docker et l'application uv ; il ne bloque pas jusqu'à la fin de la construction initiale. Attendre un résultat positif du test de trajet avant de calculer. `STOP-VALHALLA.bat` arrête le moteur. Fermer le terminal Python pour arrêter Flask.

Pour exécuter les deux services dans Docker, sans uv :

```powershell
docker compose --profile full up -d --build
```

Arrêt : `docker compose --profile full down` (conserve le volume). Ne pas utiliser `down -v` sauf pour supprimer les données et reconstruire le graphe. Les graphes sont réutilisés sans mise à jour automatique dans la configuration fournie. Pour rafraîchir, arrêter le moteur, sauvegarder les données si nécessaire, puis reconstruire avec un nouveau volume.

## Railway (deux services)

1. Créer un dépôt GitHub contenant le contenu du ZIP. Créer un projet Railway dans un environnement récent (réseau privé IPv4/IPv6).
2. Ajouter un service nommé `valhalla` à partir de l'image Docker publique `ghcr.io/valhalla/valhalla-scripted:latest`. Monter un volume persistant à `/custom_files`. Configurer les variables suivantes :

| Variable | Valeur |
|---|---|
| `tile_urls` | `https://download.geofabrik.de/africa/morocco-latest.osm.pbf` |
| `server_threads` | `2` |
| `use_tiles_ignore_pbf` | `True` |
| `build_elevation` | `False` |
| `build_transit` | `False` |
| `serve_tiles` | `True` |

Le service écoute sur 8002 ; ne pas lui générer de domaine public. Surveiller les logs et dimensionner CPU, RAM et volume en fonction de la construction du graphe. Pas de limite chiffrée garantie ici. L'image `latest` est volontairement non figée ; pour une mise en production reproductible, choisir et tester un tag ou digest publié.

3. Ajouter le service web depuis votre dépôt GitHub. Le Dockerfile lance Gunicorn sur `$PORT`. Définir `VALHALLA_URL=http://valhalla.railway.internal:8002` (adapter au nom du service). Définir le healthcheck sur `/health` et générer un domaine public pour le service web seulement. `/health` indique que Flask est vivant, pas que Valhalla a terminé sa construction. Tester une tournée sur l'exemple après démarrage du moteur.
4. Le déploiement Railway nécessite des ressources facturées pour les deux services et le volume. Ajouter authentification, contrôle d'accès et limitation de requêtes avant une exposition publique en production.

Références : [image officielle Valhalla](https://github.com/valhalla/valhalla/tree/master/docker), [Geofabrik Maroc](https://download.geofabrik.de/africa/morocco.html), [API matrice](https://valhalla.github.io/valhalla/api/matrix/), [réseau privé Railway](https://docs.railway.com/networking/private-networking), [volumes Railway](https://docs.railway.com/volumes).

## Fonctionnement

- Import CSV/XLS/XLSX, édition des bacs, exemple Casablanca, export CSV. Limites : 2 Mo, 200 lignes. Données non persistées dans Flask ; rechargement de page réinitialise l'état.
- Valhalla construit une matrice dirigée distance (mètres) et durée (secondes) avec le profil camion. OR-Tools minimise d'abord le nombre de voyages puis la distance routière ou la durée estimée. Recherche bornée à 10 s, sans garantie d'optimalité globale. Le regroupement initial réalisable sert de secours pour le solveur, sans changer le moteur de routage.
- La capacité utile est distincte du poids total en charge. Le profil utilise un poids total constant et une charge par essieu maximale (choix conservateur) sur tous les trajets. Vérifier les valeurs d'exemple selon le camion réel. Charges arrondies par excès au kg pour éviter la surcharge ; capacité arrondie par défaut.
- Priorité 1 avant priorité 2 dans chaque voyage ; pas d'ordre global absolu entre tous les voyages. Bacs indivisibles. Retour au dépôt entre voyages.
- Les géométries polyline6 de l'API route sont décodées en coordonnées et affichées. Les distances/durées affichées sont les résumés des trajets effectivement reconstruits, qui peuvent différer de la matrice utilisée pendant l'optimisation (coûts, demi-tours et jonction des étapes). Valhalla choisit des chemins selon son modèle de coût camion, pas nécessairement le chemin de distance minimale au sens strict.
- Matrice par blocs de 20×20, géométries par blocs de 15 points avec recouvrement. Si une paire est inaccessible, le calcul s'arrête et identifie la paire : pas d'arc fictif. Délai global de routage visé 150 s, timeout HTTP par requête 30 s. Les très grandes instances peuvent dépasser le budget ou les limites du moteur ; réduire le jeu de données. Le délai réseau n'est pas une garantie temps réel.
- Estimation Haversine disponible uniquement par sélection explicite. Elle ne respecte pas le réseau routier et utilise la vitesse moyenne saisie. En Valhalla, la vitesse de conduite est issue du modèle routier, pas de ce réglage.
- Données OSM potentiellement incomplètes : restrictions non cartographiées, accès aux bacs, travaux, demi-tours, circulation et limites opérationnelles à vérifier sur le terrain. Pas de temps de collecte/déchargement ni de trafic temps réel.
- Routage et calcul locaux sans Internet après installation et construction des graphes. Le fond de carte Leaflet/OSM en ligne requiert Internet. Si Leaflet n'est pas chargé, un tracé SVG local sans fond cartographique est disponible ; si seules les tuiles sont indisponibles, Leaflet conserve les tracés sur un fond vide. Aucun paquet de tuiles hors ligne n'est inclus. Respecter les conditions d'utilisation des tuiles OSM.

## Tests

```powershell
uv run --python 3.12 --with-requirements requirements.txt python -m unittest discover -s tests -v
```

À la livraison : 14 tests réussis, 5 ignorés (Flask/OR-Tools indisponibles dans l'environnement de préparation). Les tests Valhalla simulent les réponses HTTP : matrice dirigée, découpage, géométrie, coûts, erreurs et absence de substitution silencieuse. Syntaxe Python et JavaScript vérifiée. Aucun lancement réel de Docker/Valhalla, aucun rendu navigateur et aucun déploiement Railway vérifiés dans l'environnement de préparation. Tester avec le moteur réel avant exploitation.
