#!/usr/bin/env bash
# Récupère les quatre CSV, par DVC si le stockage les a déjà, sinon depuis GitHub, et contrôle leurs empreintes.
set -euo pipefail
cible=data/brut
controler() {
  sha256sum --quiet --check <<'SOMMES'
ea03422988824bc917b5f7217e3867e27b597c647d5261adfae73cd7a85e1e1a  data/brut/fake reviews dataset.csv
a15fa6cfc31340227dd6a0340546c6bfb621f07e66a656613f4db862f4763662  data/brut/modern_reviews_deepseek.csv
aa51fbefb443b2bb9cbed40aceec7b329d2eedda222288ce6c71269820ebe9ec  data/brut/modern_reviews_glm.csv
340e0be07daebc5f24ce0071495fd41278eee75843cfed5661a33c2fa9f8490e  data/brut/modern_reviews_lfm.csv
SOMMES
}
if [ -f "$cible.dvc" ] && dvc pull --quiet "$cible.dvc" 2>/dev/null; then echo "données brutes reprises du stockage DVC"; fi
if ! controler 2>/dev/null; then
  source=$(mktemp -d)
  git clone -q --depth 1 --filter=blob:none --no-checkout https://github.com/PurplexyFlower/Fake-review "$source"
  git -C "$source" sparse-checkout set --no-cone "/dataset/fake reviews dataset.csv" \
    "/dataset/source_grouped/modern_reviews_deepseek.csv" "/dataset/source_grouped/modern_reviews_glm.csv" \
    "/dataset/source_grouped/modern_reviews_lfm.csv"
  git -C "$source" checkout -q
  mkdir -p "$cible"
  cp "$source"/dataset/*.csv "$source"/dataset/source_grouped/*.csv "$cible"/
  rm -rf "$source"
fi
controler
echo "empreintes SHA-256 des quatre fichiers : conformes"
