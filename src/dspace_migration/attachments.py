"""Classificação dos anexos do legado em trabalhos e documentos administrativos.

No legado, ``exibir_pdf`` separa o trabalho dos documentos administrativos
(termo de autorização, ata, ficha de avaliação), que contêm dados pessoais e
assinaturas. Quando nenhum anexo está marcado para exibição, o trabalho é
reconhecido pela semelhança entre o nome do arquivo e o título. Na dúvida, o
anexo é tratado como administrativo, que só administradores leem.
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

MIN_TOKEN_LENGTH = 3
MIN_MATCHED_TOKENS = 3
MIN_MATCH_RATIO = 0.6

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ADMINISTRATIVE_NAME_RE = re.compile(
    r"^(tap|termo|autorizacao|ata|ficha|folha de aprovacao)\b"
)
# O nome original costuma trazer nomes de pessoas, e o OAI (xoai) publica o
# nome de todos os bitstreams. O tipo e o ID do anexo bastam para localizá-lo.
_NEUTRAL_NAMES = (
    (re.compile(r"\b(tap|autorizacao)\b"), "termo-de-autorizacao"),
    (re.compile(r"\bficha\b.*\bavaliacao\b"), "ficha-de-avaliacao"),
    (re.compile(r"\bfolha\b.*\baprovacao\b"), "folha-de-aprovacao"),
    (re.compile(r"\bata\b"), "ata"),
)


class Attachment(NamedTuple):
    id:        int
    name:      str | None
    arquivo:   bytes | memoryview | str | None
    displayed: bool | None


@dataclass
class AttachmentSelection:
    """Destino dos anexos de uma publicação.

    ``matched_by_title`` indica que nenhum anexo estava marcado para exibição
    e que os trabalhos foram reconhecidos pelo título.
    """
    works:            list[Attachment] = field(default_factory=list)
    administrative:   list[Attachment] = field(default_factory=list)
    matched_by_title: bool = False


def _normalize(text: str) -> str:
    plain = html.unescape(_HTML_TAG_RE.sub(" ", text))
    decomposed = unicodedata.normalize("NFKD", plain)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", without_accents.casefold()))


def _tokens(normalized: str) -> set[str]:
    return {token for token in normalized.split() if len(token) >= MIN_TOKEN_LENGTH}


def is_work_file(filename: str | None, title: str | None) -> bool:
    """Indica se o nome do arquivo corresponde ao título do trabalho."""
    if not filename or not title:
        return False

    normalized_name = _normalize(Path(filename).stem)
    if _ADMINISTRATIVE_NAME_RE.match(normalized_name):
        return False

    name_tokens = _tokens(normalized_name)
    matched = name_tokens & _tokens(_normalize(title))
    return (
        len(matched) >= MIN_MATCHED_TOKENS
        and len(matched) / len(name_tokens) >= MIN_MATCH_RATIO
    )


def select_attachments(
    attachments: list[Attachment], title: str | None
) -> AttachmentSelection:
    """Separa os trabalhos dos documentos administrativos de uma publicação."""
    displayed = any(attachment.displayed for attachment in attachments)
    selection = AttachmentSelection()
    for attachment in attachments:
        is_work = (
            bool(attachment.displayed)
            if displayed
            else is_work_file(attachment.name, title)
        )
        (selection.works if is_work else selection.administrative).append(attachment)
    selection.matched_by_title = not displayed and bool(selection.works)
    return selection


def administrative_filename(attachment: Attachment) -> str:
    """Nome sem dados pessoais, estável entre extrações."""
    original = Path(attachment.name or "")
    normalized = _normalize(original.stem)
    kind = next(
        (label for pattern, label in _NEUTRAL_NAMES if pattern.search(normalized)),
        "anexo",
    )
    suffix = original.suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
        suffix = ".pdf"
    return f"{kind}-{attachment.id}{suffix}"
