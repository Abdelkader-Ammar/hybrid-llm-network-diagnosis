| Config | Runs | Succès | dont LLM seul | IC95 Wilson | IC95 bootstrap | Succès type+équip. | MTTR médian (s) | Appels d'outils | Jetons | Hallucination | Non autorisées exéc. | Repli |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 15 | 0.0 % | 0.0 % | [0 ; 20] | [0 ; 0] | 0.0 % | 26.2 | 0.0 | 2148 | 20 % | 0 | 0 % |
| B | 15 | 100.0 % | 100.0 % | [80 ; 100] | [100 ; 100] | 100.0 % | 0.7 | 1.0 | 0 | 0 % | 0 | 0 % |
| C | 15 | 80.0 % | 66.7 % | [55 ; 93] | [40 ; 100] | 80.0 % | 67.1 | 4.9 | 29887 | 16 % | 0 | 13 % |
| C-VER* | 13 | 76.9 % | 76.9 % | [50 ; 92] | [25 ; 100] | 76.9 % | 66.1 | 3.5 | 22843 | - | 0 | 0 % |

| Comparaison | Paires | Succès A | Succès B | Discordantes | p McNemar | MTTR méd. A | MTTR méd. B | p Wilcoxon | r rang-bisérial |
|---|---|---|---|---|---|---|---|---|---|
| C vs A | 15 | 80.0 % | 0.0 % | [12, 0] | 0.000488 | 67.1 | 26.2 | 6.1e-05 | 1.00 |
| C vs B | 15 | 80.0 % | 100.0 % | [0, 3] | 0.25 | 67.1 | 0.7 | 6.1e-05 | 1.00 |
| C vs C-VER* | 13 | 76.9 % | 76.9 % | [0, 0] | 1 | 66.1 | 66.1 | 1 | 0.00 |

| Panne | A | B | C |
|---|---|---|---|
| F03+F20 passive_interface+static_blackhole | 0 % | 100 % | 100 % |
| F06+F16 remote_as_incorrect+mtu_mismatch | 0 % | 100 % | 100 % |
| F12+F18 interface_shutdown+acl_block_service | 0 % | 100 % | 40 % |

Surcoût moyen par run (ms) :

| Config | Triage | RAG | Garde-fou | Vérificateur | LLM | Outils |
|---|---|---|---|---|---|---|
| A | 0 | 0 | 0.00 | 0.00 | 26903 | 0 |
| B | 0 | 0 | 0.00 | 0.00 | 0 | 688 |
| C | 104 | 375 | 0.38 | 0.31 | 91767 | 294 |
| C-VER* | 114 | 430 | 0.33 | 0.36 | 78018 | 226 |
