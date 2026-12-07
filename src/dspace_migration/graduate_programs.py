"""Preenche dados confirmados de programas nas coleções do DSpace."""

import logging

logger = logging.getLogger(__name__)

PROGRAM_NAME = "local.program.name"
CAPES_CODE = "local.program.capes"


def program_metadata(collection: dict) -> dict:
    program = collection.get("graduate_program")
    if program is None:
        return {}
    return {
        PROGRAM_NAME: [{"value": program["name"]}],
        CAPES_CODE: [{"value": program["capes"]}],
    }


def _values(metadata: dict, field: str) -> list[str]:
    values = [(entry.get("value") or "").strip() for entry in metadata.get(field, [])]
    return [value for value in values if value]


def fill_collection_program(client, api_url: str, collection, desired: dict, *, dry_run: bool) -> str:
    """Completa uma coleção sem sobrescrever valores preenchidos."""
    missing = {}
    for field, entries in desired.items():
        value = entries[0]["value"]
        current = _values(collection.metadata, field)
        if not current:
            missing[field] = value
        elif current != [value]:
            logger.warning("Revisão manual: %s diverge na coleção '%s'.", field, collection.name)
            return "conflicts"

    if not missing:
        return "unchanged"

    if dry_run:
        print(f"Coleção '{collection.name}': preencher {', '.join(missing.values())}.")
    else:
        url = f"{api_url}/core/collections/{collection.uuid}"
        for field, value in missing.items():
            operation = (client.PatchOperation.REPLACE if field in collection.metadata
                         else client.PatchOperation.ADD)
            response = client.api_patch(
                url=url, operation=operation,
                path=f"/metadata/{field}", value=[{"value": value}],
            )
            if (response is None or response.status_code != 200
                    or _values(response.json()["metadata"], field) != [value]):
                raise RuntimeError(f"A API não confirmou {field} na coleção '{collection.name}'")
    return "filled"
