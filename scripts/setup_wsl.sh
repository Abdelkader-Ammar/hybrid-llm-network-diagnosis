#!/usr/bin/env bash
# Installation automatique de l'environnement du Projet 10 (Ubuntu 24.04 natif ou WSL2).
# Usage : bash scripts/setup_wsl.sh [--all-models]
#   --all-models : télécharge aussi les modèles 3B et 14B (ablations C-3B / C-14B).
set -euo pipefail

MAIN_MODEL="${MAIN_MODEL:-qwen2.5:7b}"
ABLATION_MODELS=("qwen2.5:3b" "qwen2.5:14b")
FRR_IMAGE="${FRR_IMAGE:-quay.io/frrouting/frr:10.2.1}"
BATFISH_IMAGE="${BATFISH_IMAGE:-batfish/batfish:latest}"
ALL_MODELS=0; SYSTEM_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --all-models)  ALL_MODELS=1 ;;
    --system-only) SYSTEM_ONLY=1 ;;  # étapes 1 à 5 seulement (sans utilisateur ni venv)
  esac
done

# Exécutable en root (wsl -u root) ou en utilisateur avec sudo.
if [[ $EUID -eq 0 ]]; then
  SUDO=""
  TARGET_USER="${TARGET_USER:-$(id -nu 1000 2>/dev/null || echo root)}"
else
  SUDO="sudo"
  TARGET_USER="$USER"
fi
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
step() { echo; echo "==== [$1] $2"; }

step 1/6 "Paquets système"
$SUDO apt-get update -y
$SUDO apt-get install -y git curl ca-certificates make jq zstd python3 python3-venv python3-pip

step 2/6 "Docker Engine"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | $SUDO sh
fi
[[ $SYSTEM_ONLY -eq 0 ]] && $SUDO usermod -aG docker "$TARGET_USER"
$SUDO systemctl enable --now docker 2>/dev/null || $SUDO service docker start

step 3/6 "Containerlab"
if ! command -v containerlab >/dev/null; then
  curl -sL https://get.containerlab.dev | $SUDO bash
fi

step 4/6 "Ollama et modèle(s) de langage"
if ! command -v ollama >/dev/null; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
$SUDO systemctl enable --now ollama 2>/dev/null || (nohup ollama serve >/tmp/ollama.log 2>&1 &)
for _ in $(seq 1 30); do curl -s http://localhost:11434/api/version >/dev/null && break; sleep 1; done
ollama pull "$MAIN_MODEL"
if [[ $ALL_MODELS -eq 1 ]]; then
  for m in "${ABLATION_MODELS[@]}"; do ollama pull "$m"; done
fi

step 5/6 "Images Docker (FRRouting, Batfish)"
$SUDO docker pull "$FRR_IMAGE"
$SUDO docker pull "$BATFISH_IMAGE"

if [[ $SYSTEM_ONLY -eq 1 ]]; then
  echo; echo "==== Étapes système terminées (--system-only)."; exit 0
fi

step 6/6 "Environnement Python"
if [[ -f "$PROJECT_DIR/requirements.txt" ]]; then
  if [[ $EUID -eq 0 && "$TARGET_USER" != root ]]; then
    su - "$TARGET_USER" -c "cd '$PROJECT_DIR' && python3 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -r requirements.txt"
  else
    cd "$PROJECT_DIR" && python3 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -r requirements.txt
  fi
fi

echo
echo "==== Installation terminée."
echo "Fermez puis rouvrez le terminal Ubuntu (prise en compte du groupe docker),"
echo "puis lancez : bash scripts/check_install.sh"
