"""Aplica no DSpace os embargos e as restrições do manifesto de acesso."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from dspace_rest_client.client import DSpaceClient
from dspace_rest_client.models import Item, ResourcePolicy

from dspace_migration.access import AccessPolicy, read_access_policies
from dspace_migration.statistics import read_mapfiles


logger = logging.getLogger(__name__)
MIGRATION_POLICY_NAME = "Embargo da migração Odoo"


@dataclass
class EmbargoApplicationResult:
    items: int = 0
    bitstreams: int = 0
    without_bitstreams: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    closed: int = 0


def _read_policies(saf_bundle_dir: Path) -> dict[int, AccessPolicy]:
    try:
        return read_access_policies(saf_bundle_dir)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Manifesto de acesso inválido: {exc}") from exc


def _find_anonymous_group(client: DSpaceClient):
    groups = client.search_groups_by_metadata_iter("Anonymous")
    anonymous = next((group for group in groups if group.name == "Anonymous"), None)
    if anonymous is None:
        raise RuntimeError("Grupo padrão 'Anonymous' não encontrado no DSpace")
    return anonymous


def _original_bitstreams(client: DSpaceClient, item_dso) -> list:
    item = Item.from_dso(item_dso)
    bundles = client.get_bundles_iter(parent=item)
    originals = [bundle for bundle in bundles if bundle.name == "ORIGINAL"]
    bitstreams = []
    for bundle in originals:
        bitstreams.extend(client.get_bitstreams_iter(bundle=bundle))
    return bitstreams


def _ensure_embargo_policy(
    client: DSpaceClient,
    bitstream_uuid: str,
    anonymous_uuid: str,
    policy: AccessPolicy,
) -> str:
    start_date = policy.start_date.isoformat()
    existing = list(
        client.get_resource_policies_iter(parent=bitstream_uuid, action="READ")
    )
    migration_policy = next(
        (candidate for candidate in existing if candidate.name == MIGRATION_POLICY_NAME),
        None,
    )

    if migration_policy is not None:
        if migration_policy.startDate == start_date:
            return "unchanged"
        response = client.api_patch(
            url=migration_policy.links["self"]["href"],
            operation=client.PatchOperation.REPLACE,
            path="/startDate",
            value=start_date,
        )
        if response is None or response.status_code != 200:
            status = getattr(response, "status_code", "sem resposta")
            detail = getattr(response, "text", "")
            raise RuntimeError(
                f"Falha ao atualizar embargo do bitstream {bitstream_uuid} "
                f"[{status}]: {detail[:300]}"
            )
        return "updated"

    resource_policy = ResourcePolicy({
        "name": MIGRATION_POLICY_NAME,
        "description": policy.reason,
        "policyType": "TYPE_CUSTOM",
        "action": "READ",
        "startDate": start_date,
        "endDate": None,
        "type": "resourcepolicy",
    })
    created = client.create_resource_policy(
        resource_policy,
        parent=bitstream_uuid,
        group=anonymous_uuid,
    )
    if created is None:
        raise RuntimeError(f"Falha ao criar embargo para o bitstream {bitstream_uuid}")
    return "created"


def _close_item(client: DSpaceClient, item_dso, *, dry_run: bool) -> int:
    """Retira as políticas de leitura de Anonymous, imediatas ou agendadas.

    Alcança todos os bundles, porque a miniatura também mostra o trabalho.
    """
    closed = 0
    for bundle in client.get_bundles_iter(parent=Item.from_dso(item_dso)):
        for bitstream in client.get_bitstreams_iter(bundle=bundle):
            policies = list(client.get_resource_policies_iter(
                parent=bitstream.uuid, action="READ", embeds=["group"]
            ))
            for policy in policies:
                if ((policy.embedded or {}).get("group") or {}).get("name") != "Anonymous":
                    continue
                if not dry_run:
                    response = client.api_delete(policy.links["self"]["href"], params=None)
                    if response.status_code != 204:
                        raise RuntimeError(
                            f"bitstream {bitstream.uuid} CONTINUA PÚBLICO: "
                            f"falha ao retirar a política [{response.status_code}]"
                        )
                closed += 1
    return closed


def apply_embargoes(
    saf_bundle_dir: str | Path | None = None,
    api_url: str | None = None,
    user: str | None = None,
    password: str | None = None,
    *,
    dry_run: bool = False,
) -> EmbargoApplicationResult:
    """Cria políticas READ para Anonymous, válidas a partir do fim do embargo.

    Os bitstreams chegam ao DSpace restritos ao grupo Administrator pelo arquivo
    ``contents``. Esta etapa acrescenta o acesso anônimo futuro; se falhar, o
    comportamento seguro é mantido e o PDF continua privado.

    Também fecha os itens restritos no manifesto que tenham sido importados com
    acesso público, por uma regra ou um lote anterior.
    """
    load_dotenv()
    saf_dir = Path(saf_bundle_dir or os.getenv("SAF_BUNDLE_DIR", "saf_bundle")).expanduser()
    policies = _read_policies(saf_dir)
    result = EmbargoApplicationResult(items=len(policies))

    if not policies:
        logger.info("Nenhum embargo ou restrição encontrado no manifesto.")
        return result

    id_to_handle = read_mapfiles(str(saf_dir))
    missing_handles = sorted(set(policies) - set(id_to_handle))
    if missing_handles:
        logger.warning(
            "%d item(ns) protegido(s) ainda não possuem handle e serão ignorados: %s",
            len(missing_handles),
            missing_handles[:10],
        )

    api_endpoint = api_url or os.getenv(
        "DSPACE_API_URL", "http://localhost:8080/server/api"
    )
    client = DSpaceClient(
        api_endpoint=api_endpoint,
        username=user or os.getenv("DSPACE_API_USER", "test@test.edu"),
        password=password or os.getenv("DSPACE_API_PASSWORD", "admin"),
    )
    if not client.authenticate():
        raise RuntimeError("Falha na autenticação com a API REST do DSpace")
    anonymous = _find_anonymous_group(client)

    errors = []
    for source_id, policy in policies.items():
        handle = id_to_handle.get(source_id)
        if handle is None:
            continue
        item_dso = client.resolve_identifier_to_dso(handle)
        if item_dso is None:
            errors.append(f"item_{source_id}: handle {handle} não resolvido")
            continue

        if policy.access_type == "restricted":
            try:
                result.closed += _close_item(client, item_dso, dry_run=dry_run)
            except RuntimeError as exc:
                errors.append(f"item_{source_id}: {exc}")
            continue

        bitstreams = _original_bitstreams(client, item_dso)
        if not bitstreams:
            result.without_bitstreams += 1
            logger.warning(
                "item_%s não possui bitstreams no bundle ORIGINAL; "
                "nenhuma política de arquivo é necessária.",
                source_id,
            )
            continue

        result.bitstreams += len(bitstreams)
        for bitstream in bitstreams:
            if dry_run:
                logger.info(
                    "[DRY-RUN] %s: liberar %s em %s",
                    source_id,
                    bitstream.uuid,
                    policy.start_date,
                )
                continue
            try:
                outcome = _ensure_embargo_policy(
                    client, bitstream.uuid, anonymous.uuid, policy
                )
                setattr(result, outcome, getattr(result, outcome) + 1)
            except RuntimeError as exc:
                errors.append(f"item_{source_id}: {exc}")

    if errors:
        sample = "\n  - ".join(errors[:10])
        raise RuntimeError(
            f"Não foi possível configurar {len(errors)} item(ns). "
            f"Embargos não aplicados continuam restritos:\n  - {sample}"
        )

    logger.info(
        "Embargos: %d bitstreams (%d criados, %d atualizados, %d inalterados). "
        "Acessos públicos retirados de itens restritos: %d.",
        result.bitstreams,
        result.created,
        result.updated,
        result.unchanged,
        result.closed,
    )
    return result
