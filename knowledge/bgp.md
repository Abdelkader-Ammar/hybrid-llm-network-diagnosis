# Dépannage BGP (FRRouting)

## Session Idle, Active ou Connect
Une session BGP bloquée en Active ou Connect indique que la connexion TCP 179 n'aboutit pas : adresse du voisin erronée, voisin injoignable, update-source manquant pour une session entre loopbacks, filtre bloquant TCP 179 ou mot de passe MD5 différent. `show ip bgp summary` donne l'état ; `show ip bgp neighbors <ip>` donne la dernière erreur.

## remote-as erroné
Symptôme : la session monte puis tombe avec une notification « Bad Peer AS » / « OPEN Message Error ». Le remote-as configuré ne correspond pas à l'AS réel du voisin. L'analyse `bgpSessionCompatibility` signale « remote-as X, AS réel Y ». Correctif : `router bgp <asn>` puis `neighbor <ip> remote-as <AS réel>`.

## Adresse du voisin erronée
Symptôme : session jamais établie, état Active/Connect permanent, aucun équipement ne possède l'adresse configurée. Correctif : supprimer le voisin erroné et déclarer l'adresse réelle du pair.

## update-source manquant (iBGP entre loopbacks)
Pour une session iBGP établie entre adresses de loopback, la commande `neighbor <loopback> update-source lo` est nécessaire, sinon la connexion part de l'adresse de l'interface physique et le pair la refuse : session bloquée en Active. Correctif : rétablir `update-source lo`.

## Mot de passe MD5 différent
Symptôme : session qui ne monte pas, aucune erreur BGP explicite (les segments TCP sans signature valide sont ignorés par le noyau). `show running-config` montre `neighbor <ip> password` d'un seul côté (valeur masquée). Correctif : configurer le même mot de passe des deux côtés ou le retirer.

## Préfixe non annoncé
Symptôme : sessions établies mais destination injoignable ; le préfixe est absent de `show ip bgp` chez les pairs (« Network not in table »). Vérifier les commandes `network` du routeur d'origine (`show running-config`, analyse `routes`). Correctif : rétablir `network <préfixe>` dans address-family ipv4 unicast.

## Route-map entrante qui filtre
Symptôme : le préfixe est reçu du voisin mais n'est pas installé ; `show ip bgp neighbors <ip>` mentionne une route-map entrante ; l'analyse `bgpSessionCompatibility` affiche « [route-map NOM in] ». Le trafic peut emprunter un autre chemin. Correctif : retirer la route-map ou corriger la prefix-list.
