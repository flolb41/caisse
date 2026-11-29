# Bar Associatif

Application web de gestion pour un bar associatif, prévue pour une tablette Android tactile et un serveur Django local.

## Stack technique

- Python 3.12+
- Django 5.2
- SQLite pour la version initiale
- Interface responsive en HTML/CSS/JS

## Modules principaux

- Caisse et sessions de caisse
- Produits et catégories
- Stock et mouvements
- Adhérents et ardoises
- Visiteurs non adhérents et suivi des cotisations annuelles
- Bénévoles avec rôles
- Événements
- Fournisseurs et factures
- Comptabilité
- Rapports

## Installation locale (Windows PowerShell)

```bash
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8000
```

## Utilisation

Accéder à l'application depuis le navigateur sur le réseau local, puis se connecter avec le compte administrateur.

À la caisse, sélectionner un adhérent ou un non-adhérent. La cotisation adhérent de 10 € est due une fois par année de validité. Pour un non-adhérent, le droit de visite de 1 € est enregistré une seule fois par personne et par date ; les achats suivants le même jour sont rattachés à la même visite.

Les règlements d’ardoise se saisissent depuis la fiche adhérents, en espèces ou par carte, avec une session de caisse ouverte. Ils diminuent le solde de l’adhérent et sont ajoutés au journal. Les règlements en espèces sont inclus dans le montant théorique de clôture de la caisse.

La page Comptabilité permet d’enregistrer les recettes et dépenses manuelles, de filtrer les écritures par dates et de les exporter en CSV. Les factures fournisseurs sont automatiquement reprises comme dépenses à leur date d’émission ; ne pas les ressaisir comme écritures manuelles évite les doubles comptes. Les ventes, cotisations et droits de visite disposent de leurs propres historiques opérationnels.

Les tickets de grande surface sont enregistrés depuis la page Fournisseurs & achats en ajoutant un fournisseur au nom du magasin, puis les articles, quantités et coûts unitaires du ticket. Chaque ligne augmente le stock et le ticket payé apparaît dans l’historique des factures ; un paiement en espèces est déduit de la caisse ouverte.

Une photo ou un scan du ticket peut être joint à l’achat ou à la facture (image valide, 10 Mo maximum) et reste consultable depuis l’historique des factures.
Les justificatifs sont stockés hors du dossier média public et leur téléchargement nécessite une connexion.

La page Stocks propose aussi un inventaire physique : saisissez la quantité réellement comptée pour que l’application corrige le stock et conserve l’écart dans l’historique des mouvements.

La page Événements permet de créer et modifier les événements, de définir leurs horaires, leur responsable et leur prix de billet ; les dates de début et de fin sont vérifiées avant enregistrement. L’agenda peut être recherché, filtré par statut et parcouru par pages.

Le catalogue permet de rechercher et modifier les produits, et la page Catégories permet de créer et modifier les catégories. Les fournisseurs peuvent également être modifiés ; les factures et mouvements d’historique ne sont pas supprimés depuis l’interface.

### Rôles et accès

Les rôles applicatifs sont contrôlés côté serveur. Les bénévoles peuvent tenir la caisse, consulter les pages opérationnelles et enregistrer les règlements d’ardoise. Ils ne peuvent pas modifier le catalogue, les stocks, les adhérents ou les événements, ni consulter les pages fournisseurs et financières. Les trésoriers accèdent aux fournisseurs, à la comptabilité et aux rapports ; ils peuvent aussi gérer les fournisseurs et annuler une vente, mais pas modifier le catalogue, les stocks, les adhérents ou les événements. Les responsables et administrateurs disposent des droits de gestion opérationnelle et financière. Attribuer les rôles aux comptes nominatifs depuis l’administration Django (`/admin/`, compte `is_staff` requis). Le rôle applicatif ne confère pas à lui seul un accès à l’administration.

Les pages mixtes masquent les actions non autorisées dans l’interface et vérifient également chaque écriture côté serveur. Les comptes et leurs rôles doivent être attribués individuellement avant la mise en service.

## Préparation au déploiement

Les paramètres peuvent être fournis par variables d’environnement :

