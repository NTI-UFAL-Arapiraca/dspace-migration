import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from dspace_migration.access import AccessPolicy, write_access_policies
from dspace_migration.attachments import (
    Attachment,
    administrative_filename,
    is_work_file,
)
from dspace_migration.pdfs import (
    ExtractionStats,
    cleanup_orphaned_contents,
    clear_managed_contents,
    decode_file_bytes,
    extract_pdfs,
    process_attachment,
    sanitize_filename,
)


class CleanupContentsTests(unittest.TestCase):
    def test_keeps_saf_options_when_the_referenced_file_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            item_dir = Path(tmp) / "item_1"
            item_dir.mkdir()
            (item_dir / "documento.pdf").write_bytes(b"%PDF-test")
            contents = item_dir / "contents"
            contents.write_text(
                "documento.pdf\tpermissions:-r 'Administrator'\n",
                encoding="utf-8",
            )

            cleanup_orphaned_contents(Path(tmp))

            self.assertEqual(
                "documento.pdf\tpermissions:-r 'Administrator'\n",
                contents.read_text(encoding="utf-8"),
            )

    def test_reextract_removes_only_files_listed_in_previous_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            item_dir = Path(tmp) / "item_1"
            item_dir.mkdir()
            managed = item_dir / "antigo.pdf"
            unrelated = item_dir / "nota-local.txt"
            managed.write_bytes(b"old")
            unrelated.write_text("preservar", encoding="utf-8")
            (item_dir / "contents").write_text(
                "antigo.pdf\tpermissions:-r 'Administrator'\n",
                encoding="utf-8",
            )

            clear_managed_contents(item_dir)

            self.assertFalse(managed.exists())
            self.assertFalse((item_dir / "contents").exists())
            self.assertTrue(unrelated.exists())


class AttachmentTests(unittest.TestCase):
    def test_decodes_postgresql_hex_and_base64_pdf(self):
        pdf = b"%PDF-test"

        self.assertEqual(pdf, decode_file_bytes(b"\\x" + pdf.hex().encode()))
        self.assertEqual(pdf, decode_file_bytes("JVBERi10ZXN0"))
        self.assertEqual(pdf, decode_file_bytes(pdf.hex()))

    def test_decodes_base64_of_other_formats_and_keeps_raw_bytes(self):
        docx = b"PK\x03\x04documento"

        self.assertEqual(docx, decode_file_bytes(base64.encodebytes(docx)))
        self.assertEqual(docx, decode_file_bytes(docx))

    def test_sanitizes_unsafe_filename(self):
        self.assertEqual("pasta_arquivo_.pdf", sanitize_filename(" pasta/arquivo?.pdf "))

    def test_pdf_conversion_failure_preserves_original_and_reports_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats = ExtractionStats()
            issues = []
            original = b"%PDF-original"
            with patch(
                "dspace_migration.pdfs.convert_to_pdfa",
                return_value=(original, False, "ghostscript indisponível"),
            ):
                saved = process_attachment(
                    publicacao_id=1,
                    anexo_id=2,
                    raw_name="documento.pdf",
                    arquivo=original,
                    item_dir=Path(tmp),
                    used_names=set(),
                    stats=stats,
                    issues=issues,
                )

            self.assertEqual("documento.pdf", saved)
            self.assertEqual(original, (Path(tmp) / saved).read_bytes())
            self.assertEqual(1, stats.pdfa_failures)
            self.assertEqual("PDFA_CONVERSION_FAILED", issues[0].issue_type)

    def test_full_extraction_writes_a_protected_saf_contents_entry(self):
        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, query, params):
                self.params = params

            def fetchall(self):
                return [(7, "Título", 11, "trabalho.pdf", b"%PDF-original", True)]

        class Connection:
            def __init__(self):
                self.cursor_instance = Cursor()
                self.closed = False

            def cursor(self):
                return self.cursor_instance

            def close(self):
                self.closed = True

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saf = root / "saf"
            item = saf / "Polo" / "Coleção" / "item_7"
            item.mkdir(parents=True)
            write_access_policies(
                saf,
                {7: AccessPolicy("restricted", reason="não autorizado")},
            )
            connection = Connection()
            old_cwd = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch("dspace_migration.pdfs.SAF_BUNDLE_DIR", saf),
                    patch("dspace_migration.pdfs.connect", return_value=connection),
                    patch(
                        "dspace_migration.pdfs.convert_to_pdfa",
                        return_value=(b"%PDF-A", True, ""),
                    ),
                ):
                    extract_pdfs()
            finally:
                os.chdir(old_cwd)

            self.assertEqual(b"%PDF-A", (item / "trabalho.pdf").read_bytes())
            self.assertEqual(
                "trabalho.pdf\tpermissions:-r 'Administrator'\n",
                (item / "contents").read_text(encoding="utf-8"),
            )
            self.assertEqual([7], connection.cursor_instance.params["id_list"])
            self.assertTrue(connection.closed)


