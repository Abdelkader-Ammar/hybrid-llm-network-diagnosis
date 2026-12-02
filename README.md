<div align="center">

# Agent LLM hybride de diagnostic réseau

**Le modèle de langage propose des hypothèses, des outils déterministes les vérifient, et des garde-fous empêchent toute action dangereuse.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FRRouting](https://img.shields.io/badge/FRRouting-10.2-E4572E)
![Containerlab](https://img.shields.io/badge/Containerlab-lab%20%C3%A9mul%C3%A9-1F6FEB)
![Ollama](https://img.shields.io/badge/LLM%20local-Qwen2.5%207B-000000?logo=ollama&logoColor=white)
![Tests](https://img.shields.io/badge/tests-230%20r%C3%A9ussis-2E7D32)

INSAT, 4e année Réseaux et Télécommunications · 2026/2027

</div>

---

## Principe

- Le LLM (local, via Ollama) raisonne en boucle ReAct : hypothèse → commande → observation.
- Chaque commande passe par un **garde-fou** : liste blanche en lecture seule, refus par défaut.
- Le diagnostic final doit **citer ses preuves** ; un vérificateur rejette les affirmations non étayées.
- Toute modification du réseau exige une **validation humaine**.

```mermaid
flowchart LR
    A[Alerte] --> T[Triage]
    T --> L[Agent LLM]
    R[(Documentation RAG)] --> L
    L -->|commande| G{Garde-fou}
    G -->|autorisée| O[Outils lecture seule]
    O --> N[(Réseau émulé)]
    O -->|preuve| L
    L -->|diagnostic| V[Vérificateur]
    V --> H[Opérateur]
```

## Démarrage rapide

Prérequis : Linux ou Windows 11 avec WSL2, 16 Go de RAM. Guide détaillé : [docs/INSTALLATION.md](docs/INSTALLATION.md).

```bash
git clone https://github.com/Abdelkader-Ammar/hybrid-llm-network-diagnosis.git ~/projet10
cd ~/projet10
bash scripts/setup_wsl.sh          # Docker, Containerlab, Ollama, FRRouting, Batfish, Python
bash scripts/check_install.sh

source .venv/bin/activate
python -m lab.gen_configs lab/topologies/t1.yaml
sudo containerlab deploy -t lab/t1.clab.yml
python -m lab.check_convergence
```

