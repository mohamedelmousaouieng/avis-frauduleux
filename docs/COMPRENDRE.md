# Comprendre le projet pour le défendre

Les chiffres de cette page sont injectés depuis `resultats/` par `make rapport`.

## L'idée en une minute

Un modèle apprend à reconnaître les faux avis de GPT-2. Il marche bien : F1 de <!--=f1_1-->0,935<!--/-->. Puis les bots
passent à DeepSeek, et il n'en voit plus que <!--=bots_1-->3,0 %<!--/-->. Personne ne s'en aperçoit, car les vrais clients ne
sont pas plus accusés qu'avant. Le projet montre comment s'en rendre compte tout seul, réapprendre et changer de modèle
sans arrêter le flux.

## Parcours de lecture, environ une heure

Suis un avis, puis suis la boucle.

1. `avis/config.py` : tous les réglages, au même endroit.
2. `avis/nettoyage.py` : `nettoyer` et `couper`, utilisées à l'entraînement **et** dans le flux. `repartir` fait le découpage par groupe.
3. `flux/generateur.py` : `suite` fabrique les avis, `envoyer` les met dans Kafka.
4. `flux/scoring.py` : `main` ouvre le flux, `traiter` s'exécute à chaque lot.
5. `flux/notation.py` : ce que fait un worker Spark, noter puis écrire.
6. `avis/modele.py` : `creer_modele`, `seuil_conforme`, `motifs`. La classe `Vectoriseur` est une optimisation : lis-la en dernier.
7. `flux/moderateur.py` : qui est relu, et avec quel rôle.
8. `avis/derive.py` : `surveiller` mesure et décide, `campagne` dit où en est la relecture.
9. `dags/` : deux fichiers courts, qui ne font qu'enchaîner des commandes.
10. `avis/entrainement.py`, puis `avis/gate.py` : fabriquer un candidat, puis le juger.

## Vingt questions probables

**1. Pourquoi le F1 et pas l'exactitude ?**
Il punit à la fois les faux manqués et les clients accusés à tort. Tout déclarer faux donne déjà
<!--=f1_naif-->0,67<!--/--> : c'est le plancher à battre. → `avis/modele.py`, `mesurer`

**2. Pourquoi TF-IDF et régression logistique, et pas un réseau de neurones ?**
C'est le modèle du sujet, il tient <!--=debit-->1 568<!--/--> avis par seconde sur un portable, et chaque score s'explique par
des expressions. Un réseau de neurones aurait le même problème face à un nouveau générateur. → `avis/modele.py`, `creer_modele`

**3. Qu'est-ce qui améliore ton modèle par rapport au TF-IDF classique ?**
Garder les majuscules et la ponctuation, et compter les suites de trois mots. Le F1 passe de <!--=f1_mots-->0,890<!--/--> avec des
mots seuls à <!--=f1_1-->0,935<!--/-->. → `avis/comparaison.py`, `resultats/comparaison.json`

**4. Pourquoi couper chaque avis à sa dernière phrase complète ?**
Les faux de GPT-2 sont tronqués. Sans la coupe, le modèle apprend « texte tronqué = faux » : son score monte, mais il n'a
rien appris du style. → `avis/nettoyage.py`, `couper`

**5. Comment évites-tu la fuite de données ?**
Le découpage se fait par `source_group` : un vrai avis et le faux écrit à partir de lui restent dans la même partie. Les
doublons sont retirés sur tout le jeu, et Pandera refuse un texte présent dans deux parties. → `avis/schema.py`, `valider`

**6. Comment est fixé le seuil ?**
C'est le quantile à 95 % des scores de vrais avis jamais appris (prédiction conforme). En moyenne, au plus 5 % des vrais
avis le dépassent. Un second seuil, à 1 %, sépare « modérer » et « bloquer ». → `avis/modele.py`, `seuil_conforme`

**7. Que garantit exactement ce seuil ?**
Une moyenne, à condition que les vrais clients ne changent pas de style. Sur un jeu donné, on peut avoir un peu plus ou un
peu moins : <!--=fausses_1-->5,5 %<!--/--> pour v1 sur le test. Il ne garantit rien sur la détection des bots.

**8. Pourquoi Kafka ?**
Il découple l'envoi du scoring et garde les messages. Si Spark tombe, les avis attendent et rien n'est perdu. La clé est le
compte, donc les avis d'un même auteur restent dans l'ordre. → `flux/generateur.py`, `envoyer`

**9. Comment garantis-tu zéro perte et zéro doublon ?**
Spark note dans son checkpoint les positions lues dans Kafka. Après un arrêt brutal, il rejoue le dernier lot. L'écriture se
fait par clé, donc rejouer un avis réécrit la même ligne. → `avis/base.py`, `ecrire` ; `scripts/mesures.py`, `panne`

**10. Est-ce du « exactly once » ?**
Le traitement est « au moins une fois », et l'écriture par clé rend le résultat équivalent à « exactement une fois ».

