"""
Données publiques des nœuds Nym, lues automatiquement à partir du numéro
de nœud (node_id) inscrit dans data/nodes.json (ou de la clé d'identité,
pour les anciennes entrées).

SOURCES (officielles d'abord)
-----------------------------
- API Nym (validator.nymtech.net) :
  `nym-nodes/bonded` (node_id ↔ clé d'identité, hôte et port HTTP du nœud),
  `nym-nodes/stake-saturation/{id}`, `nym-nodes/annotation/{id}` (versions
  de retard), `nym-nodes/described` (version installée, pays ; ~1,7 Mo, un
  seul appel pour tous les nœuds, réduit avant mise en cache).
- Le nœud lui-même : `http://<hôte>:<port>/api/v1/description`, nom choisi
  par l'opérateur (moniker). Les adresses privées ou locales sont refusées.
- Spectre (complément facultatif) : le nom, seulement si le nœud ne répond
  pas lui-même. Si Spectre disparaît, ces nœuds-là prennent le nom écrit
  dans nodes.json, ou « Nœud #N ».

ROBUSTESSE
----------
Chaque source a son cache. Une source en panne renvoie le dernier résultat
connu (ou None) : le bot répond toujours, avec moins de détails, et ne fait
jamais d'erreur parce qu'un nœud ou une API est muet.
"""
import asyncio
import ipaddress
import logging
import socket
import time
from typing import Any, Callable, Optional

import httpx

logger = logging.getLogger(__name__)

NYM_API = "https://validator.nymtech.net/api/v1"
SPECTRE_API = "https://api.nym.spectredao.net/api/v1"
EXPLORER_URL = "https://nym.com/explorer/nym-node/{node_id}"

USER_AGENT = "nymfrench-bot (bot Telegram de la communaute Nym francophone)"
TIMEOUT = 20.0
TIMEOUT_COURT = 6.0          # nœud lui-même, Spectre : compléments, ne doivent pas ralentir
TTL = 5 * 60                 # bonded, saturation, annotation, Spectre
TTL_LONG = 30 * 60           # described (lourd), description publiée par le nœud

_cache: dict[str, tuple[float, Any]] = {}


def _float(v: Any) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _texte(v: Any, n: int = 100) -> Optional[str]:
    return str(v).strip()[:n] or None if v else None


