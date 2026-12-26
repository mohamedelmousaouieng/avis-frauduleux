# Un compte par usage. « verite » n'est lisible que par le modérateur simulé.
mysql -uroot -p"$MYSQL_ROOT_PASSWORD" <<SQL
CREATE DATABASE IF NOT EXISTS mlflow;
CREATE USER 'mlflow'@'%' IDENTIFIED BY '$MDP_MLFLOW';
GRANT ALL ON mlflow.* TO 'mlflow'@'%';

CREATE USER 'flux'@'%' IDENTIFIED BY '$MDP_FLUX';
CREATE USER 'lecteur'@'%' IDENTIFIED BY '$MDP_LECTEUR';
CREATE USER 'moderateur'@'%' IDENTIFIED BY '$MDP_MODERATEUR';
CREATE USER 'generateur'@'%' IDENTIFIED BY '$MDP_GENERATEUR';
$(for t in predictions avis_rejetes lots rafales_ip etiquettes derive promotions envois; do
    echo "GRANT SELECT ON avis.$t TO 'lecteur'@'%', 'moderateur'@'%';"
    echo "GRANT SELECT, INSERT, UPDATE ON avis.$t TO 'flux'@'%';"
  done)
GRANT SELECT ON avis.verite TO 'moderateur'@'%';
GRANT INSERT ON avis.etiquettes TO 'moderateur'@'%';
GRANT INSERT ON avis.verite TO 'generateur'@'%';
GRANT SELECT, INSERT, UPDATE ON avis.envois TO 'generateur'@'%';
SQL
