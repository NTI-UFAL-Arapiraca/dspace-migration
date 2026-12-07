import os
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from dspace_migration.access import read_access_policies
from dspace_migration.metadata import process_data


LEGACY_NOTE = (
    "<p>Embargo anterior || referência em revista.</p>"
    "<p>Leia a <a href='https://example.net/revista'>publicação</a>.</p>"
)
EXPECTED_NOTE = "Embargo anterior || referência em revista.\n\nLeia a publicação (https://example.net/revista)."


class MetadataPipelineTests(unittest.TestCase):
    def _dataframe(self):
        return pd.DataFrame([{
            "id_origem": 42,
            "dc.title": "<b>Trabalho</b> &amp; pesquisa",
            "dc.title.alternative": "Abstract",
            "dc.description.abstract[pt]": "<i>Mesmo resumo</i>",
            "dc.description.abstract[en]": "<i>Mesmo resumo</i>",
            "dc.date.issued": "2024",
            "local.date.defense": "2024-05-03",
            # Simula uma consulta antiga/personalizada: o pipeline deve
            # descartar este campo gerenciado internamente pelo DSpace.
            "dc.date.submitted": "2024-05-04",
            "dc.format.extent": 25,
            "dc.description.note": LEGACY_NOTE,
            "dc.identifier.citation": LEGACY_NOTE,
            "data_limite_embargo": "2099-01-01",
            "autorizar_publicacao": True,
            "dc.type": "TCC",
            "local.course.name": "Curso Teste",
            "local.campus.name": "Campus Teste",
            "curso_nome": "Curso Teste",
            "dc.contributor.author": "Silva, Ana||Souza, Beto",
            "dc.contributor.advisor": None,
            "dc.contributor.coadvisor": None,
            "dc.contributor.referee": "Lima, Carla||Melo, Daniel",
            "dc.subject": "Dados||Migração",
            "pessoas": {
                "dc.contributor.author": [
                    {"source": "ud_biblioteca_publicacao_autor", "id": 1, "given_name": "Ana", "family_name": "Silva", "email": "ana@example.org"},
                    {"source": "ud_biblioteca_publicacao_autor", "id": 2, "given_name": "Beto", "family_name": "Souza"},
                ],
                "dc.contributor.advisor": [],
                "dc.contributor.coadvisor": [],
                "dc.contributor.referee": [
                    {"source": "ud_biblioteca_publicacao_orientador", "id": 3, "given_name": "Carla", "family_name": "Lima", "degree": "Dr.ª", "lattes": "1234567890123456"},
                    {"source": "ud_biblioteca_publicacao_orientador", "id": 4, "given_name": "Daniel", "family_name": "Melo"},
                ],
            },
        }])

    def test_does_not_write_collection_program_to_item_saf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saf = root / "saf"
            query = root / "query.sql"
            query.write_text("SELECT 1", encoding="utf-8")
            df = self._dataframe()
            df["dc.type"] = "Dissertação"
            df["local.course.name"] = "Mestrado Agricultura e Ambiente (PPGAA)"
            old_cwd = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch("dspace_migration.metadata.fetch_data_from_db", return_value=df),
                    patch("dspace_migration.metadata.load_curso_mapping", return_value={}),
                ):
                    process_data(sql_file=query, saf_bundle_dir=saf)
            finally:
                os.chdir(old_cwd)

            local = ET.parse(saf / "_unmapped" / "item_42" / "metadata_local.xml")
            self.assertIsNone(local.findtext("dcvalue[@element='program'][@qualifier='name']"))
            self.assertIsNone(local.findtext("dcvalue[@element='program'][@qualifier='capes']"))

    def test_generates_clean_deduplicated_and_routed_saf_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saf = root / "saf"
            legacy_embargo_csv = root / "embargoed_items.csv"
            legacy_embargo_csv.write_text("relatório antigo", encoding="utf-8")
            sql_file = root / "query.sql"
            sql_file.write_text("SELECT 1", encoding="utf-8")
            old_cwd = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch(
                        "dspace_migration.metadata.fetch_data_from_db",
                        return_value=self._dataframe(),
                    ),
                    patch(
                        "dspace_migration.metadata.load_curso_mapping",
                        return_value={
                            "Curso Teste": {
                                "old_name": "Curso Teste",
                                "new_path": "Raiz > Polo > Coleção",
                            }
                        },
                    ),
                ):
                    process_data(
                        sql_file=sql_file,
                        saf_bundle_dir=saf,
                    )
            finally:
                os.chdir(old_cwd)

            item = saf / "Polo" / "Coleção" / "item_42"
            xml_root = ET.parse(item / "dublin_core.xml").getroot()
            values = [
                (
                    node.attrib["element"],
                    node.attrib["qualifier"],
                    node.attrib.get("language"),
                    node.text,
                )
                for node in xml_root.findall("dcvalue")
            ]

            self.assertIn(("title", "none", None, "Trabalho & pesquisa"), values)
            self.assertIn(
                ("description", "abstract", "pt", "Mesmo resumo"), values
            )
            self.assertNotIn(
                ("description", "abstract", "en", "Mesmo resumo"), values
            )
            self.assertNotIn(("title", "alternative", None, "Abstract"), values)
            self.assertIn(("date", "issued", None, "2024"), values)
            local_root = ET.parse(item / "metadata_local.xml").getroot()
            local_values = [
                (node.attrib["element"], node.attrib["qualifier"], node.text)
                for node in local_root.findall("dcvalue")
            ]
            self.assertIn(("date", "defense", "2024-05-03"), local_values)
            self.assertFalse(
                any(element == "date" and qualifier == "submitted"
                    for element, qualifier, _, _ in values)
            )
            self.assertIn(("language", "iso", None, "pt_BR"), values)
            self.assertEqual(
                [EXPECTED_NOTE],
                [value for element, qualifier, _, value in values
                 if (element, qualifier) == ("description", "note")],
            )
            self.assertFalse(
                any((element, qualifier) == ("description", "provenance")
                    for element, qualifier, _, _ in values)
            )
            self.assertFalse(
                any(element == "identifier" and qualifier == "citation"
                    for element, qualifier, _, _ in values)
            )
            self.assertEqual(
                ["Silva, Ana", "Souza, Beto"],
                [value for element, qualifier, _, value in values
                 if (element, qualifier) == ("contributor", "author")],
            )
            self.assertEqual(
                ["Lima, Carla", "Melo, Daniel"],
                [value for element, qualifier, _, value in values
                 if (element, qualifier) == ("contributor", "referee")],
            )
            self.assertEqual("local", local_root.attrib["schema"])
            self.assertEqual(
                [
                    ("date", "defense", "2024-05-03"),
                    ("course", "name", "Curso Teste"),
                    ("campus", "name", "Campus Teste"),
                ],
                local_values,
            )
            self.assertFalse(any(e == "description" and q == "degree" for e,q,_,_ in values))
            self.assertFalse(any(e == "publisher" and q == "department" for e,q,_,_ in values))
            self.assertTrue((saf / "people.json").exists())
            people = json.loads((saf / "people.json").read_text())["people"]
            self.assertEqual("ana@example.org", people["odoo:ud_biblioteca_publicacao_autor:1"]["email"])
            self.assertEqual("Dr.ª", people["odoo:ud_biblioteca_publicacao_orientador:3"]["degree"])
            self.assertEqual("https://lattes.cnpq.br/1234567890123456", people["odoo:ud_biblioteca_publicacao_orientador:3"]["lattes"])
            self.assertFalse(any("example.org" in str(v.text) or "lattes.cnpq.br" in str(v.text) for v in xml_root))
            self.assertEqual("embargo", read_access_policies(saf)[42].access_type)
            self.assertFalse(legacy_embargo_csv.exists())


if __name__ == "__main__":
    unittest.main()