- `DJANGO_SECRET_KEY` : obligatoire avec `DJANGO_DEBUG=false`. Générer une valeur secrète unique et la conserver hors du code source.
- `DJANGO_DEBUG` : `true` par défaut en local ; mettre `false` en production.
- `DJANGO_ALLOWED_HOSTS` : noms d’hôtes séparés par des virgules, sans schéma HTTP.
- `DJANGO_CSRF_TRUSTED_ORIGINS` : origines HTTPS autorisées, séparées par des virgules (par exemple `https://bar.example.org`).
- `DJANGO_SECURE_SSL_REDIRECT` : activer si Django reçoit directement les requêtes HTTPS. Derrière un proxy TLS, configurer `DJANGO_SECURE_PROXY_SSL_HEADER=true` uniquement si ce proxy fixe et protège `X-Forwarded-Proto`.
- `DJANGO_SECURE_HSTS_SECONDS` : durée HSTS en secondes ; à activer après validation HTTPS.
- `DJANGO_SECURE_HSTS_PRELOAD` : `true` uniquement si la politique HSTS répond aux exigences de préchargement et que le domaine doit être soumis à la liste preload.

Avant le lancement, appliquer les migrations et collecter les fichiers statiques. Vérifier également le catalogue avec `audit_catalog` : cette commande ne modifie rien et signale les noms ressemblant à des données de démonstration ou des doublons possibles.

```powershell
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
python manage.py audit_catalog
```

Le projet utilise SQLite par défaut. Cette configuration vise une instance locale ou un déploiement monoposte avec stockage persistant ; elle n’est pas préparée à plusieurs instances concurrentes. Pour un déploiement multi-utilisateur/multi-instance, configurer une base de données de production, le service de fichiers statiques et la sauvegarde des médias avant mise en service.

#### Sauvegarde et restauration

La commande `backup_database` effectue une copie cohérente en ligne de la base SQLite, refuse d’écraser un fichier existant et vérifie son intégrité. Créer le dossier de sauvegarde au préalable, puis utiliser un nom daté :

```powershell
New-Item -ItemType Directory -Force .\backups
python manage.py backup_database --output ".\backups\bar-2026-11-07.sqlite3"
```

Cette sauvegarde contient des données personnelles et financières : conserver les copies dans un emplacement protégé, séparé du serveur et avec une rétention définie. Les fichiers de `media` (photos produits et justificatifs fournisseurs privés) ne sont pas inclus ; les sauvegarder séparément avec un outil adapté au stockage utilisé. Une sauvegarde n’est considérée fiable qu’après un essai régulier de restauration sur une copie de test, application arrêtée, suivi de `python manage.py check` et d’une vérification des fichiers médias.

#### Vérifications avant ouverture au public

- Nettoyer le catalogue en examinant le rapport `python manage.py audit_catalog` ; il ne supprime et ne désactive aucun article. Vérifier manuellement les références aux ventes, achats et mouvements avant toute correction.
- Créer des comptes nominatifs, attribuer le rôle minimum nécessaire et vérifier les accès avec chaque type de compte.
- Définir l’hébergement, HTTPS, stockage persistant, sauvegarde de la base **et** des médias, puis tester une restauration complète.
- Tester sur la tablette, le réseau, l’imprimante et le terminal de paiement réellement utilisés. Le mode « carte » enregistre un type de règlement ; aucune intégration bancaire ou certification de terminal n’est fournie par cette application.
- Faire confirmer par un professionnel compétent les obligations légales et fiscales applicables à votre structure et à son usage. Les tests logiciels ne constituent ni une certification ni un avis juridique.

La commande `populate_demo_data` est bloquée lorsque `DJANGO_DEBUG=false` et ne définit plus de mot de passe connu pour son compte de démonstration.

## Application Android autonome

Le dossier `android/` contient une application Android qui embarque le code Django, ses templates, ses fichiers statiques et ses dépendances Python. Au premier lancement, l’application extrait le code dans son espace privé, applique les migrations et démarre Django sur une adresse loopback inaccessible depuis le réseau local. L’interface existante s’affiche dans une WebView ; aucun serveur externe ni connexion Internet n’est nécessaire au fonctionnement de l’application installée.

