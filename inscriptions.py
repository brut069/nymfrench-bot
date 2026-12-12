"""
Nœuds inscrits par les opérateurs eux-mêmes, avec /ajouter dans le bot.

Stockés à part de data/nodes.json (la liste tenue à la main, dans git) :
fichier JSON écrit par le bot, chemin donné par INSCRITS_FILE
(par défaut state/inscrits.json). Une entrée :
  {"user": "pseudo", "node_id": 1234, "declare_par": <id Telegram>, "le": "AAAA-MM-JJ"}
`declare_par` (identifiant numérique, jamais affiché) sert seulement à
réserver /retirer à celui qui a inscrit le nœud.
"""
import asyncio
import json
import logging
import os
import re
from datetime import date

logger = logging.getLogger(__name__)

MAX_PAR_PERSONNE = 10
PSEUDO_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")   # règles des pseudos Telegram


def pseudo_valide(texte: str) -> str | None:
    """'@Mon_Pseudo' ou 'Mon_Pseudo' → 'Mon_Pseudo' ; None si ce n'est pas un pseudo Telegram."""
    p = (texte or "").strip().lstrip("@")
    return p if PSEUDO_RE.match(p) else None


class Inscriptions:

    def __init__(self, chemin: str):
        self.chemin = chemin
        self._verrou = asyncio.Lock()

    def lire(self) -> list[dict]:
        try:
            with open(self.chemin, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            return data if isinstance(data, list) else []
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as e:
            logger.error("Lecture de %s impossible : %s", self.chemin, e)
            return []

    def _ecrire(self, entrees: list[dict]) -> None:
        dossier = os.path.dirname(self.chemin)
        if dossier:
            os.makedirs(dossier, exist_ok=True)
        tmp = self.chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(entrees, fp, ensure_ascii=False, indent=2)
        os.replace(tmp, self.chemin)      # jamais de fichier à moitié écrit

    async def ajouter(self, node_id: int, pseudo: str, declare_par: int) -> str | None:
        """Inscrit le nœud ; renvoie un motif de refus, ou None si c'est fait."""
        async with self._verrou:
            entrees = self.lire()
            if any(e.get("node_id") == node_id for e in entrees):
                return "deja"
            if sum(1 for e in entrees if e.get("declare_par") == declare_par) >= MAX_PAR_PERSONNE:
                return "limite"
            entrees.append({"user": pseudo, "node_id": node_id,
                            "declare_par": declare_par, "le": date.today().isoformat()})
            self._ecrire(entrees)
        logger.info("Nœud %s inscrit (@%s)", node_id, pseudo)
        return None

    async def retirer(self, node_id: int, demande_par: int) -> str | None:
        """Retire le nœud ; renvoie un motif de refus, ou None si c'est fait."""
        async with self._verrou:
            entrees = self.lire()
            cible = next((e for e in entrees if e.get("node_id") == node_id), None)
            if cible is None:
                return "absent"
            if cible.get("declare_par") != demande_par:
                return "pas_a_toi"
            self._ecrire([e for e in entrees if e is not cible])
        logger.info("Nœud %s retiré", node_id)
        return None