**11. Comment le modèle change-t-il sans redémarrage ?**
À chaque lot, le pilote Spark demande à MLflow quelle version porte l'alias `@production`. Si elle a changé, les workers la
chargent. La table `lots` prouve qu'un même lancement a servi plusieurs versions. → `flux/scoring.py`, `ModeleEnService`

**12. Comment détectes-tu la dérive sans connaître la vérité ?**
Evidently compare la distribution du score, de la note et de sept mesures du texte entre les 1 000 derniers avis et une
référence. Moins de scores élevés suffit à alerter. → `avis/derive.py`, `comparer`

**13. Pourquoi un seuil de 0,2 et pas la valeur par défaut ?**
À 0,1, une simple variation de la part de faux déclenche l'alerte. À 0,2 : <!--=normales-->0 sur 60<!--/--> fenêtres normales en
alerte, <!--=derivees-->49 sur 60<!--/--> quand la moitié des avis a dérivé. Avec une
référence de 1 000 avis, comme après une promotion : <!--=normales_promotion-->0 sur 60<!--/--> et <!--=derivees_promotion-->50 sur 60<!--/-->.
La méthode de calcul est fixée dans le code, car à 1 000 lignes ou moins Evidently rendrait une p-valeur.
→ `resultats/alerte.json`

**14. Pourquoi relire des avis au hasard ?**
Le modèle dépassé ne signale presque aucun nouveau faux. Ne relire que les avis signalés ne lui montrerait donc jamais ce
qu'il rate. → `flux/moderateur.py`, `choisir`

**15. Pourquoi un poids dans la table `etiquettes` ?**
Un avis tiré parmi les 10 % au hasard en représente dix. Sans ce poids, la détection affichée dans Grafana serait surestimée.

**16. Comment compares-tu l'ancien et le nouveau modèle honnêtement ?**
Chaque étiquette reçoit un rôle définitif, tiré de l'empreinte de son identifiant : 70 % pour apprendre, 30 % pour contrôler.
Aucun modèle n'a appris les 30 %. Première alerte : <!--=recent_2-->0,86<!--/--> contre <!--=recent_service_2-->0,20<!--/-->. → `flux/moderateur.py`, `role`

**17. Que se passe-t-il si le nouveau modèle est mauvais ?**
Le quality gate le refuse, écrit la raison dans `promotions`, et l'ancien reste en service. Le modèle saboté le montre dans
MLflow. → `avis/gate.py`, `decider`

**18. Pourquoi le F1 de test baisse-t-il après un réentraînement ?**
Le test ne contient que des faux de GPT-2. Apprendre DeepSeek coûte un peu sur les anciens bots : de <!--=f1_1-->0,935<!--/--> à
<!--=f1_3-->0,915<!--/-->. Le seuil de 0,85 borne ce prix.

**19. À quoi sert la CI, et que montre le run rouge ?**
Elle rejoue les tests et entraîne un petit modèle sur 3 000 avis, qui doit atteindre 0,80 de F1 ; il obtient
<!--=ci-->0,867<!--/-->. Avec des étiquettes mélangées, il échoue et le run devient rouge. → `scripts/ci.sh`, `.github/workflows/ci.yml`

**20. Quelles sont les limites ?**
Les IP, les comptes et le modérateur sont simulés, et ce dernier ne se trompe jamais. Sur des générateurs jamais vus, v3 ne
détecte que <!--=glm_3-->72 %<!--/--> (GLM) et <!--=lfm_3-->53 %<!--/--> (LFM) des faux : il faudra toujours surveiller. → `scripts/bonus.py`

## La classe `Vectoriseur`, si on te la demande

scikit-learn compte les n-grammes un par un, en Python : c'était l'essentiel du temps de scoring. `Vectoriseur` donne un
numéro à chaque lettre ou mot, colle les numéros d'un n-gramme dans un seul entier, puis laisse NumPy trier et compter ces
entiers en bloc. Le résultat est identique à celui de scikit-learn, et `tests/test_modele.py` le vérifie.

## Le déroulé de la démonstration

`make soutenance`, et rien d'autre. La commande remet le projet au départ, attend Entrée, ouvre chaque page au bon moment et
affiche la phrase à dire. Lance-la quelques minutes avant de passer. Temps relevés le 31 décembre 2026 :

| Minute | À l'écran |
|---|---|
| 0:00 | Schéma d'architecture |
| 0:26 | Grafana : trafic normal |
| 1:05 | Grafana : les bots changent, presque plus rien n'est signalé |
| 2:14 | Grafana : l'alerte |
| 2:36 | MLflow : run promu et run refusé |
| 3:24 | GitHub : run rouge, puis run vert |
| 4:15 | Airflow : le réentraînement |
| 5:05 | Grafana : version 2 en service, la détection remonte |
| 6:18 | Limites, puis questions |
| 9:05 | Terminal : résultat de la version 3 |
| 12:30 | Terminal : contrôle des 20 points |

La surveillance passe une fois par minute : ces temps peuvent varier d'une minute. Internet ne sert qu'à la page GitHub et aux
points de la CI. Pour montrer les runs MLflow cités par le rapport : `make preuves`. Si le direct échoue, les images
`docs/captures/grafana-*.png` racontent la même histoire.
