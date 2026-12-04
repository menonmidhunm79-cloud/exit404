"""Phase 8 test helpers: temporary progress databases and played sessions."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from engines import progression_session as ps
from engines.database import Database
from engines.progression_engine import ProgressStore
from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.test_scenario_engine import Case001Tests

PATHS = Case001Tests.PATHS


# Phase 9.1: Cases 002–004 no longer end with "Conclude investigation"; use their authored paths.
from tests.case_paths import CASE_PATHS, cold_path, success_path  # noqa: E402,F401


class TempDBCase(unittest.TestCase):
    """Each test gets its own database file; it is removed afterwards."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "progress.db")
        self.store = ProgressStore(Database(self.path), player=DATA.player)

    def tearDown(self):
        self.store.db.close()
        ps.reset_cache()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def reopen(self) -> ProgressStore:
        """Simulate an application restart: a brand-new connection and store on the same file."""
        self.store.db.close()
        self.store = ProgressStore(Database(self.path), player=DATA.player)
        return self.store

    def sync(self, player, force=False):
        return ps.sync(player.session, DATA, self.store, force=force)

    def ledger(self):
        return [dict(r) for r in self.store.db.query("SELECT action_key, category, amount FROM xp_ledger ORDER BY entry_id")]