Cette architecture est monoposte : chaque tablette possède sa propre base SQLite, ses comptes et ses justificatifs ; les données ne sont ni partagées ni synchronisées avec l’application Windows ou une autre tablette. La base et les médias restent dans le stockage privé Android et sont supprimés lors de la désinstallation ou de l’effacement des données. Ne désinstallez pas l’application sans avoir organisé une sauvegarde et testé sa restauration. L’APK n’embarque volontairement ni la base de développement `db.sqlite3`, ni les données de démonstration, ni les médias existants. Un compte administrateur doit être créé lors du premier démarrage.

Pour construire l’APK de débogage depuis Windows, installer Android Studio avec Android SDK Platform 35, un JDK 17 ou ultérieur et Python 3.11 disponible pour Gradle/Chaquopy, puis ouvrir le dossier `android/` dans Android Studio et lancer `:app:assembleDebug`. Le fichier attendu est `android/app/build/outputs/apk/debug/app-debug.apk`. Le projet cible les appareils `armeabi-v7a`, `arm64-v8a`, `x86` et `x86_64`, avec Android 8.0 (API 26) ou ultérieur, et couvre donc Android 13+ sur ces ABI. La première compilation nécessite un accès Internet pour télécharger Gradle, les plugins Android et les dépendances Python ; ces éléments sont ensuite intégrés à l’APK.

Le build Android utilise Python 3.11, Django 5.2.19 et Pillow 11.0.0. Python 3.11 est utilisé pour permettre à Chaquopy de prendre en charge les ABI 32 bits ainsi que 64 bits.

La bibliothèque FreeType fournie avec Pillow n’est pas alignée sur des pages mémoire de 16 Ko. Les appareils Android 15/16 configurés en pages de 16 Ko nécessitent donc un essai sur l’appareil cible ; leur compatibilité complète n’est pas garantie par le build actuel.

Le SDK Android et Gradle ne sont pas inclus dans le dépôt. La compilation et le test sur la tablette cible restent indispensables avant utilisation réelle. Le projet source Android n’est pas une certification réglementaire, une intégration de terminal bancaire ou un dispositif d’impression spécialisé.

## Cartes cadeau

L'application permet de vendre et d'accepter des cartes cadeau.

### Vente de cartes cadeau

Depuis l'écran de caisse, saisissez un montant (entre 5 € et 500 €) dans le formulaire "Vendre une carte cadeau" et ajoutez-la au panier. Une carte cadeau avec un code unique (format XXXX-XXXX-XXXX-XXXX) est générée et liée à la vente. Elle peut être gérée depuis l'administration Django (`/admin/giftcards/giftcard/`).

### Utilisation d'une carte cadeau

Lors d'une vente, sélectionnez "Carte cadeau" comme moyen de paiement et saisissez le code de la carte. Vous pouvez utiliser une partie ou la totalité du solde disponible ; le solde restant peut être complété par un autre moyen de paiement (espèces, carte bancaire, ardoise pour les adhérents). Le solde de la carte est automatiquement mis à jour et chaque utilisation est tracée dans l'historique des transactions.

En cas d'annulation d'une vente payée (partiellement ou totalement) par carte cadeau, le solde de la carte est recrédité et la carte redevient active si elle était entièrement consommée.

### Export comptable (FEC)

Depuis la page Comptabilité, vous pouvez exporter le **FEC** (Fichier des Écritures Comptables) au format attendu par l'administration fiscale (DGFiP) pour une période donnée. Il reprend les ventes de caisse, les achats fournisseurs et les écritures manuelles.

### Ticket de caisse

Après chaque vente, un ticket de caisse imprimable s'affiche automatiquement avec le détail des articles, le total, le moyen de paiement et la monnaie rendue. Il est accessible depuis l'URL du ticket ou réimprimable à la demande.

## Limites connues

- Les pages fournisseurs et catégories permettent l’édition, mais pas la suppression afin de préserver les relations avec les achats et produits.
- La configuration inclut les principaux réglages Django sensibles, mais la mise en service réelle (serveur WSGI/ASGI, TLS, base de production, fichiers statiques, sauvegardes et tests tactiles sur la tablette cible) doit être réalisée et vérifiée pour l’environnement d’hébergement choisi.
- L’application ne fournit pas de certification de logiciel de caisse, d’intégration de paiement bancaire ou de pilote d’imprimante dédié.
