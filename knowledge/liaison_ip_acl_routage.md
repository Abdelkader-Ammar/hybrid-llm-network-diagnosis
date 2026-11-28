# Dépannage des liaisons, de l'adressage, du filtrage et du routage

## Interface administrativement désactivée
`show interface <if>` affiche « Administratively down » ou la configuration contient `shutdown`. Les voisins OSPF/BGP du lien disparaissent. Correctif : `interface <if>` puis `no shutdown`.

## Coupure physique (porteuse absente)
L'interface est administrativement up mais l'état opérationnel est down (« no carrier », LOWER_UP absent) : le câble ou l'extrémité distante est hors service. `show interface brief` affiche l'interface down sans `shutdown` dans la configuration. Correctif : intervention physique sur le lien.

## Interface qui oscille (flapping)
Journaux répétitifs alternant « Interface ... up/down » et adjacences OSPF « Full -> Down » puis « Loading -> Full » à intervalles réguliers. Lire `read_log` avec un nombre de lignes suffisant pour voir la répétition. Correctif : remplacer le lien défectueux, amortir (dampening).

## Masque incohérent
Les deux extrémités d'un lien point à point n'ont pas le même masque : le voisin n'est plus dans le sous-réseau connecté, ping partiel ou adjacence absente. Comparer `show interface` des deux côtés (analyse `interfaceProperties`). Correctif : rétablir le masque /30.

## Adresse IP dupliquée
Une même adresse configurée sur deux équipements : réponses provenant d'un mauvais équipement, perte intermittente, traceroute qui s'arrête trop tôt. Rechercher l'adresse dans `show interface` / `show ip route <adresse>/32` de chaque routeur. Correctif : retirer l'adresse dupliquée.

## Filtre (ACL) bloquant un service
Le routage est correct (`show ip route` présent) mais le ping échoue : un filtre de paquets en entrée d'interface rejette ICMP. `show filters <if>` liste les filtres appliqués (protocole IP 1 = ICMP). Correctif : retirer le filtre.

## Filtre (ACL) bloquant le protocole de routage
OSPF (protocole IP 89) ou BGP (TCP, protocole 6, port 179) ne monte pas malgré une configuration correcte et compatible. `show filters` montre un filtre sur l'interface concernée. Correctif : autoriser le protocole de routage.

## Route statique en trou noir
Une route statique vers Null0 (distance administrative 1) masque la route dynamique : le trafic est jeté silencieusement. `show ip route <préfixe>` affiche « S>* ... Null0 / blackhole ». Correctif : `no ip route <préfixe> Null0`.

## Boucle par routes statiques
Deux routeurs voisins ont chacun une route statique vers l'autre pour le même préfixe : traceroute alterne entre deux adresses jusqu'à « TTL exceeded ». Correctif : supprimer les routes statiques contradictoires.

## Route par défaut manquante à la bordure
Les routeurs internes de l'AS 65001 (R1, R4) n'apprennent les destinations externes que par la route par défaut injectée dans OSPF par les routeurs de bordure R2 et R3 (`default-information originate`). Si elle disparaît, `show ip route` sur R1 n'a plus de 0.0.0.0/0 et les destinations hors AS sont injoignables. Correctif : rétablir `default-information originate always` sous `router ospf` sur les routeurs de bordure.

## Réseau client absent de l'IGP
Si l'interface vers un réseau client n'est plus dans OSPF (`ip ospf area` retirée), le préfixe disparaît des tables des autres routeurs ; les routeurs de bordure ne peuvent plus l'annoncer en BGP (la commande network exige la route). Correctif : rétablir `ip ospf area 0` sur l'interface.
