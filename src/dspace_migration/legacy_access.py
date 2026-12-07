"""Confere no site legado quais publicações protegidas já estão liberadas.

O dump envelhece: a biblioteca libera trabalhos depois dele. O site é a
referência do que o público pode abrir, então este passo atualiza o manifesto
de acesso antes da extração dos arquivos.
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

from dspace_migration.access import (
    AccessPolicy,
    read_access_policies,
    write_access_policies,
)


logger = logging.getLogger(__name__)
DEFAULT_LEGACY_URL = "https://ud10.arapiraca.ufal.br/repositorio/publicacoes"
REQUEST_INTERVAL_SECONDS = 0.3
_HREF_RE = re.compile(r'<a\b[^>]*\bhref="([^"]*)"')


@dataclass
class LegacyAccessResult:
    checked: int = 0
    released: int = 0
    closed: int = 0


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
    """Libera no manifesto o que o site exibe e restringe o que ele oculta.

    Consulta só as publicações protegidas no manifesto, pois cada consulta soma
    uma visualização no legado. Uma falha de rede interrompe a execução sem
    alterar o manifesto.
    """
    load_dotenv()
    saf_dir = Path(saf_bundle_dir or os.getenv("SAF_BUNDLE_DIR", "saf_bundle")).expanduser()
    base_url = (legacy_url or os.getenv("LEGACY_SITE_URL") or DEFAULT_LEGACY_URL).rstrip("/")
    policies: dict[int, AccessPolicy | None] = dict(read_access_policies(saf_dir))
    result = LegacyAccessResult(checked=len(policies))

    for source_id, policy in policies.items():
        if page_shows_file(_fetch(f"{base_url}/{source_id}")):
            policies[source_id] = None
            result.released += 1
            logger.info("item_%s: liberado no site legado.", source_id)
        else:
            policies[source_id] = AccessPolicy("restricted", reason=policy.reason)
            result.closed += 1
        time.sleep(REQUEST_INTERVAL_SECONDS)

    if policies and not dry_run:
        write_access_policies(saf_dir, policies)
    return result