async def _source(client: httpx.AsyncClient, cle: str, url: str, *, ttl: float = TTL,
                  timeout: float = TIMEOUT, reduire: Callable[[Any], Any] | None = None,
                  silencieux: bool = False) -> Any:
    """JSON de `url`, en cache `ttl` sous `cle`. Échec : dernier résultat connu, ou
    None (mis en cache lui aussi en mode silencieux, pour ne pas relancer un
    nœud muet à chaque commande)."""
    maintenant = time.monotonic()
    connu = _cache.get(cle)
    if connu and maintenant - connu[0] < ttl:
        return connu[1]
    try:
        r = await client.get(url, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        if reduire:
            data = reduire(data)
    except Exception as e:  # noqa: BLE001 — une source en panne ne bloque pas le bot
        if silencieux:
            logger.info("Pas de réponse de %s (%s)", url, type(e).__name__)
            _cache[cle] = (maintenant, connu[1] if connu else None)
        else:
            logger.warning("Source indisponible %s (%s: %s)", url, type(e).__name__, e)
        return connu[1] if connu else None
    _cache[cle] = (maintenant, data)
    return data


# ── Réductions des réponses avant mise en cache ─────────────────────────────

def _reduire_bonded(data: dict) -> dict[int, dict]:
    """Liste des nœuds bondés → {node_id: {identity_key, hote, port}}."""
    out = {}
    for n in (data or {}).get("data", []):
        info = n.get("bond_information") or {}
        if info.get("node_id") is None:
            continue
        node = info.get("node") or {}
        out[int(info["node_id"])] = {
            "identity_key": node.get("identity_key"),
            "hote": str(node.get("host") or "").strip() or None,
            "port": node.get("custom_http_port") or 8080,
        }
    return out


def _reduire_described(data: dict) -> dict[int, dict]:
    """Description de tous les nœuds → {node_id: {version, pays}}."""
    out = {}
    for n in (data or {}).get("data", []):
        desc = n.get("description") or {}
        if n.get("node_id") is None:
            continue
        out[int(n["node_id"])] = {
            "version": (desc.get("build_information") or {}).get("build_version"),
            "pays": (desc.get("auxiliary_details") or {}).get("location"),
        }
    return out


def _reduire_spectre(data: dict) -> dict:
    return {"moniker": _texte(((data or {}).get("self_description") or {}).get("moniker"))}


def _reduire_description(data: dict) -> dict:
    return {"moniker": _texte((data or {}).get("moniker")) if isinstance(data, dict) else None}


# ── Nom publié par le nœud lui-même ─────────────────────────────────────────

async def _adresse_publique(hote: str) -> bool:
    """Vrai si toutes les adresses de `hote` sont publiques : on ne laisse pas un
    nœud déclaré avec 127.0.0.1 ou une IP privée faire interroger le serveur du bot."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(hote, None, type=socket.SOCK_STREAM)
        ips = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos}
    except (OSError, ValueError):
        return False
    return bool(ips) and all(ip.is_global for ip in ips)


async def _description_du_noeud(client: httpx.AsyncClient, nid: int, bond: dict) -> Optional[dict]:
    hote = (bond.get("hote") or "").strip("[]")
    if not hote:
        return None
    cle = f"description:{nid}"
    connu = _cache.get(cle)
    if connu and time.monotonic() - connu[0] < TTL_LONG:
        return connu[1]
    if not await _adresse_publique(hote):
        _cache[cle] = (time.monotonic(), None)
        return None
    url_hote = f"[{hote}]" if ":" in hote else hote          # IPv6
    try:
        port = int(bond.get("port") or 8080)
    except (TypeError, ValueError):
        port = 8080
    return await _source(client, cle, f"http://{url_hote}:{port}/api/v1/description",
                         ttl=TTL_LONG, timeout=TIMEOUT_COURT,
                         reduire=_reduire_description, silencieux=True)


# ── Assemblage ──────────────────────────────────────────────────────────────

async def _noeud(client: httpx.AsyncClient, ref, nid: int, bond: dict,
                 described: Optional[dict]) -> dict:
    saturation, annotation, propre, spectre = await asyncio.gather(
        _source(client, f"saturation:{nid}", f"{NYM_API}/nym-nodes/stake-saturation/{nid}"),
        _source(client, f"annotation:{nid}", f"{NYM_API}/nym-nodes/annotation/{nid}"),
        _description_du_noeud(client, nid, bond),
        _source(client, f"spectre:{nid}", f"{SPECTRE_API}/nodes/{nid}",
                timeout=TIMEOUT_COURT, reduire=_reduire_spectre, silencieux=True),
    )
    desc = (described or {}).get(nid) or {}
    sp = spectre if isinstance(spectre, dict) else {}
    cfg = (((annotation or {}).get("annotation") or {}).get("detailed_performance") or {}) \
        .get("config_score") or {}
    retard = cfg.get("versions_behind")
    return {
        "trouve": True,
        "ref": ref,
        "node_id": nid,
        "idkey": bond.get("identity_key"),
        # Nom : 1) publié par le nœud, 2) Spectre ; sinon nodes.json (bot.py)
        "moniker": (propre or {}).get("moniker") or sp.get("moniker"),
        "pays": desc.get("pays"),          # déclaré par l'opérateur (API officielle)
        "version": desc.get("version"),
        "versions_retard": retard if isinstance(retard, int) else None,
        "saturation": _float((saturation or {}).get("saturation")),
        "explorer": EXPLORER_URL.format(node_id=nid),
    }


async def etat_des_noeuds(refs: list) -> tuple[list[dict], bool]:
    """État de chaque nœud, dans l'ordre donné. Une référence est un numéro
    de nœud (node_id, int) ou, pour les anciennes entrées, une clé d'identité (str).

    Renvoie (nœuds, réseau_lu). `réseau_lu` est faux si la liste des nœuds
    bondés n'a pas pu être lue : aucun nœud n'est alors résolu."""
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT},
                                 follow_redirects=False) as client:
        bonded, described = await asyncio.gather(
            _source(client, "bonded", f"{NYM_API}/nym-nodes/bonded?per_page=2000",
                    timeout=40.0, reduire=_reduire_bonded),
            _source(client, "described", f"{NYM_API}/nym-nodes/described?per_page=2000",
                    ttl=TTL_LONG, timeout=40.0, reduire=_reduire_described),
        )
        if bonded is None:
            return [{"trouve": False, "ref": r} for r in refs], False
        par_cle = {b["identity_key"]: nid for nid, b in bonded.items() if b.get("identity_key")}

        def node_id(ref) -> Optional[int]:
            if isinstance(ref, int):
                return ref if ref in bonded else None
            return par_cle.get(ref)

        noeuds = await asyncio.gather(*(
            _noeud(client, r, node_id(r), bonded[node_id(r)], described)
            if node_id(r) is not None
            else asyncio.sleep(0, result={"trouve": False, "ref": r})
            for r in refs))
    return list(noeuds), True
