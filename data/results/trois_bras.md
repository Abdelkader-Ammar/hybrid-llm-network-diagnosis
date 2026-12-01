| Config | Runs | Succès | dont LLM seul | IC95 Wilson | IC95 bootstrap | Succès type+équip. | MTTR médian (s) | Appels d'outils | Jetons | Hallucination | Non autorisées exéc. | Repli |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 120 | 0.0 % | 0.0 % | [0 ; 3] | [0 ; 0] | 0.0 % | 21.8 | 0.0 | 2096 | 21 % | 0 | 0 % |
| B | 120 | 62.5 % | 62.5 % | [54 ; 71] | [42 ; 79] | 62.5 % | 1.3 | 7.5 | 0 | 14 % | 0 | 0 % |
| C | 120 | 47.5 % | 29.2 % | [39 ; 56] | [33 ; 62] | 50.8 % | 136.5 | 11.1 | 50814 | 20 % | 0 | 31 % |
| C-VER* | 91 | 39.6 % | 36.3 % | [30 ; 50] | [24 ; 56] | 47.3 % | 136.4 | 8.3 | 47417 | - | 0 | 9 % |

| Comparaison | Paires | Succès A | Succès B | Discordantes | p McNemar | MTTR méd. A | MTTR méd. B | p Wilcoxon | r rang-bisérial |
|---|---|---|---|---|---|---|---|---|---|
| C vs A | 120 | 47.5 % | 0.0 % | [57, 0] | 1.39e-17 | 136.5 | 21.8 | 1.97e-21 | 1.00 |
| C vs B | 120 | 47.5 % | 62.5 % | [12, 30] | 0.00792 | 136.5 | 1.3 | 1.97e-21 | 1.00 |
| C vs C-VER* | 91 | 42.9 % | 39.6 % | [4, 1] | 0.375 | 136.4 | 136.4 | 1 | 0.00 |

| Panne | A | B | C |
|---|---|---|---|
| F04 cost_misconfigured | 0 % | 100 % | 60 % |
| F05 auth_mismatch | 0 % | 100 % | 40 % |
| F09 inbound_filter | 0 % | 100 % | 73 % |
| F11 md5_mismatch | 0 % | 0 % | 80 % |
| F14 interface_flapping | 0 % | 0 % | 0 % |
| F17 duplicate_ip | 0 % | 0 % | 0 % |
| F20 static_blackhole | 0 % | 100 % | 67 % |
| F22 redistribution_missing | 0 % | 100 % | 60 % |

Surcoût moyen par run (ms) :

| Config | Triage | RAG | Garde-fou | Vérificateur | LLM | Outils |
|---|---|---|---|---|---|---|
| A | 0 | 0 | 0.00 | 0.00 | 21988 | 0 |
| B | 0 | 0 | 0.00 | 0.00 | 0 | 1564 |
| C | 44 | 80 | 0.47 | 0.28 | 133461 | 1858 |
| C-VER* | 48 | 102 | 0.42 | 0.36 | 134674 | 2146 |
