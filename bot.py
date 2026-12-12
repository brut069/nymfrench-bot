import html
import json
import logging

from telegram import BotCommand, LinkPreviewOptions, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (Application, CommandHandler, ContextTypes, ConversationHandler,
                          MessageHandler, filters)

import nym_api
from inscriptions import MAX_PAR_PERSONNE, Inscriptions, pseudo_valide
from utils import Utils

logger = logging.getLogger(__name__)

# États du dialogue /ajouter
NUMERO, PSEUDO = range(2)
PRIVE = filters.ChatType.PRIVATE
TEXTE = filters.TEXT & ~filters.COMMAND

STATE_INACTIVE = "🟥"
STATE_ACTIVE = "🟩"
STATE_ERROR = "🟨"
SATURE = 0.99                # au-delà, les délégations ne rapportent plus rien

TELEGRAM_MAX = 4000          # limite Telegram : 4096 caractères par message
SANS_APERCU = LinkPreviewOptions(is_disabled=True)
COMMUNAUTE = '<a href="https://t.me/nymfrench">communauté francophone</a>'

# Guide de délégation (/deleguer). Sources : nym.com/wallet et
# nym.com/docs/operators/tokenomics/mixnet-rewards (relus le 2026-12-12).
GUIDE_DELEGATION = (
    "<b>🤝 Déléguer ses NYM à un nœud de la communauté</b>\n"
    "\n"
    "\n"
    "<b>1️⃣  Le wallet</b>\n"
    "\n"
    "Installe le <a href=\"https://nym.com/wallet\">wallet Nym</a>.\n"
    "\n"
    "Il faut des NYM <i>natifs</i> : des NYM ERC-20 (Ethereum) doivent d'abord "
    "être transférés (bridge) sur le réseau Nym.\n"
    "\n"
    "\n"
    "<b>2️⃣  Choisir un nœud</b> avec /nodes\n"
    "\n"
    "🟩 <b>Délégations ouvertes</b> : saturation sous 99 %.\n"
    "🟥 <b>Saturé</b> : à éviter, au-delà de 100 % les récompenses de tous "
    "les délégants baissent.\n"
    "\n"
    "📶 <b>Performance</b> : un nœud peu fiable est moins souvent sélectionné, "
    "donc moins récompensé.\n"
    "\n"
    "💰 <b>Marge opérateur</b> : plus elle est basse, plus il reste de "
    "récompenses pour les délégants (visible sur l'explorateur 🔎).\n"
    "\n"
    "🧺 <b>Répartir</b> sur plusieurs nœuds limite le risque.\n"
    "\n"
    "\n"
    "<b>3️⃣  Déléguer</b>\n"
    "\n"
    "• Touche l'identity key 🔑 du nœud pour la copier.\n"
    "• Dans le wallet : <i>Delegate</i>, colle la clé, indique le montant.\n"
    "• Confirme (petits frais de transaction).\n"
    "\n"
    "⏳ La délégation prend effet à l'epoch suivante, environ 1 h.\n"
    "\n"
    "\n"
    "<b>4️⃣  Les récompenses</b>\n"
    "\n"
    "Elles s'accumulent toutes seules.\n"
    "• <i>Redeem</i> : les récupérer.\n"
    "• <i>Compound</i> : les re-déléguer (à faire soi-même).\n"
    "\n"
    "💡 Garde quelques NYM pour payer les frais d'un retrait plus tard.\n"
    "\n"
    "\n"
    "📖 Pour aller plus loin : <a href=\"https://nym.com/docs/operators/tokenomics/mixnet-rewards\">"
    "calcul des récompenses</a> (doc Nym, en anglais)."
)


def _e(v) -> str:
    return html.escape(str(v), quote=False)


