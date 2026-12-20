"""Focused tests for rolling profiles, deletion, stale tokens, and ZRAM restore."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import integration as _integration


class Backup8(unittest.TestCase):
    def setUp(self):
        fixture_type = getattr(_integration, 'Control')
        self.fixture = fixture_type(methodName='test_private_profile_slots')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def call(self, *args, success=True):
        return self.fixture.call(*args, success=success)

    @property
    def root(self):
        return self.fixture.root

    def test_automatic_slots_roll_forward_with_strictly_newer_stamps(self):
        profiles = ['balanced', 'eco', 'performance', 'battery', 'balanced', 'eco', 'performance']
        newest = None
        for profile in profiles:
            self.call('apply', profile, 'stock', '0', '0', '0', '0', '1', '-', '-', '0')
            entries = self.call('profiles')
            automatic = [entry for entry in entries if entry['slot'] >= 6]
            self.assertLessEqual(len(automatic), 5)
            if newest is not None:
                newest_now = max(entry['time'] for entry in automatic)
                self.assertGreater(newest_now, newest)
                newest = newest_now
            else:
                self.assertEqual([entry['slot'] for entry in automatic], [6])
                self.assertEqual(automatic[0]['config']['profile'], 'stock')
                newest = automatic[0]['time']
        self.assertEqual([entry['slot'] for entry in automatic], [6, 7, 8, 9, 10])
        self.assertEqual((self.root/'state/profile.clock').stat().st_mode & 0o777, 0o600)

    def test_delete_rejects_stale_tokens_and_never_follows_symlinks(self):
        saved = self.call('save', '1')[0]
        slot_file = self.root/'state/profile.1'
        old_stamp = str(saved['time'])
        self.call('delete', '1', '1234567890', success=False)
        self.assertTrue(slot_file.exists())
        remaining = self.call('delete', '1', old_stamp)
        self.assertFalse(any(entry['slot'] == 1 for entry in remaining))

        replacement = self.call('save', '1')[0]
        self.assertGreater(replacement['time'], saved['time'])
        self.call('delete', '1', old_stamp, success=False)
        self.assertTrue(slot_file.exists())

        target = self.root/'state/config'
        target.write_text('stock stock 0 0 0 0 1 - 8 auto 0 - 0\n')
        symlink = self.root/'state/profile.2'
        symlink.symlink_to(target)
        self.call('delete', '2', '1234567890', success=False)
        self.assertTrue(symlink.is_symlink())
        self.assertEqual(target.read_text(), 'stock stock 0 0 0 0 1 - 8 auto 0 - 0\n')
        self.call('save', '3')
        self.assertEqual(target.read_text(), 'stock stock 0 0 0 0 1 - 8 auto 0 - 0\n')

    def test_auto_backup_skips_symlink_slot_and_temporary_file(self):
        target = self.root/'sentinel'
        target.write_text('leave this file alone\n')
        (self.root/'state/profile.6').symlink_to(target)
        self.call('apply', 'balanced', 'stock', '0', '0', '0', '0', '1', '-', '-', '0')
        entries = self.call('profiles')
        self.assertEqual([entry['slot'] for entry in entries if entry['slot'] >= 6], [7])
        self.assertEqual(target.read_text(), 'leave this file alone\n')

        fixture_type = getattr(_integration, 'Control')
        second = fixture_type(methodName='test_private_profile_slots')
        second.setUp()
        self.addCleanup(second.doCleanups)
        external = second.root/'sentinel'
        external.write_text('leave this file alone\n')
        (second.root/'state/profile.6.new').symlink_to(external)
        second.call('apply', 'balanced', 'stock', '0', '0', '0', '0', '1', '-', '-', '0')
        entries = second.call('profiles')
        self.assertEqual([entry['slot'] for entry in entries if entry['slot'] >= 6], [7])
        self.assertEqual(external.read_text(), 'leave this file alone\n')

    def test_clock_symlink_and_failed_apply_do_not_write_backups(self):
        target = self.root/'sentinel'
        target.write_text('leave this file alone\n')
        (self.root/'state/profile.clock').symlink_to(target)
        self.call('save', '1', success=False)
        self.assertEqual(target.read_text(), 'leave this file alone\n')
        self.assertFalse((self.root/'state/profile.1').exists())
        self.call('apply', 'not-a-profile', 'stock', '0', '0', '0', '0', '1', '-', '-', '0', success=False)
        self.assertEqual(self.call('profiles'), [])

    def test_restore_keeps_current_zram_and_creates_undo_backup(self):
        self.fixture.write('state/config', 'balanced stock 0 0 0 0 1 - 8 auto 0 - 0 0,0,0,0')
        self.call('apply', 'performance', '120', '0', '0', '0', '0', '1', '-', '-', '0')
        automatic = [entry for entry in self.call('profiles') if entry['slot'] >= 6]
        self.assertEqual(len(automatic), 1)
        undo = automatic[0]
        self.fixture.write('state/config', 'eco stock 0 0 0 0 1 - 4 lz4 1 - 0 0,0,0,0')
        restored = self.call('restore', str(undo['slot']), str(undo['time']))
        self.assertEqual(restored['config']['profile'], 'balanced')
        self.assertEqual(restored['config']['size'], 4)
        self.assertEqual(restored['config']['algo'], 'lz4')
        self.assertEqual(restored['config']['managed'], 1)
        self.assertGreaterEqual(len([entry for entry in self.call('profiles') if entry['slot'] >= 6]), 2)


if __name__ == '__main__':
    unittest.main()
