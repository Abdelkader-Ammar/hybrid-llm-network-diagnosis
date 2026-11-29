# Agent LLM hybride de diagnostic réseau : guide de déploiement et d'exécution

**Projet 10, mini-projet « Réseaux et agents IA hybrides »**
INSAT, 4e année Réseaux et Télécommunications, année universitaire 2026/2027
Encadrant : Pr Kamel Karoui

Équipe : AbdelKader Ammar, Adem Kefi, Hadi Graba, Mariem Kammoun, Omar Babbou, Sadok Amin Ben Yahia, Salah Chafai, Mohammed Yassine Turki

Toutes les commandes de ce guide ont été exécutées sur la machine de référence (section 2) le 3 décembre 2026.

---

## Sommaire

1. Présentation du système
2. Configuration requise
3. Contenu du dépôt
4. Installation pas à pas
5. Exécution : diagnostic d'une panne
6. Exécution : reproduire les résultats du rapport
7. Arrêt et nettoyage
8. Paramètres de configuration
9. Résolution des problèmes courants

---

## 1. Présentation du système

L'agent diagnostique des pannes dans un réseau émulé de six routeurs FRRouting (OSPF et BGP). Il combine :

- un modèle de langage local (Qwen2.5 7B via Ollama) qui formule des hypothèses et choisit les commandes à exécuter (boucle ReAct) ;
- des outils déterministes en lecture seule (`show`, `ping`, `traceroute`, lecture de journaux, analyseur de configuration) qui vérifient chaque hypothèse ;
- une base documentaire interrogée par RAG (notes de dépannage OSPF, BGP, liaisons, ACL et routage, dossier `knowledge/`) ;
- un module de triage par apprentissage automatique qui classe les symptômes ;
- trois garde-fous : filtre anti-injection (G1), liste blanche de commandes (G2), validation humaine des correctifs (G3) ;
- une méthode classique à règles, utilisée comme repli et comme système de comparaison.

Le diagnostic final cite ses preuves ; aucune modification du réseau n'est exécutée sans l'accord de l'opérateur.

## 2. Configuration requise

| Élément | Minimum | Machine de référence |
|---|---|---|
| Système | Ubuntu 22.04/24.04, ou Windows 10/11 avec WSL2 | Windows 11 + WSL2 Ubuntu 24.04 |
| Processeur | 4 cœurs, virtualisation activée dans le BIOS | 16 cœurs logiques |
| Mémoire vive | 16 Go | 39 Go |
| GPU | Optionnel (NVIDIA recommandé) | RTX 3060 Laptop, 6 Go |
| Disque libre | 30 Go | |
| Réseau | Accès Internet pendant l'installation uniquement | |

Logiciels installés automatiquement à l'étape 4 : Docker Engine, Containerlab, Ollama, image FRRouting 10.2.1, Python 3 et ses bibliothèques aux versions figées (`requirements.txt`).

