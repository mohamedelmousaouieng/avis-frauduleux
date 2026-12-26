-- Toutes les heures sont en UTC, à la microseconde.
USE avis;

-- Un avis = une ligne, même si Spark rejoue un lot (écriture par clé).
CREATE TABLE predictions (
  review_id      VARCHAR(40)  PRIMARY KEY,
  event_time     DATETIME(6)  NOT NULL,          -- envoi par le générateur
  scored_at      DATETIME(6)  NOT NULL,          -- fin du calcul du score
  lot            BIGINT       NOT NULL,          -- micro-lot Spark, voir la table lots
  compte_pseudo  CHAR(64)     NOT NULL,          -- HMAC-SHA256, jamais le compte réel
  ip_pseudo      CHAR(64)     NOT NULL,
  product_id     VARCHAR(40)  NOT NULL,
  category       VARCHAR(60)  NOT NULL,
  rating         TINYINT      NOT NULL,
  texte          TEXT         NOT NULL,          -- texte nettoyé, tel que le modèle l'a lu
  score          DOUBLE       NOT NULL,
  decision       ENUM('publier', 'moderer', 'bloquer') NOT NULL,
  motifs         VARCHAR(255) NULL,
  version_modele INT          NOT NULL,
  INDEX (event_time), INDEX (scored_at), INDEX (version_modele, event_time)
);

-- La position dans Kafka sert de clé : un message illisible n'a pas toujours de review_id.
CREATE TABLE avis_rejetes (
  partition_kafka INT          NOT NULL,
  offset_kafka    BIGINT       NOT NULL,
  review_id       VARCHAR(40)  NULL,
  raison          VARCHAR(120) NOT NULL,
  contenu         VARCHAR(500) NOT NULL,         -- sans IP ni compte
  rejete_le       DATETIME(6)  NOT NULL,
  PRIMARY KEY (partition_kafka, offset_kafka)
);

CREATE TABLE lots (
  lot            BIGINT      PRIMARY KEY,
  debut          DATETIME(6) NOT NULL,
  fin            DATETIME(6) NOT NULL,           -- après le dernier COMMIT du lot
  avis           INT         NOT NULL,
  version_modele INT         NOT NULL,
  demarrage      DATETIME(6) NOT NULL,           -- lancement du job : le même avant et après une promotion
  INDEX (fin)
);

CREATE TABLE rafales_ip (
  ip_pseudo     CHAR(64) NOT NULL,
  debut_fenetre DATETIME NOT NULL,
  fin_fenetre   DATETIME NOT NULL,
  nb_avis       INT      NOT NULL,
  PRIMARY KEY (ip_pseudo, debut_fenetre), INDEX (fin_fenetre)
);

-- La réponse. Seul le compte « moderateur » a le droit de la lire.
CREATE TABLE verite (
  review_id VARCHAR(40) PRIMARY KEY,
  faux      TINYINT     NOT NULL,
  auteur    VARCHAR(20) NOT NULL,                -- humain, gpt2 ou deepseek
  texte_id  INT         NOT NULL,
  reprise   TINYINT     NOT NULL                 -- 1 : texte déjà envoyé, exclu des mesures
);

-- Où le générateur s'est arrêté, pour continuer la même suite d'avis au lancement suivant.
CREATE TABLE envois (
  serie    VARCHAR(20) PRIMARY KEY,
  prochain INT         NOT NULL
);

CREATE TABLE etiquettes (
  review_id  VARCHAR(40) PRIMARY KEY,
  faux       TINYINT     NOT NULL,
  origine    ENUM('signale', 'hasard', 'campagne') NOT NULL,
  poids      DOUBLE      NOT NULL,               -- inverse de la probabilité d'être relu
  role       ENUM('entrainement', 'controle') NOT NULL,
  event_time DATETIME(6) NOT NULL,
  cree_le    DATETIME(6) NOT NULL,
  INDEX (event_time), INDEX (cree_le)
);

CREATE TABLE derive (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  mesure_le        DATETIME(6) NOT NULL,
  version_modele   INT         NOT NULL,
  debut_fenetre    DATETIME(6) NOT NULL,
  fin_fenetre      DATETIME(6) NOT NULL,
  nb_avis          INT         NOT NULL,
  distance_score   DOUBLE      NOT NULL,
  part_colonnes    DOUBLE      NOT NULL,
  depasse          TINYINT     NOT NULL,         -- un seuil est franchi
  alerte           TINYINT     NOT NULL,         -- franchi, et pas d'alerte ni de promotion récente
  reentrainer      TINYINT     NOT NULL,         -- les étiquettes sont prêtes : réentraîner
  etiquettes       INT         NOT NULL,         -- étiquettes récentes au moment de la mesure
  INDEX (mesure_le)
);

CREATE TABLE promotions (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  decide_le        DATETIME(6)  NOT NULL,
  origine          VARCHAR(20)  NOT NULL,        -- initial, sabote, alerte, etiquettes ou nuit
  run_id           CHAR(32)     NOT NULL,
  version_modele   INT          NULL,            -- vide si le modèle est refusé
  verdict          ENUM('promu', 'refuse') NOT NULL,
  raison           VARCHAR(255) NOT NULL,
  f1_test          DOUBLE       NOT NULL,
  fausses_alertes  DOUBLE       NOT NULL,
  f1_recent        DOUBLE       NULL,
  f1_recent_service DOUBLE      NULL,
  etiquettes       INT          NOT NULL,        -- étiquettes récentes disponibles
  derive_id        INT          NULL             -- la mesure de dérive qui a tout déclenché
);
