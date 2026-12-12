import html
import json
import logging

from telegram import BotCommand, LinkPreviewOptions, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

import nym_api
from utils import Utils

logger = logging.getLogger(__name__)

STATE_INACTIVE = "🟥"
STATE_ACTIVE = "🟩"
STATE_ERROR = "🟨"
SATURE = 0.99                # au-delà, les délégations ne rapportent plus rien

TELEGRAM_MAX = 4000          # limite Telegram : 4096 caractères par message
SANS_APERCU = LinkPreviewOptions(is_disabled=True)
COMMUNAUTE = '<a href="https://t.me/nymfrench">communauté francophone</a>'


def _e(v) -> str:
    return html.escape(str(v), quote=False)


class TelegramBot:

    def __init__(self, telegramToken, filePath):
        self.filePath = filePath
        self.liste = {}
        self.charger_liste()

        self.app = Application.builder().token(telegramToken).post_init(self._post_init).build()
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("help", self.help))
        self.app.add_handler(CommandHandler(["nodes", "n", "mixnodes", "m"], self.getNodes))
        self.app.add_error_handler(self.erreur)

    def startBot(self):
        logger.info("Démarrage du bot")
        self.app.run_polling(bootstrap_retries=-1, allowed_updates=Update.ALL_TYPES)

    @staticmethod
    async def _post_init(app: Application):
        await app.bot.set_my_commands([
            BotCommand("nodes", "Nœuds de la communauté francophone"),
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
        """Entrées de `nodes`, puis des anciennes clés `mixnodes` et `gateways`
        (toujours acceptées), sans doublon. Chaque entrée reçoit sa `ref`."""
        vues, out = set(), []
        for cle in ("nodes", "mixnodes", "gateways"):
            for entree in self.liste.get(cle) or []:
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

        lieu = " ".join(x for x in (_e(etat.get("ville") or ""), Utils.flag(etat.get("pays"))) if x)
        if lieu:
            lignes.append(f"📍 {lieu}")

        sat = etat.get("saturation")
        if sat is not None:
            voyant = f"{STATE_INACTIVE} saturé" if sat >= SATURE else f"{STATE_ACTIVE} délégations ouvertes"
            lignes.append(f"⚖️ Saturation : {sat * 100:.2f} % — {voyant}")
        else:
            lignes.append(f"⚖️ Saturation : {STATE_ERROR} indisponible")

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

    async def blocs(self) -> list[str]:
        """Message découpé en blocs (sections, nœuds, liens)."""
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
            blocs = [self.formatNode(en, et) for en, et in zip(entrees, etats) if et["trouve"]]
            if not blocs:
                blocs.append("Aucun nœud de la liste n'est actuellement bondé sur le réseau Nym.")

        liens = self.formatLinks(self.liste)
        if liens:
            blocs.append(liens)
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
        blocs = await self.blocs()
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
            "/help - cette aide")

    async def getNodes(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(update, context)

    @staticmethod
    async def erreur(update: object, context: ContextTypes.DEFAULT_TYPE):
        logger.error("Erreur pendant le traitement d'une commande", exc_info=context.error)