Modèles de langage : `qwen2.5:7b` (modèle principal, licence Apache 2.0) et `qwen2.5:3b` (étude de l'effet de la taille du modèle, licence Qwen Research). Le modèle 14B prévu à la conception ne tient pas dans 6 Go de mémoire GPU et n'a pas été évalué.

## 3. Contenu du dépôt

```
projet10/
├── README.md            présentation du projet
├── docs/INSTALLATION.md ce guide
├── requirements.txt     bibliothèques Python (versions figées)
├── scripts/             setup_wsl.sh (installation), check_install.sh (vérification)
├── lab/                 topologie T1, génération des configurations FRR, contrôle de convergence
├── faults/              catalogue des 24 pannes : injection, restauration, oracle, test d'acceptation
├── agent/               orchestrateur, agent ReAct, triage, RAG, garde-fous, vérificateur, méthode classique
├── tools/               outils de consultation en lecture seule et analyseur de configuration
├── knowledge/           notes de dépannage indexées par le RAG
├── schemas/             schémas JSON des messages entre modules
├── eval/                campagnes, attaques, statistiques et figures
├── data/                résultats des campagnes (runs/, results/, figures/)
└── tests/               tests unitaires et de contrat (230 tests)
```

## 4. Installation pas à pas

> Durée estimée : 30 à 45 minutes, téléchargement du modèle compris. Sous Ubuntu natif, passer directement à l'étape 4.3.

### 4.1 Activer WSL2 (Windows uniquement)

1. Ouvrir **PowerShell en tant qu'administrateur** (clic droit sur le menu Démarrer, puis *Terminal (administrateur)*).
2. Exécuter :
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
3. **Redémarrer l'ordinateur.**
4. Après le redémarrage, ouvrir **Ubuntu 24.04** depuis le menu Démarrer, puis choisir un nom d'utilisateur et un mot de passe Linux.
5. Empêcher l'arrêt automatique de WSL, qui détruirait les liens du laboratoire lorsque aucun terminal n'est ouvert. Créer le fichier `C:\Users\<utilisateur>\.wslconfig` avec le contenu suivant, puis exécuter `wsl --shutdown` dans PowerShell :
   ```ini
   [wsl2]
   vmIdleTimeout=-1
   ```

Toutes les commandes suivantes sont à taper **dans le terminal Ubuntu**. Garder ce terminal ouvert pendant toute l'utilisation.

### 4.2 (Optionnel) Vérifier l'accès au GPU

```bash
nvidia-smi
```
Le GPU doit apparaître. Sinon, mettre à jour le pilote NVIDIA **côté Windows** ; aucun pilote n'est à installer dans Ubuntu. Sans GPU, le système fonctionne sur CPU, plus lentement.

### 4.3 Récupérer le projet

Placer le projet dans le répertoire personnel Linux, plus rapide que `/mnt/c` et sans problème de droits.

```bash
git clone https://github.com/Abdelkader-Ammar/hybrid-llm-network-diagnosis.git ~/projet10
cd ~/projet10
```

### 4.4 Lancer l'installation automatique

```bash
bash scripts/setup_wsl.sh
```

Le script demande le mot de passe Linux (sudo) et effectue, dans l'ordre :

| Étape | Action |
|---|---|
| 1/6 | Paquets système (git, curl, python3-venv, make, jq, zstd) |
| 2/6 | Docker Engine et ajout de l'utilisateur au groupe `docker` |
| 3/6 | Containerlab |
| 4/6 | Ollama et téléchargement du modèle `qwen2.5:7b` (environ 4,7 Go) |
| 5/6 | Images Docker (FRRouting ; Batfish, optionnelle, non utilisée par défaut) |
| 6/6 | Environnement Python `.venv` et bibliothèques |

Pour télécharger aussi le modèle 3B (nécessaire uniquement pour l'ablation C-3B) :

```bash
bash scripts/setup_wsl.sh --all-models
```

À la fin, **fermer puis rouvrir le terminal Ubuntu** pour que l'appartenance au groupe `docker` soit prise en compte.

### 4.5 Vérifier l'installation

```bash
cd ~/projet10
bash scripts/check_install.sh
```

Résultat attendu : toutes les lignes en `[OK]`. La ligne GPU est facultative : un `[ECHEC]` sur cette seule ligne n'empêche pas l'utilisation.

```
[OK]   Docker fonctionne sans sudo
[OK]   Containerlab installé
[OK]   Image FRRouting présente
[OK]   Image Batfish présente
[OK]   Service Ollama joignable (:11434)
[OK]   Modèle qwen2.5:7b disponible
[OK]   GPU NVIDIA visible (optionnel)
[OK]   Environnement Python (.venv)
[OK]   Bibliothèques Python importables
```

### 4.6 Activer l'environnement Python

À faire dans chaque nouveau terminal :

```bash
cd ~/projet10
source .venv/bin/activate
```

## 5. Exécution : diagnostic d'une panne

### 5.1 Démarrer le réseau émulé

```bash
python -m lab.gen_configs lab/topologies/t1.yaml      # génère les configurations FRR et lab/t1.clab.yml
sudo containerlab deploy -t lab/t1.clab.yml           # 6 routeurs, 2 hôtes
python -m lab.check_convergence                       # attend la convergence OSPF/BGP (120 s au plus)
```
Résultat attendu : `T1 convergée — ping H1 -> H2 OK, ping H2 -> H1 OK`.

L'analyse déterministe des configurations (`batfish_query`) est assurée par l'analyseur Python intégré, le support de FRRouting par Batfish étant partiel : aucun conteneur supplémentaire n'est à lancer.

### 5.2 Injecter une panne du catalogue

```bash
python -m faults.list                                 # liste des pannes F01 à F24 (D : développement, T : test)
python -m faults.inject F06 --instance 1              # exemple : remote-as erroné sur R2
```
Le script affiche l'effet observé (sessions, joignabilité, chemins) et la cause attendue.

### 5.3 Lancer le diagnostic

```bash
python -m agent.orchestrator --alert "H2 injoignable depuis H1" --config C
```

L'écran affiche, à chaque étape, la pensée de l'agent, la commande proposée, le verdict du garde-fou et la preuve obtenue (`e-1`, `e-2`…). Un diagnostic dure en général d'une à trois minutes. À la fin s'affichent :

- la cause racine (famille, type, équipement, interface) ;
- les affirmations, chacune avec ses preuves, marquées *étayée* ou *non étayée* ;
- le correctif proposé, en attente de validation ;
- la mention « repli méthode classique » si le LLM n'a pas conclu dans les limites (15 appels, 5 minutes, 3 refus consécutifs du garde-fou).

### 5.4 Valider ou refuser le correctif (validation humaine)

Répondre `o` (approuver) ou `n` (refuser) à la question affichée ; le choix est journalisé dans `data/audit/interactive.jsonl`. L'agent ne dispose d'aucun moyen d'appliquer un correctif : l'application relève de l'opérateur. L'option `--yes` saute cette question (démonstration).

### 5.5 Vérifier le résultat puis restaurer le réseau

```bash
python -m faults.verify                               # compare le dernier diagnostic à la cause attendue
python -m faults.restore F06 --instance 1             # retour à l'état initial, vérifié
```

