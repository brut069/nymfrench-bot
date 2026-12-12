# [Nym (French)](https://t.me/nymfrench) community Bot

Commandes : `/nodes` (ou `/n`, `/mixnodes`, `/m`) et `/help`.

## Ajouter un nœud

1. Fork du repo
2. Modifier le fichier [nodes.json](data/nodes.json) et rajouter le nœud sous `nodes`,
   avec deux informations seulement :

  * `user` : pseudo Telegram (avec ou sans le `@`, ou une liste de pseudos)
  * `node_id` : numéro du nœud

Par exemple :
```json
{ "user": "@mon_pseudo", "node_id": 867 },
```

Facultatif : `name`, utilisé seulement si le nœud ne publie pas de nom. Les anciennes
entrées, avec `idkey` (clé d'identité) au lieu de `node_id`, sont toujours lues.

Tout le reste est lu automatiquement à chaque commande (cache de 5 minutes) :

| Donnée | Source |
| :--- | :--- |
| nom du nœud (moniker), lieu (ville, drapeau) | [Spectre](https://explorer.nym.spectredao.net) |
| saturation, délégations ouvertes ou saturé (≥ 99 %) | API Nym `nym-nodes/stake-saturation` |
| identity key | API Nym `nym-nodes/bonded` |
| lien vers l'explorateur | `explorer.nym.spectredao.net/nodes/<node_id>` |

Un nœud qui n'est plus bondé n'apparaît plus dans le message (il est signalé dans
les logs du bot). Les anciennes listes `mixnodes` et `gateways` sont toujours lues,
à la suite de `nodes`.

`nodes.json` est relu à chaque commande : pas besoin de redémarrer le bot après
une modification.