class TelegramBot:

    def __init__(self, telegramToken, filePath, inscritsPath):
        self.filePath = filePath
        self.liste = {}
        self.charger_liste()
        self.inscrits = Inscriptions(inscritsPath)

        self.app = Application.builder().token(telegramToken).post_init(self._post_init).build()
        # Le dialogue d'abord : il prend aussi le lien profond « /start ajouter ».
        self.app.add_handler(ConversationHandler(
            entry_points=[
                CommandHandler("ajouter", self.ajouter_debut, filters=PRIVE),
                CommandHandler("start", self.ajouter_debut,
                               filters=PRIVE & filters.Regex(r"^/start\s+ajouter$")),
            ],
            states={
                NUMERO: [MessageHandler(TEXTE, self.ajouter_numero)],
                PSEUDO: [MessageHandler(TEXTE, self.ajouter_pseudo)],
            },
            fallbacks=[CommandHandler("annuler", self.annuler)],
            allow_reentry=True,          # un nouveau /ajouter repart de zéro
        ))
        self.app.add_handler(CommandHandler("retirer", self.retirer, filters=PRIVE))
        self.app.add_handler(CommandHandler(["ajouter", "retirer"], self.en_prive, filters=~PRIVE))
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("help", self.help))
        self.app.add_handler(CommandHandler(["deleguer", "delegate"], self.deleguer))
        self.app.add_handler(CommandHandler(["nodes", "n", "mixnodes", "m"], self.getNodes))
        self.app.add_error_handler(self.erreur)

    def startBot(self):
        logger.info("Démarrage du bot")
        self.app.run_polling(bootstrap_retries=-1, allowed_updates=Update.ALL_TYPES)

    @staticmethod
    async def _post_init(app: Application):
        await app.bot.set_my_commands([
            BotCommand("nodes", "Nœuds de la communauté francophone"),
            BotCommand("deleguer", "Comment déléguer ses NYM"),
            BotCommand("ajouter", "Inscrire mon nœud"),
            BotCommand("retirer", "Retirer mon nœud"),
            BotCommand("help", "Aide"),
        ])

    # ── Liste des nœuds (data/nodes.json) ────────────────────────────────────

    def charger_liste(self):
        """Relu à chaque commande : une modification de nodes.json est prise
        en compte sans redémarrer le bot. Fichier illisible : dernière liste lue."""
        try:
            with open(self.filePath, "r", encoding="utf-8") as fp:
                self.liste = json.load(fp)
        except (OSError, json.JSONDecodeError) as e:
            logger.error("Lecture de %s impossible : %s", self.filePath, e)
        return self.liste

    @staticmethod
    def reference(entree: dict):
        """Numéro de nœud (int) si renseigné, sinon clé d'identité (anciennes entrées)."""
        nid = (entree or {}).get("node_id")
        if nid is not None and str(nid).strip().lstrip("#").isdigit():
            return int(str(nid).strip().lstrip("#"))
        return (entree or {}).get("idkey") or None

    def entrees(self) -> list[dict]:
        """Entrées de `nodes`, puis les nœuds inscrits avec /ajouter, puis les
        anciennes clés `mixnodes` et `gateways` (toujours acceptées), sans
        doublon. Chaque entrée reçoit sa `ref`."""
        listes = (self.liste.get("nodes"), self.inscrits.lire(),
                  self.liste.get("mixnodes"), self.liste.get("gateways"))
        vues, out = set(), []
        for liste in listes:
            for entree in liste or []:
                ref = self.reference(entree)
                if ref is None:
                    logger.warning("Entrée sans node_id ni idkey ignorée : %s", entree)
                elif ref not in vues:
                    vues.add(ref)
                    out.append({**entree, "ref": ref})
        return out

    # ── Mise en forme ────────────────────────────────────────────────────────

    @staticmethod
    def formatNode(entree: dict, etat: dict) -> str:
        nom = etat.get("moniker") or entree.get("name") or f"Nœud #{etat['node_id']}"
        lignes = [f"<b>{_e(nom)}</b>"]

        users = entree.get("user") or []
        if isinstance(users, str):
            users = [users]
        users = [str(u).strip().lstrip("@") for u in users if str(u).strip().lstrip("@")]
        if users:
            lignes.append("👤 " + ", ".join(f"@{_e(u)}" for u in users))

        pays = Utils.pays(etat.get("pays"))
        if pays:
            lignes.append(f"📍 {pays}")

        sat = etat.get("saturation")
        if sat is not None:
            voyant = f"{STATE_INACTIVE} saturé" if sat >= SATURE else f"{STATE_ACTIVE} délégations ouvertes"
            lignes.append(f"⚖️ Saturation : {sat * 100:.2f} % — {voyant}")
        else:
            lignes.append(f"⚖️ Saturation : {STATE_ERROR} indisponible")

        version, retard = etat.get("version"), etat.get("versions_retard")
        if version or retard is not None:
            etat_maj = ("✅ à jour" if retard == 0 else
                        f"⚠️ {retard} version{'s' if retard > 1 else ''} de retard" if retard
                        else "❔ non évalué")    # le réseau ne note plus ce nœud
            lignes.append("🧩 Version " + " — ".join(x for x in (_e(version or "?"), etat_maj) if x))

        if etat.get("idkey"):
            lignes.append(f"🔑 <code>{_e(etat['idkey'])}</code>")
        lignes.append(f'🔎 <a href="{_e(etat["explorer"])}">Explorer</a> (nœud #{etat["node_id"]})')
        return "\n".join(lignes)

    @staticmethod
    def formatHorsLigne(entrees: list[dict]) -> str:
        """API Nym injoignable : la liste seule, sans chiffres."""
        blocs = [f"{STATE_ERROR} <i>API Nym indisponible, chiffres absents. Réessayez dans quelques minutes.</i>"]
        for entree in entrees:
            ref = entree["ref"]
            nom = entree.get("name") or (f"Nœud #{ref}" if isinstance(ref, int) else ref[:8] + "…")
            blocs.append(f"<b>{_e(nom)}</b>")
        return "\n\n".join(blocs)

    @staticmethod
    def formatLinks(liste: dict) -> str:
        return "\n".join(f'🔗 <a href="{_e(l["link"])}">{_e(l["description"])}</a>'
                         for l in liste.get("links") or [] if l.get("link"))

    async def blocs(self, bot_username: str | None = None) -> list[str]:
        """Message découpé en blocs (nœuds, puis pied de message)."""
        self.charger_liste()
        entrees = self.entrees()
        etats, reseau_lu = await nym_api.etat_des_noeuds([e["ref"] for e in entrees])

        if not reseau_lu:
            blocs = [self.formatHorsLigne(entrees)]
        else:
            introuvables = [str(et["ref"]) for et in etats if not et["trouve"]]
            if introuvables:
                logger.warning("Nœuds introuvables sur le réseau (plus bondés ?) : %s",
                               ", ".join(introuvables))
            # Un même nœud peut figurer par son numéro et par sa clé d'identité
            # (anciennes listes) : la première occurrence l'emporte.
            vus, blocs = set(), []
            for en, et in zip(entrees, etats):
                if et["trouve"] and et["node_id"] not in vus:
                    vus.add(et["node_id"])
                    blocs.append(self.formatNode(en, et))
            if not blocs:
                blocs.append("Aucun nœud de la liste n'est actuellement bondé sur le réseau Nym.")

        pied = ["💡 Comment déléguer : /deleguer"]
        if bot_username:
            # Lien profond : ouvre la discussion privée et lance /ajouter.
            pied.append(f'🛰️ Tu es opérateur ? <a href="https://t.me/{_e(bot_username)}?start=ajouter">'
                        "Inscris ton nœud</a>")
        liens = self.formatLinks(self.liste)
        if liens:
            pied.append(liens)
        blocs.append("\n".join(pied))
        return blocs

    @staticmethod
    def decouper(blocs: list[str]) -> list[str]:
        """Regroupe les blocs en messages sous la limite de Telegram."""
        messages, courant = [], ""
        for bloc in blocs:
            if courant and len(courant) + 2 + len(bloc) > TELEGRAM_MAX:
                messages.append(courant)
                courant = bloc
            else:
                courant = f"{courant}\n\n{bloc}" if courant else bloc
        if courant:
            messages.append(courant)
        return messages

    async def envoyer(self, update: Update, context: ContextTypes.DEFAULT_TYPE, entete: str = ""):
        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
        blocs = await self.blocs(context.bot.username)
        if entete:
            blocs.insert(0, entete)
        for message in self.decouper(blocs):
            await update.effective_message.reply_text(
                message, parse_mode=ParseMode.HTML, link_preview_options=SANS_APERCU)

    # ── Commandes ────────────────────────────────────────────────────────────

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(update, context, f"Bonjour ! Voici les nœuds Nym de la {COMMUNAUTE} :")

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.effective_message.reply_text(
            "Commandes disponibles :\n"
            "/nodes (ou /n, /mixnodes, /m) - nœuds de la communauté, avec leur saturation\n"
            "/deleguer - comment déléguer ses NYM\n"
            "/ajouter - inscrire ton nœud (en privé avec le bot)\n"
            "/retirer 1234 - retirer un nœud que tu as inscrit\n"
            "/annuler - abandonner une inscription en cours\n"
            "/help - cette aide")

    async def getNodes(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(update, context)

    async def deleguer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.repondre(update, GUIDE_DELEGATION)

    # ── Inscription par l'opérateur (en privé) ──────────────────────────────

    @staticmethod
    async def repondre(update: Update, texte: str):
        await update.effective_message.reply_text(
            texte, parse_mode=ParseMode.HTML, link_preview_options=SANS_APERCU)

    @staticmethod
    def numero(texte: str) -> int | None:
        t = (texte or "").strip().lstrip("#")
        return int(t) if t.isdigit() and 0 < int(t) < 10_000_000 else None

    async def en_prive(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Dans un groupe : renvoie vers une discussion privée avec le bot."""
        lien = f"https://t.me/{context.bot.username}?start=ajouter"
        await self.repondre(update, f'Ça se passe en privé : <a href="{lien}">écris-moi ici</a>.')

    async def ajouter_debut(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # « /ajouter 1234 » : le numéro est déjà donné.
        if context.args and context.args[0] != "ajouter":
            return await self.ajouter_numero(update, context, context.args[0])
        await self.repondre(update, "Quel est le <b>numéro de ton nœud</b> (node id) ?\n"
                                    "<i>/annuler pour abandonner</i>")
        return NUMERO

    async def ajouter_numero(self, update: Update, context: ContextTypes.DEFAULT_TYPE, texte=None):
        nid = self.numero(texte if texte is not None else update.effective_message.text)
        if nid is None:
            await self.repondre(update, "Il me faut un nombre, par exemple <code>1234</code>.")
            return NUMERO

        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
        etats, reseau_lu = await nym_api.etat_des_noeuds([nid])
        if not reseau_lu:
            await self.repondre(update, f"{STATE_ERROR} L'API Nym ne répond pas, réessaie dans quelques minutes.")
            return ConversationHandler.END
        etat = etats[0]
        if not etat["trouve"]:
            await self.repondre(update, f"Aucun nœud bondé ne porte le numéro {nid}. Vérifie-le et renvoie-le.")
            return NUMERO

        self.charger_liste()
        refs = {e["ref"] for e in self.entrees()}
        if nid in refs or (etat.get("idkey") and etat["idkey"] in refs):
            await self.repondre(update, f"Le nœud #{nid} est déjà dans la liste. Tape /nodes pour la voir.")
            return ConversationHandler.END

        context.user_data["ajout_noeud"] = nid
        exemple = f"@{update.effective_user.username}" if update.effective_user.username else "@ton_pseudo"
        await self.repondre(update, self.formatNode({}, etat)
                            + f"\n\nC'est bien lui ? Alors quel est ton <b>pseudo Telegram</b> "
                              f"(par exemple {_e(exemple)}) ?")
        return PSEUDO

    async def ajouter_pseudo(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        pseudo = pseudo_valide(update.effective_message.text)
        if pseudo is None:
            await self.repondre(update, "Ce n'est pas un pseudo Telegram valide (5 à 32 caractères : "
                                        "lettres, chiffres, _). Réessaie, par exemple <code>@ton_pseudo</code>.")
            return PSEUDO

        nid = context.user_data.pop("ajout_noeud", None)
        if nid is None:
            return ConversationHandler.END
        refus = await self.inscrits.ajouter(nid, pseudo, update.effective_user.id)
        if refus == "deja":
            await self.repondre(update, f"Le nœud #{nid} vient d'être inscrit par quelqu'un d'autre.")
        elif refus == "limite":
            await self.repondre(update, f"Tu as déjà inscrit {MAX_PAR_PERSONNE} nœuds, c'est le maximum.")
        else:
            await self.repondre(update, f"{STATE_ACTIVE} Nœud #{nid} inscrit avec @{_e(pseudo)} ! "
                                        f"Il apparaît maintenant dans /nodes.\n"
                                        f"Pour le retirer un jour : <code>/retirer {nid}</code>")
        return ConversationHandler.END

    async def annuler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data.pop("ajout_noeud", None)
        await self.repondre(update, "Inscription abandonnée.")
        return ConversationHandler.END

    async def retirer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        nid = self.numero(context.args[0]) if context.args else None
        if nid is None:
            await self.repondre(update, "Donne le numéro du nœud, par exemple <code>/retirer 1234</code>.")
            return
        refus = await self.inscrits.retirer(nid, update.effective_user.id)
        if refus == "absent":
            self.charger_liste()
            dans_liste = any(self.reference(e) == nid for e in self.liste.get("nodes") or [])
            await self.repondre(update, f"Le nœud #{nid} fait partie de la liste d'origine du bot : "
                                        "il ne peut pas être retiré ici." if dans_liste
                                else f"Le nœud #{nid} n'a pas été inscrit avec /ajouter.")
        elif refus == "pas_a_toi":
            await self.repondre(update, "Seule la personne qui a inscrit ce nœud peut le retirer.")
        else:
            await self.repondre(update, f"Nœud #{nid} retiré de la liste.")

    @staticmethod
    async def erreur(update: object, context: ContextTypes.DEFAULT_TYPE):
        logger.error("Erreur pendant le traitement d'une commande", exc_info=context.error)
