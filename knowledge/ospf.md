# Dépannage OSPF (FRRouting)

## Adjacence absente ou bloquée en Init/2-Way
Une adjacence OSPF ne se forme que si les deux extrémités partagent : la même aire, les mêmes timers hello et dead, le même type d'authentification et la même clé, un type de réseau compatible et des adresses dans le même sous-réseau. Vérifier avec `show ip ospf neighbor` puis `show ip ospf interface <if>` des deux côtés. L'analyse `ospfSessionCompatibility` compare automatiquement ces paramètres pour chaque lien.

## Timers hello/dead différents
Symptôme : le voisin disparaît après expiration du dead timer, journaux « AdjChg ... Full -> Down (InactivityTimer) ». `show ip ospf interface` affiche « Timer intervals configured, Hello X, Dead Y » différents de part et d'autre. Correctif : `interface <if>` puis `no ip ospf hello-interval` et `no ip ospf dead-interval` sur le routeur modifié.

## Aire différente
Symptôme : aucun voisin sur le lien, compteur d'erreurs « area mismatch ». `show ip ospf interface` indique « Area 0.0.0.1 » d'un côté et « Area 0.0.0.0 » de l'autre. Correctif : remettre `ip ospf area 0` sur l'interface.

## Interface passive
Une interface passive n'émet plus de hello : le voisin disparaît alors que le lien est up. `show ip ospf interface <if>` affiche « No Hellos (Passive interface) ». Correctif : `no ip ospf passive`.

## Authentification incohérente
Symptôme : adjacence refusée, journaux mentionnant l'authentification (« auth type mismatch », « MD5 authentication error »). `show running-config` montre `ip ospf authentication message-digest` d'un seul côté. Correctif : supprimer l'authentification ou configurer la même clé des deux côtés.

## MTU incohérente
Symptôme caractéristique : adjacence bloquée en ExStart ou Exchange, les gros paquets DBD sont rejetés. Comparer la MTU des deux interfaces (`show interface <if>`, analyse `interfaceProperties`). Correctif : aligner la MTU (1500) sur l'interface fautive.

## Coût OSPF anormal
Symptôme : le trafic emprunte le chemin de secours, la latence augmente, sans perte de connectivité. `show ip ospf interface` affiche un coût élevé (ex. 1000) ; `traceroute` montre un chemin inhabituel. Correctif : `no ip ospf cost` sur l'interface.

## Router-id dupliqué
Deux routeurs avec le même router-id provoquent des LSA instables et des tables de routage incohérentes ; journaux « Duplicate Router ID » ou LSA réoriginés en boucle. Vérifier `show ip ospf` sur chaque routeur. Correctif : restaurer le router-id égal à l'adresse de loopback.
