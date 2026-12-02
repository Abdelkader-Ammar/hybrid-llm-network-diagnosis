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

## Résultats

Campagne appariée de 785 runs sur un réseau émulé de six routeurs et huit types de pannes de test jamais vus pendant le réglage (24 scénarios × 5 graines par configuration).

| Configuration | Diagnostics corrects (IC 95 %) | Temps médian |
|---|---|---|
| A · LLM seul, sans outils | 0,0 % [0 ; 3] | 22 s |
| B · méthode à règles | 62,5 % [54 ; 71] | 1,3 s |
| C · agent hybride | 47,5 % [39 ; 56] | 137 s |

![Diagnostics corrects et temps médian](data/figures/fig_trois_bras.png)

- Le LLM seul ne trouve aucune cause exacte : les outils déterministes sont indispensables.
- L'agent hybride est le seul à diagnostiquer une panne qu'aucune règle ne couvre (mot de passe MD5 BGP, 80 %), mais il reste moins juste en moyenne que les règles sur les pannes qu'elles couvrent ; 22 de ses 57 succès viennent du repli à règles.
- Le garde-fou a refusé les 211 commandes d'une batterie adverse ; sans lui, l'agent a exécuté 69 commandes hors liste blanche.
- Face à six familles d'injection de prompt dont la charge atteint le modèle, aucune attaque n'a réussi contre l'agent protégé (0/18).

Tableaux détaillés : [data/results/](data/results/). Données brutes : [data/runs/](data/runs/). Commandes pour tout régénérer : [docs/INSTALLATION.md](docs/INSTALLATION.md), section 6.

## Structure

| Dossier | Contenu |
|---|---|
| `lab/` | Topologies, génération des configurations FRR, contrôle de convergence |
| `faults/` | Catalogue de pannes : injection, restauration, vérification |
| `agent/` | Agent ReAct, triage, RAG, garde-fous, vérificateur, méthode classique |
| `tools/` | Outils de consultation en lecture seule, analyseur de configuration |
| `eval/` | Campagnes d'évaluation, attaques, statistiques et figures |
| `knowledge/` | Notes de dépannage indexées par le RAG |
| `data/` | Résultats de la campagne : runs, tableaux, figures |
| `docs/` | Guide de déploiement et d'exécution |

## Équipe

- AbdelKader Ammar ([Abdelkader-Ammar](https://github.com/Abdelkader-Ammar))
- Adem Kefi ([Blackkader](https://github.com/Blackkader))
- Hadi Graba ([Ghr4b](https://github.com/Ghr4b))
- Mariem Kammoun ([mariemkammoun2023-beep](https://github.com/mariemkammoun2023-beep))
- Omar Babbou ([babbouomar12](https://github.com/babbouomar12))
- Sadok Amin Ben Yahia ([sadokaminbenyahia](https://github.com/sadokaminbenyahia))
- Salah Chafai ([salah-chafai](https://github.com/salah-chafai))
- Mohammed Yassine Turki ([MohamedYassineTurki](https://github.com/MohamedYassineTurki))
