"""Confere no site legado quais restrições sem data já foram liberadas.

A biblioteca pode liberar trabalhos depois do dump. O manifesto mantém
os embargos com data definida na origem.
"""
from __future__ import annotations

import html
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

from dspace_migration.access import read_access_policies, write_access_policies


logger = logging.getLogger(__name__)
DEFAULT_LEGACY_URL = "https://ud10.arapiraca.ufal.br/repositorio/publicacoes"
REQUEST_INTERVAL_SECONDS = 0.3
_HREF_RE = re.compile(r'<a\b[^>]*\bhref="([^"]*)"')


@dataclass
class LegacyAccessResult:
    checked: int = 0
    released: int = 0
    closed: int = 0
    embargoes_preserved: int = 0


def page_shows_file(page: str) -> bool:
    """O site só cria o link quando o trabalho e o anexo estão liberados."""
    return any(
        "/web/content" in link and "model=ud.biblioteca.anexo" in link
        for link in map(html.unescape, _HREF_RE.findall(page))
    )


def _fetch(url: str) -> str:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.text


def sync_legacy_access(
    saf_bundle_dir: str | Path | None = None,
    legacy_url: str | None = None,
    *,
    dry_run: bool = False,
) -> LegacyAccessResult:
    """Atualiza as restrições sem data e preserva os embargos agendados.

    Consulta só as publicações com restrição sem data, pois cada consulta soma
    uma visualização no legado. Uma falha de rede interrompe a execução sem
    alterar o manifesto.
    """
    load_dotenv()
    saf_dir = Path(saf_bundle_dir or os.getenv("SAF_BUNDLE_DIR", "saf_bundle")).expanduser()
    base_url = (legacy_url or os.getenv("LEGACY_SITE_URL") or DEFAULT_LEGACY_URL).rstrip("/")
    policies = read_access_policies(saf_dir)
    result = LegacyAccessResult()
    released_ids: set[int] = set()

    for source_id, policy in policies.items():
        if policy.access_type == "embargo":
            result.embargoes_preserved += 1
            continue

        result.checked += 1
        if page_shows_file(_fetch(f"{base_url}/{source_id}")):
            released_ids.add(source_id)
            logger.info("item_%s: liberado no site legado.", source_id)
        else:
            result.closed += 1
        time.sleep(REQUEST_INTERVAL_SECONDS)

    result.released = len(released_ids)
    if released_ids and not dry_run:
        write_access_policies(saf_dir, {
            source_id: policy for source_id, policy in policies.items()
            if source_id not in released_ids
        })
    return result
