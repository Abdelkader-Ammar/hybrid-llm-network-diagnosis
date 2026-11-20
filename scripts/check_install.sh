#!/usr/bin/env bash
# Vérifie que chaque composant de l'environnement est opérationnel.
# Usage : bash scripts/check_install.sh
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRR_IMAGE="${FRR_IMAGE:-quay.io/frrouting/frr:10.2.1}"
MAIN_MODEL="${MAIN_MODEL:-qwen2.5:7b}"
ok=0; ko=0
check() {
  if eval "$2" >/dev/null 2>&1; then echo "[OK]   $1"; ok=$((ok+1));
  else echo "[ECHEC] $1"; ko=$((ko+1)); fi
}
check "Docker fonctionne sans sudo"          "docker run --rm hello-world"
check "Containerlab installé"                "containerlab version"
check "Image FRRouting présente"             "docker image inspect $FRR_IMAGE"
check "Image Batfish présente"               "docker image inspect batfish/batfish:latest"
check "Service Ollama joignable (:11434)"    "curl -sf http://localhost:11434/api/version"
check "Modèle $MAIN_MODEL disponible"        "ollama list | grep -q '${MAIN_MODEL}'"
check "GPU NVIDIA visible (optionnel)"       "nvidia-smi"
check "Environnement Python (.venv)"         "test -x '$PROJECT_DIR/.venv/bin/python'"
check "Bibliothèques Python importables"     "'$PROJECT_DIR/.venv/bin/python' -c 'import chromadb, sentence_transformers, sklearn, pybatfish, pandas, jsonschema, yaml'"
echo
echo "$ok vérification(s) réussie(s), $ko échec(s)."
[[ $ko -eq 0 ]]
