# [Nym (French)](https://t.me/nymfrench) community Bot

Bot Telegram de la communauté Nym francophone : il liste les nœuds des membres, avec
leur saturation à jour, pour aider à choisir où déléguer.

## Commandes

| Commande | Effet |
| :--- | :--- |
| `/nodes` (ou `/n`, `/mixnodes`, `/m`) | liste des nœuds de la communauté |
| `/deleguer` | guide pour déléguer ses NYM (wallet, choix du nœud, récompenses) |
| `/ajouter` | inscrire son nœud (en privé avec le bot) |
| `/retirer 1234` | retirer un nœud qu'on a inscrit |
| `/annuler` | abandonner une inscription en cours |
| `/start` | message d'accueil suivi de la liste |
| `/help` | aide |

## Ce que le bot affiche

Pour chaque nœud :

```
🌐 Node4u #1 | France 🇫🇷
👤 @zBlaxx
📍 Strasbourg 🇫🇷
⚖️ Saturation : 100.00 % — 🟥 saturé
🧩 Version 1.46.0 — ✅ à jour
🔑 2uU2uYg37PVwSDWTJFR537bwnystTyJUy3BjuXHkc4GR
🔎 Explorer (nœud #33)
```

- 🟩 **délégations ouvertes** : saturation sous 99 %, il reste de la place pour déléguer ;
- 🟥 **saturé** : 99 % ou plus, une nouvelle délégation ne rapporterait plus rien ;
- 🟨 **indisponible** : la saturation n'a pas pu être lue (API momentanément muette).

Version du nœud :

- ✅ **à jour** : selon le réseau Nym, qui ne compte une nouvelle version comme référence
  que quelques jours après sa sortie (un nœud qui suit vite n'est jamais en retard) ;
- ⚠️ **N versions de retard** : l'opérateur doit mettre à jour, le nœud est pénalisé ;
- ❔ **non évalué** : le réseau ne note plus ce nœud (souvent un nœud arrêté).

Toutes ces informations sont lues automatiquement (cache de 5 minutes) :

| Donnée | Source |
| :--- | :--- |
| nom du nœud (celui choisi par l'opérateur), lieu (ville, drapeau), version et retard | [Spectre](https://explorer.nym.spectredao.net) |
| saturation | API Nym `nym-nodes/stake-saturation` |
| identity key | API Nym `nym-nodes/bonded` |
| lien vers l'explorateur | `explorer.nym.spectredao.net/nodes/<node_id>` |

Le nom et le lieu viennent de Spectre : après la migration d'un nœud, ils peuvent
garder l'ancienne valeur quelque temps, puis se corrigent seuls.

## Ajouter son nœud

L'opérateur s'inscrit lui-même, **en discussion privée avec le bot**, sans GitHub et
sans intervention d'un admin :

1. `/ajouter` (dans le groupe, le bot renvoie vers la discussion privée)
2. le bot demande **le numéro du nœud** (node id, visible sur
   [l'explorateur](https://explorer.nym.spectredao.net)) et affiche sa fiche
3. le bot demande **le pseudo Telegram** à afficher
4. le nœud apparaît aussitôt dans `/nodes`

Raccourci : `/ajouter 1234` donne directement le numéro. Celui qui déclare le nœud est
considéré comme son opérateur : le bot ne vérifie pas la propriété. Seul celui qui a
inscrit un nœud peut le retirer (`/retirer 1234`). Un nœud déjà listé est refusé, et une
même personne peut inscrire 10 nœuds au plus.

Un nœud qui n'est plus bondé disparaît du message (il est signalé dans les logs du bot).

### Liste d'origine (admin)

[nodes.json](data/nodes.json) garde la liste tenue à la main, versionnée dans git :
une ligne `{ "user": "@pseudo", "node_id": 1234 }` sous `nodes` (facultatif : `name`,
affiché seulement si le nœud ne publie pas de nom). Ces nœuds ne peuvent pas être
retirés avec `/retirer`. Un nœud qui n'est plus bondé peut rester dans la liste : il
n'est simplement plus affiché.

Les nœuds inscrits avec `/ajouter` sont dans un fichier à part, écrit par le bot :
`state/inscrits.json` (volume Docker `state`, hors git).

## Héberger le bot

Installation, mise à jour et lancement sans Docker : voir [BUILD.md](BUILD.md).

`nodes.json` est relu à chaque commande : après une modification, pas besoin de
redémarrer le bot.
