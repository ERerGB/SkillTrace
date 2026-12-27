"""The fixture-only backup gate must preserve bytes and refuse stale swaps."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"scripts/test_groups"))
from release_backup_sentinel import FixtureBackup, BackupBoundaryError, manifest, manifests
from release_backup_contract import require, REQUIRED, PENDING


class FixtureBackupTests(unittest.TestCase):
    def fixture(self, root):
        root=Path(root)
        for name in ("state","isolated-home"):
            (root/name).mkdir()
        file=root/"state/data"
        file.write_bytes(b"synthetic state")
        file.chmod(0o640)
        outside=root/"outside"
        outside.write_text("not part of backup")
        (root/"state/link").symlink_to(outside)
        return file

    def test_backup_link_is_preserved_not_followed_and_stale_refused(self):
        with tempfile.TemporaryDirectory(prefix="skilltrace-upgrade-") as directory:
            root=Path(directory).resolve();file=self.fixture(root)
            backup=FixtureBackup(root)
            self.assertEqual(manifest(backup.image/"state")["link"]["kind"],"link")
            self.assertEqual(manifest(backup.image/"state")["link"]["target"],str(root/"outside"))
            self.assertEqual(manifest(backup.image/"state")["data"]["mode"],0o640)
            stage=backup.stage("stale");file.write_text("newer live state")
            before=manifests(root,backup.names)
            with self.assertRaisesRegex(BackupBoundaryError,"live state diverged"):
                backup.restore_fixture(stage)
            self.assertEqual(manifests(root,backup.names),before)

    def test_corrupt_and_pending_stage_refused_without_live_change(self):
        with tempfile.TemporaryDirectory(prefix="skilltrace-upgrade-") as directory:
            root=Path(directory).resolve();self.fixture(root)
            backup=FixtureBackup(root);stage=backup.stage("corrupt")
            (stage/"state/data").write_bytes(b"invalid")
            with self.assertRaisesRegex(BackupBoundaryError,"differ"):
                backup.restore_fixture(stage)
            with self.assertRaisesRegex(BackupBoundaryError,"active reader"):
                backup.restore_fixture(backup.image,guard={"active_readers":1,"pending_plan_id":"test-id"})
            backup.untouched()

    def test_interruption_restores_original_objects(self):
        with tempfile.TemporaryDirectory(prefix="skilltrace-upgrade-") as directory:
            root=Path(directory).resolve();self.fixture(root)
            ino=(root/"state").stat().st_ino
            backup=FixtureBackup(root);stage=backup.stage("interrupted")
            with self.assertRaisesRegex(BackupBoundaryError,"simulated interruption"):
                backup.restore_fixture(stage,interrupt_after_quarantine=True)
            self.assertEqual((root/"state").stat().st_ino,ino)
            backup.untouched()

    def test_other_roots_are_not_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();self.fixture(root)
            with self.assertRaisesRegex(BackupBoundaryError,"disposable"):
                FixtureBackup(root)


class BackupGateTests(unittest.TestCase):
    def test_missing_direct_sequential_or_pending_evidence_blocks(self):
        ledger=[{"version":"0.12.0","sha256":"a"*64},{"version":"0.14.2","sha256":"b"*64}]
        def row(pin,transition,names):
            return {**pin,"transition":transition,"status":"PASS","checks":[{"name":n,"status":"PASS"} for n in sorted(names)]}
        report={"candidate_version":"0.15.0","rows":[row(ledger[0],"upgrade",REQUIRED),row(ledger[1],"upgrade",REQUIRED|{PENDING}),
                      row(ledger[0],"sequential: 0.12.0 → 0.14.2 → 0.15.0",REQUIRED)]}
        self.assertEqual(require(report,ledger)["status"],"PASS_BOUNDED")
        import copy
        bad=copy.deepcopy(report);bad["rows"][1]["checks"]=[x for x in bad["rows"][1]["checks"] if x["name"]!=PENDING]
        with self.assertRaisesRegex(ValueError,"backup checks"):
            require(bad,ledger)
        bad=copy.deepcopy(report);bad["rows"][-1]["transition"]="sequential: 0.12.0 → 0.15.0"
        with self.assertRaisesRegex(ValueError,"expected path"):
            require(bad,ledger)
