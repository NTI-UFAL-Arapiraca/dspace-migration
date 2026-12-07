import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dspace_migration.graduate_programs import CAPES_CODE, PROGRAM_NAME, program_metadata
from dspace_migration.organization import apply_graduate_programs, ensure_hierarchy

ROOT = "Unidades Educacionais"
CAMPUS = "Arapiraca"
COLLECTION = "Mestrado Agricultura e Ambiente (PPGAA)"
CONFIG = {
    "name": COLLECTION,
    "graduate_program": {"name": "Agricultura e Ambiente", "capes": "26001012033P9"},
}
EXPECTED = {
    PROGRAM_NAME: [{"value": "Agricultura e Ambiente"}],
    CAPES_CODE: [{"value": "26001012033P9"}],
}
ENDPOINT = "http://localhost:8080/server/api"


def resource(uuid, name, metadata=None):
    return {"uuid": uuid, "name": name, "metadata": metadata or {}}


class GraduateProgramsTest(unittest.TestCase):
    def test_program_is_defined_by_the_collection_configuration(self):
        self.assertEqual(EXPECTED, program_metadata(CONFIG))
        self.assertEqual({}, program_metadata({"name": COLLECTION}))

    @patch("dspace_migration.organization.DSpaceClient")
    def test_hierarchy_sets_program_when_creating_collection(self, client_factory):
        client = client_factory.return_value
        client.get_communities_iter.return_value = [SimpleNamespace(name=ROOT, uuid="root")]
        client.fetch_resource.side_effect = [
            {"_embedded": {"subcommunities": [resource("campus", CAMPUS)]}},
            {"_embedded": {"collections": []}},
        ]
        client.create_collection.return_value = SimpleNamespace(uuid="new")
        tree = {
            "name": ROOT, "type": "community",
            "subcommunities": [{"name": CAMPUS, "type": "community", "collections": [CONFIG]}],
        }

        self.assertEqual({f"{ROOT} > {CAMPUS} > {COLLECTION}": "new"},
                         ensure_hierarchy(ENDPOINT, "admin", "example", tree))
        self.assertEqual({"dc.title": [{"value": COLLECTION}], **EXPECTED},
                         client.create_collection.call_args.args[1]["metadata"])

    @patch("dspace_migration.organization.DSpaceClient")
    def test_dry_run_and_updates_use_existing_collections_in_the_configured_community(self, client_factory):
        client = client_factory.return_value
        client.get_communities_iter.return_value = [SimpleNamespace(name=ROOT, uuid="root")]
        client.fetch_resource.side_effect = [
            {"_embedded": {"subcommunities": [resource("campus", CAMPUS)]}},
            {"_embedded": {"collections": [
                resource("fill", COLLECTION, {PROGRAM_NAME: EXPECTED[PROGRAM_NAME]}),
                resource("conflict", "Mestrado Prof. Mat. Rede Nac. (PROFMAT)",
                         {PROGRAM_NAME: [{"value": "Nome curado"}]}),
            ]}},
        ] * 2
        client.api_patch.return_value = SimpleNamespace(status_code=200, json=lambda: {
            "metadata": EXPECTED,
        })

        preview = apply_graduate_programs(api_url=ENDPOINT)
        self.assertEqual({"filled": 1, "conflicts": 1, "skipped": 2}, dict(preview))
        client.api_patch.assert_not_called()
        self.assertEqual(preview, apply_graduate_programs(api_url=ENDPOINT, dry_run=False))
        client.create_collection.assert_not_called()
        client.api_patch.assert_called_once_with(
            url=f"{ENDPOINT}/core/collections/fill", operation=client.PatchOperation.ADD,
            path=f"/metadata/{CAPES_CODE}", value=[{"value": "26001012033P9"}],
        )
