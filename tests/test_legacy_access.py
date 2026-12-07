import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import requests

from dspace_migration.access import (
    AccessPolicy,
    read_access_policies,
    write_access_policies,
)
from dspace_migration.legacy_access import sync_legacy_access


OPEN_PAGE = (
    '<a class="text-primary" href="/web/content?model=ud.biblioteca.anexo'
    '&amp;field=arquivo&amp;id=9&amp;download=true">tese.pdf</a>'
)
CLOSED_PAGE = '<a href="/repositorio/">Início</a> Acesso restrito'


class SyncLegacyAccessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.saf = Path(tmp.name)
        write_access_policies(self.saf, {
            1: AccessPolicy("restricted", reason="Publicação não autorizada"),
            2: AccessPolicy("embargo", date(2099, 1, 1)),
        })

    def sync(self, pages, **kwargs):
        with (
            patch("dspace_migration.legacy_access._fetch", side_effect=pages),
            patch("dspace_migration.legacy_access.time.sleep"),
        ):
            return sync_legacy_access(self.saf, "http://legado.test", **kwargs)

    def test_releases_shown_files_and_restricts_the_others(self):
        result = self.sync([OPEN_PAGE, CLOSED_PAGE])

        self.assertEqual((2, 1, 1), (result.checked, result.released, result.closed))
        policies = read_access_policies(self.saf)
        self.assertEqual({2}, set(policies))
        self.assertEqual("restricted", policies[2].access_type)
        self.assertIsNone(policies[2].start_date)

    def test_network_failure_keeps_the_manifest(self):
        with self.assertRaises(requests.ConnectionError):
            self.sync([OPEN_PAGE, requests.ConnectionError()])

        self.assertEqual({1, 2}, set(read_access_policies(self.saf)))

    def test_dry_run_keeps_the_manifest(self):
        self.sync([OPEN_PAGE, OPEN_PAGE], dry_run=True)

        self.assertEqual({1, 2}, set(read_access_policies(self.saf)))


if __name__ == "__main__":
    unittest.main()
