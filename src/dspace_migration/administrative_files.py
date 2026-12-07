"""Envia os documentos administrativos do SAF a itens já importados.

Uma importação SAF nova já cria o bundle pelo ``contents``. Este comando
completa itens importados antes dele e confere, nos dois casos, que só
administradores leem os arquivos.
"""
from __future__ import annotations

import logging
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from dspace_rest_client.client import DSpaceClient
from dspace_rest_client.models import Item

from dspace_migration.access import (
    ADMINISTRATIVE_BUNDLE,
    SAF_RESTRICTED_GROUP,
    contents_entry_filename,
    is_administrative_contents_entry,
)
from dspace_migration.statistics import read_mapfiles


logger = logging.getLogger(__name__)


class ExposedFilesError(RuntimeError):
    """O DSpace concede leitura do bundle a quem não é administrador."""


@dataclass
class AdministrativeFilesResult:
    items: int = 0
    uploaded: int = 0
    unchanged: int = 0
    without_handle: int = 0


def find_administrative_files(saf_bundle_dir: Path) -> dict[int, list[Path]]:
    """Lê os ``contents`` e devolve os documentos administrativos por publicação."""
    files: dict[int, list[Path]] = {}
    for contents in sorted(saf_bundle_dir.rglob("item_*/contents")):
        match = re.fullmatch(r"item_(\d+)", contents.parent.name)
        if match is None:
            continue
        paths = [
            contents.parent / contents_entry_filename(line)
            for line in contents.read_text(encoding="utf-8").splitlines()
            if is_administrative_contents_entry(line)
        ]
        if paths:
            files[int(match.group(1))] = paths
    return files


def _ensure_restricted(client: DSpaceClient, uuid: str, label: str) -> None:
    """Falha se houver política para alguém além do grupo Administrator."""
    policies = client.get_resource_policies_iter(parent=uuid, embeds=["group"])
    for policy in policies:
        group = (policy.embedded or {}).get("group") or {}
        if group.get("name") != SAF_RESTRICTED_GROUP:
            raise ExposedFilesError(
                f"{label} não está restrito a administradores. Inclua "
                f"{ADMINISTRATIVE_BUNDLE} em core.authorization.restricted-bundle, "
                "recrie o backend e corrija as políticas existentes."
            )


def _sync_item(
    client: DSpaceClient,
    item: Item,
    paths: list[Path],
    result: AdministrativeFilesResult,
    *,
    dry_run: bool,
) -> None:
    bundle = next(
        (b for b in client.get_bundles_iter(parent=item) if b.name == ADMINISTRATIVE_BUNDLE),
        None,
    )
    existing = set()
    if bundle is not None:
        _ensure_restricted(client, bundle.uuid, f"Bundle do item {item.handle}")
        for bitstream in client.get_bitstreams_iter(bundle=bundle):
            _ensure_restricted(client, bitstream.uuid, f"Arquivo {bitstream.name}")
            existing.add(bitstream.name)

    missing = [path for path in paths if path.name not in existing]
    result.unchanged += len(paths) - len(missing)
    if dry_run or not missing:
        result.uploaded += len(missing)
        return

    if bundle is None:
        bundle = client.create_bundle(parent=item, name=ADMINISTRATIVE_BUNDLE)
        if not bundle.uuid:
            raise RuntimeError(f"Falha ao criar o bundle do item {item.handle}")
        # Confere antes do envio: nenhum arquivo entra em um bundle exposto.
        try:
            _ensure_restricted(client, bundle.uuid, f"Bundle do item {item.handle}")
        except ExposedFilesError:
            client.delete_dso(url=bundle.links["self"]["href"])
            raise

    for path in missing:
        bitstream = client.create_bitstream(
            bundle=bundle,
            name=path.name,
            path=str(path),
            mime=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        )
        if bitstream is None or not bitstream.uuid:
            raise RuntimeError(f"Falha ao enviar {path.name} ao item {item.handle}")
        _ensure_restricted(client, bitstream.uuid, f"Arquivo {path.name}")
        result.uploaded += 1


def apply_administrative_files(
    saf_bundle_dir: str | Path | None = None,
    api_url: str | None = None,
    *,
    item_ids: list[int] | None = None,
    dry_run: bool = False,
) -> AdministrativeFilesResult:
    """Completa o bundle administrativo dos itens, sem repetir arquivos.

    Para na primeira exposição encontrada. As demais falhas são acumuladas e
    a execução pode ser repetida.
    """
    load_dotenv()
    saf_dir = Path(saf_bundle_dir or os.getenv("SAF_BUNDLE_DIR", "saf_bundle")).expanduser()
    files = find_administrative_files(saf_dir)
    if item_ids:
        files = {source_id: files[source_id] for source_id in item_ids if source_id in files}
    result = AdministrativeFilesResult(items=len(files))
    if not files:
        logger.info("Nenhum documento administrativo encontrado no SAF.")
        return result

    handles = read_mapfiles(str(saf_dir))
    client = DSpaceClient(
        api_endpoint=api_url or os.getenv("DSPACE_API_URL", "http://localhost:8080/server/api"),
        username=os.getenv("DSPACE_API_USER", "test@test.edu"),
        password=os.getenv("DSPACE_API_PASSWORD", "admin"),
    )
    if not client.authenticate():
        raise RuntimeError("Falha na autenticação com a API REST do DSpace")

    errors = []
    for source_id, paths in files.items():
        handle = handles.get(source_id)
        if handle is None:
            result.without_handle += 1
            continue
        try:
            dso = client.resolve_identifier_to_dso(handle)
            if dso is None:
                raise RuntimeError(f"handle {handle} não resolvido")
            _sync_item(client, Item.from_dso(dso), paths, result, dry_run=dry_run)
        except ExposedFilesError:
            raise
        except RuntimeError as exc:
            errors.append(f"item_{source_id}: {exc}")

    if errors:
        sample = "\n  - ".join(errors[:10])
        raise RuntimeError(f"{len(errors)} item(ns) com falha:\n  - {sample}")
    return result
