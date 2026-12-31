# Décisions

Un choix par ligne : le choix, sa raison, l'écart éventuel avec le cahier des charges.

## Données
- **Un seul fichier Parquet, trié, écrit après le calcul Spark** : Spark nomme ses fichiers au hasard, donc l'empreinte DVC changerait à chaque exécution.
- **Doublons retirés sur tout le jeu, pas partie par partie** : aucun texte ne peut être commun à l'entraînement et au test.
- **Stockage DVC dans un volume Docker (`/stockage`)** : hors du dépôt Git comme demandé, sans rien écrire ailleurs sur la machine.
- **Étiquettes récentes versionnées dans un dépôt DVC sans Git, sur le volume `/etat`** : un réentraînement ne modifie pas le dépôt. L'empreinte est gardée dans le run MLflow.
- **Pas de Spark dans le réentraînement** : les textes récents ont déjà été nettoyés par le flux, avec la même fonction.

## Modèle
- **Recette retenue** (casse et ponctuation gardées, mots 1 à 3) au lieu du modèle du cahier (minuscules, mots 1 à 2), qui reste dans la comparaison.
- **`random_state=42` ajouté à liblinear** : sinon deux entraînements donnent des chiffres légèrement différents.
- **Optuna ne remplace la recette que si le gain dépasse l'écart-type entre plis** : un gain plus petit est du bruit.
- **Seuls les modèles promus entrent au registre MLflow** : v1, v2 et v3 sont exactement ceux qui ont servi. Les refusés restent des runs, avec leur raison.
- **Motifs tirés des seuls n-grammes de mots** : un morceau de quatre lettres n'explique rien à un modérateur.

## Flux
- **Déclenchement toutes les 2 secondes** au lieu de 5 : la barre du délai p95 est passée à 3 s.
- **La tâche qui note écrit aussi dans MySQL** (`mapInPandas` seul, au lieu de `mapInPandas` puis `foreachPartition`) : les lignes ne repassent pas par Java, le débit y gagne. L'écriture par clé garde la garantie sans doublon.
- **`Vectoriseur`, un `TfidfVectorizer` accéléré** : même résultat que scikit-learn, vérifié par un test. Sans lui, la barre de 1 200 avis/s et celle des 60 s étaient hors de portée sur ce processeur.
- **Le flux des rafales lit 4 000 avis au plus par lot** : après une panne, le scoring rattrape son retard en premier.
- **Délai mesuré jusqu'au dernier COMMIT du lot**, pas à l'heure du score : c'est la mesure la plus sévère.
- **`make derive` envoie 10 avis par seconde** au lieu de 20 : à 20, le stock de vrais avis jamais vus serait épuisé avant l'arrivée de v2, et les fausses alertes ne seraient plus mesurables. Le délai, lui, est mesuré à 20.
- **Les vrais avis du flux sont partagés** : 800 pour le mode normal, le reste pour la dérive, qui en consomme plus.
- **Le générateur reprend sa série là où elle s'est arrêtée** : relancer `make normal` ne réutilise aucun identifiant.
- **Un compte MySQL par usage** : la table `verite` n'est lisible que par le modérateur (exigence D5 garantie par la base).

## Dérive et orchestration
- **1 500 étiquettes au premier réentraînement, puis 2 000 de plus** au lieu de 1 000.
- **La relecture à 100 % reprend après la première promotion, jusqu'aux 2 000 étiquettes suivantes** ; ensuite, retour à 10 %.
- **Distance de Wasserstein imposée à Evidently** : à 1 000 lignes de référence ou moins, donc après chaque promotion, il passerait à un test statistique dont la p-valeur se lit à l'envers.
- **L'essai de l'alerte est aussi fait avec une référence de 1 000 avis**, retirée au sort pour chaque fenêtre : avec un seul tirage, le résultat dépendrait trop du hasard.
- **La fenêtre ne compte que les avis notés par la version en service** : mélanger les scores de deux modèles créerait une fausse dérive.
- **La nouvelle référence exclut les avis appris** : le modèle est trop sûr de lui sur ceux-là. Elle est rangée avec le modèle dans MLflow.
- **La promotion initiale ne suspend pas les alertes** : la pause de 30 minutes vise les promotions qui suivent un réentraînement.
- **Le réentraînement de nuit exige 1 500 étiquettes nouvelles**, sinon il s'arrête proprement.
- **Détection en direct pondérée** : un avis relu parmi les 10 % au hasard compte pour dix, sinon la détection serait surestimée.
- **Airflow sur SQLite, en `standalone`, sans connexion** : une seule machine, ports ouverts sur 127.0.0.1 seulement.

## Mesures
- **Nouveaux bots détectés : mesurés sur les textes sans étiquette au moment de la dernière promotion.** Plus tard, le modérateur relit tous les avis signalés ; ne garder que les textes jamais étiquetés à la fin reviendrait à ne garder que les ratés du modèle.
- **Le verdict « sous 60 s » se compte jusqu'au premier avis noté par la nouvelle version**, pas jusqu'à la promotion dans MLflow.
- **Les avis des essais techniques** (délai, débit, pannes) portent des graines à part et ne sont jamais étiquetés.

## Soutenance
- **`make soutenance` repart d'une copie des volumes (`data/depart.tar`)**, prise quand la version 1 vient d'entrer en service : la préparation n'est faite qu'une fois, et MLflow garde Optuna et la comparaison. Le trafic, l'alerte et les réentraînements, eux, ont vraiment lieu.
- **L'état qui a donné les mesures publiées est gardé dans `data/preuves.tar`** : le rapport cite ses trois runs MLflow, qu'une remise à zéro effacerait.
- **Une page s'ouvre quand son événement est en base, pas à heure fixe** : l'écran ne peut pas annoncer une alerte qui n'a pas eu lieu.
