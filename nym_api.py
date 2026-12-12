"""
Données publiques des nœuds Nym, lues automatiquement à partir du numéro
de nœud (node_id) inscrit dans data/nodes.json (ou de la clé d'identité,
pour les anciennes entrées).

SOURCES
-------
- API officielle Nym : `nym-nodes/bonded` (node_id ↔ clé d'identité),
  `nym-nodes/stake-saturation/{id}`.
- Spectre (facultatif) : nom choisi par l'opérateur (moniker), ville, pays,
  version installée et nombre de versions de retard.

ROBUSTESSE
----------
Chaque source a son cache de quelques minutes. Une source en panne renvoie
le dernier résultat connu (ou None) : le bot répond toujours, avec moins de
détails, et ne fait jamais d'erreur parce qu'un nœud ou une API est muet.
"""
import asyncio
import logging
import time
from typing import Any, Callable, Optional

import httpx

logger = logging.getLogger(__name__)

NYM_API = "https://validator.nymtech.net/api/v1"
SPECTRE_API = "https://api.nym.spectredao.net/api/v1"
EXPLORER_URL = "https://explorer.nym.spectredao.net/nodes/{node_id}"

USER_AGENT = "nymfrench-bot (bot Telegram de la communaute Nym francophone)"
TIMEOUT = 20.0
TIMEOUT_SPECTRE = 8.0
TTL = 5 * 60

_cache: dict[str, tuple[float, Any]] = {}


def _float(v: Any) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


async def _source(client: httpx.AsyncClient, cle: str, url: str, *,
                  timeout: float = TIMEOUT,
                  reduire: Callable[[Any], Any] | None = None) -> Any:
    """JSON de `url`, en cache TTL sous `cle`. Échec : dernier résultat connu ou None."""
    maintenant = time.monotonic()
    connu = _cache.get(cle)
    if connu and maintenant - connu[0] < TTL:
        return connu[1]
    try:
        r = await client.get(url, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        if reduire:
            data = reduire(data)
    except Exception as e:  # noqa: BLE001 — une source en panne ne bloque pas le bot
        logger.warning("Source indisponible %s (%s: %s)", url, type(e).__name__, e)
        return connu[1] if connu else None
    _cache[cle] = (maintenant, data)
    return data


def _reduire_bonded(data: dict) -> dict[int, Optional[str]]:
    """Liste des nœuds bondés → {node_id: identity_key}."""
    out = {}
    for n in (data or {}).get("data", []):
        info = n.get("bond_information") or {}
        if info.get("node_id") is not None:
            out[int(info["node_id"])] = (info.get("node") or {}).get("identity_key")
    return out


def _reduire_spectre(data: dict) -> dict:
    geo = (data or {}).get("geoip") or {}
    moniker = ((data or {}).get("self_description") or {}).get("moniker")
    build = ((data or {}).get("description") or {}).get("build_information") or {}
    retard = (data or {}).get("versions_behind")
    return {
        "moniker": str(moniker).strip()[:100] or None if moniker else None,
        "ville": geo.get("city"),
        "pays": geo.get("country"),
        "version": build.get("build_version"),
        # Retard compté par le réseau Nym : la version de référence n'avance que
        # quelques jours après une release, un nœud qui suit vite reste « à jour ».
        "versions_retard": retard if isinstance(retard, int) else None,
    }


async def _noeud(client: httpx.AsyncClient, ref, nid: int, idkey: Optional[str]) -> dict:
    saturation, spectre = await asyncio.gather(
        _source(client, f"saturation:{nid}", f"{NYM_API}/nym-nodes/stake-saturation/{nid}"),
        _source(client, f"spectre:{nid}", f"{SPECTRE_API}/nodes/{nid}",
                timeout=TIMEOUT_SPECTRE, reduire=_reduire_spectre),
    )
    sp = spectre if isinstance(spectre, dict) else {}
    return {
        "trouve": True,
        "ref": ref,
        "node_id": nid,
        "idkey": idkey,
        "moniker": sp.get("moniker"),
        "ville": sp.get("ville"),
        "pays": sp.get("pays"),
        "version": sp.get("version"),
        "versions_retard": sp.get("versions_retard"),
        "saturation": _float((saturation or {}).get("saturation")),
        "explorer": EXPLORER_URL.format(node_id=nid),
    }


async def etat_des_noeuds(refs: list) -> tuple[list[dict], bool]:
    """État de chaque nœud, dans l'ordre donné. Une référence est un numéro
    de nœud (node_id, int) ou, pour les anciennes entrées, une clé d'identité (str).

    Renvoie (nœuds, réseau_lu). `réseau_lu` est faux si la liste des nœuds
    bondés n'a pas pu être lue : aucun nœud n'est alors résolu."""
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT},
                                 follow_redirects=True) as client:
        bonded = await _source(client, "bonded", f"{NYM_API}/nym-nodes/bonded?per_page=2000",
                               timeout=40.0, reduire=_reduire_bonded)
        if bonded is None:
            return [{"trouve": False, "ref": r} for r in refs], False
        par_cle = {k: nid for nid, k in bonded.items() if k}

        def node_id(ref) -> Optional[int]:
            if isinstance(ref, int):
                return ref if ref in bonded else None
            return par_cle.get(ref)

        noeuds = await asyncio.gather(*(
            _noeud(client, r, node_id(r), bonded[node_id(r)]) if node_id(r) is not None
            else asyncio.sleep(0, result={"trouve": False, "ref": r})
            for r in refs))
    return list(noeuds), True
