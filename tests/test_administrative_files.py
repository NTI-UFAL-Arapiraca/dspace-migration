import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from dspace_migration.access import build_administrative_contents_entry
from dspace_migration.administrative_files import (
    ExposedFilesError,
    apply_administrative_files,
)


def policy(group):
    return SimpleNamespace(embedded={"group": {"name": group}})


class ApplyAdministrativeFilesTests(unittest.TestCase):
    TERM = "termo-de-autorizacao-1.pdf"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.saf = Path(tmp.name)
        item = self.saf / "Coleção" / "item_7"
        item.mkdir(parents=True)
        (item / self.TERM).write_bytes(b"%PDF-x")
        (item / "contents").write_text(
            "tese.pdf\n" + build_administrative_contents_entry(self.TERM) + "\n",
            encoding="utf-8",
        )
        (item.parent / "mapfile.txt").write_text("item_7 123/1\n", encoding="utf-8")

        self.client = MagicMock()
        self.client.get_bundles_iter.return_value = []
        self.client.get_bitstreams_iter.return_value = []
        self.client.get_resource_policies_iter.return_value = []
        self.client.create_bundle.return_value = SimpleNamespace(
            uuid="bundle", name="ADMINISTRATIVE", links={"self": {"href": "http://bundle"}}
        )
        self.client.create_bitstream.return_value = SimpleNamespace(uuid="file")

    def apply(self, **kwargs):
        with (
            patch("dspace_migration.administrative_files.DSpaceClient", return_value=self.client),
            patch("dspace_migration.administrative_files.Item"),
        ):
            return apply_administrative_files(self.saf, "http://example.test/api", **kwargs)

    def test_uploads_only_administrative_files(self):
        result = self.apply()

        self.assertEqual(1, result.uploaded)
        self.client.create_bitstream.assert_called_once()
        self.assertEqual(self.TERM, self.client.create_bitstream.call_args.kwargs["name"])

    def test_second_run_does_not_duplicate(self):
        self.client.get_bundles_iter.return_value = [
            SimpleNamespace(uuid="bundle", name="ADMINISTRATIVE")
        ]
        self.client.get_bitstreams_iter.return_value = [
            SimpleNamespace(uuid="file", name=self.TERM)
        ]
        self.client.get_resource_policies_iter.return_value = [policy("Administrator")]

        result = self.apply()

        self.assertEqual((0, 1), (result.uploaded, result.unchanged))
        self.client.create_bitstream.assert_not_called()

    def test_stops_before_upload_when_the_bundle_is_exposed(self):
        self.client.get_resource_policies_iter.return_value = [policy("Anonymous")]

        with self.assertRaises(ExposedFilesError):
            self.apply()

        self.client.delete_dso.assert_called_once()
        self.client.create_bitstream.assert_not_called()

    def test_dry_run_does_not_write(self):
        self.assertEqual(1, self.apply(dry_run=True).uploaded)
        self.client.create_bundle.assert_not_called()
        self.client.create_bitstream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