class AttachmentSelectionTests(unittest.TestCase):
    TITLE = "<p>O mundo do trabalho e o profissional de psicologia</p>"
    WORK = "O Mundo do trabalho e o profissional de Psicologia.pdf"
    TERM = "TAP - Maria - Psicologia.pdf"
    TERM_LINE = (
        "termo-de-autorizacao-1.pdf\tbundle:ADMINISTRATIVE"
        "\tpermissions:-r 'Administrator'\n"
    )

    def extract(self, rows, policies=None):
        """Extrai a publicação 7; cada linha é (anexo_id, nome, exibir_pdf)."""
        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        cursor.fetchall.return_value = [
            (7, self.TITLE, anexo_id, name, b"%PDF-original", displayed)
            for anexo_id, name, displayed in rows
        ]
        connection = MagicMock()
        connection.cursor.return_value = cursor

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = root / "saf" / "item_7"
            item.mkdir(parents=True)
            write_access_policies(root / "saf", policies or {})
            old_cwd = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch("dspace_migration.pdfs.SAF_BUNDLE_DIR", root / "saf"),
                    patch("dspace_migration.pdfs.connect", return_value=connection),
                    patch(
                        "dspace_migration.pdfs.convert_to_pdfa",
                        return_value=(b"%PDF-A", True, ""),
                    ),
                ):
                    extract_pdfs()
            finally:
                os.chdir(old_cwd)
            return (
                (item / "contents").read_text(encoding="utf-8"),
                (root / "pdf_extraction_issues.csv").read_text(encoding="utf-8"),
                {p.name: p.read_bytes() for p in item.iterdir() if p.name != "contents"},
            )

    def test_term_goes_unconverted_to_the_restricted_bundle(self):
        contents, _, files = self.extract([(1, self.TERM, False), (2, "tese.pdf", True)])

        self.assertEqual("tese.pdf\n" + self.TERM_LINE, contents)
        self.assertEqual(b"%PDF-A", files["tese.pdf"])
        self.assertEqual(b"%PDF-original", files["termo-de-autorizacao-1.pdf"])

    def test_null_flag_is_not_public_when_a_displayed_file_exists(self):
        contents, _, _ = self.extract([(1, self.WORK, None), (2, "tese.pdf", True)])

        self.assertIn("anexo-1.pdf\tbundle:ADMINISTRATIVE", contents)

    def test_authorized_hidden_work_is_migrated_open(self):
        contents, report, _ = self.extract([(1, self.TERM, False), (2, self.WORK, False)])

        self.assertEqual(f"{self.WORK}\n" + self.TERM_LINE, contents)
        self.assertIn("HIDDEN_WORK_MIGRATED", report)

    def test_hidden_work_follows_the_access_manifest(self):
        contents, _, _ = self.extract(
            [(2, self.WORK, False)], {7: AccessPolicy("restricted")}
        )

        self.assertEqual(f"{self.WORK}\tpermissions:-r 'Administrator'\n", contents)

    def test_publication_with_only_administrative_files_is_reported(self):
        contents, report, _ = self.extract([(1, self.TERM, False)])

        self.assertEqual(self.TERM_LINE, contents)
        self.assertIn("HIDDEN_ATTACHMENT_NOT_MATCHED", report)


class AdministrativeFilenameTests(unittest.TestCase):
    def test_names_keep_type_and_id_but_not_people(self):
        for original, expected in (
            ("TAP - Maria Silva - Física.pdf", "termo-de-autorizacao-9.pdf"),
            ("TERMO_DE_AUTORIZACAO_MARILIA (1).PDF", "termo-de-autorizacao-9.pdf"),
            ("FICHA_DE_AVALIACAO_Marilia.pdf", "ficha-de-avaliacao-9.pdf"),
            ("Folha de Aprovação - Ana.jpeg", "folha-de-aprovacao-9.jpeg"),
            ("ATA_Marilia_Defesa.pdf", "ata-9.pdf"),
            ("Edicleide_Braz_assinado.docx", "anexo-9.docx"),
            ("Dra. Maria Silva", "anexo-9.pdf"),
            (None, "anexo-9.pdf"),
        ):
            with self.subTest(original=original):
                attachment = Attachment(9, original, b"", False)
                self.assertEqual(expected, administrative_filename(attachment))


class WorkFileTests(unittest.TestCase):
    def test_recognizes_title_despite_accents_case_html_and_typos(self):
        self.assertTrue(is_work_file(
            "Racismo Ambiental e imapctos socioambientais em Palmeira dos Índios.docx (1).pdf",
            "<p>Racismo Ambiental e Impactos Socioambientais em Palmeira dos &Iacute;ndios - AL</p>",
        ))

    def test_rejects_people_names_and_administrative_documents(self):
        title = "Termo de autorização e ficha de avaliação no ensino"
        for name in (
            "Edicleide_Braz_Santana_assinado.pdf",
            "TERMO_DE_AUTORIZACAO_MARILIA (1).pdf",
            "Ficha DE AVALIAÇÃO (1).pdf",
            "TAP - termo autorização avaliação.pdf",
            None,
        ):
            with self.subTest(name=name):
                self.assertFalse(is_work_file(name, title))


if __name__ == "__main__":
    unittest.main()
