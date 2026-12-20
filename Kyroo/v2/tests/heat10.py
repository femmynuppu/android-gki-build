"""KYRO heat policy, using only the isolated filesystem and command fixtures."""
import json
import unittest
import options8


class HeatPolicy(unittest.TestCase):
    write = options8.ExtraSettings.write
    run_shell = options8.ExtraSettings.run_shell

    def setUp(self):
        options8.ExtraSettings.setUp(self)
        self.boot = self.write("proc/sys/kernel/random/boot_id", "aaaa-0001")
        self.options = self.root / "state/options"
        self.env["STATUS"] = "3"

    def value(self):
        return json.loads(self.run_shell("options_json"))

    def change(self, *args):
        return json.loads(self.run_shell('set_heat "$@"', *args))

    def test_changes_take_effect_at_different_times(self):
        self.assertEqual(self.change("boot", "1"), {
            "heat": 0, "bootHeat": 2, "heatLevel": 2, "canSeparate": True,
        })
        self.assertEqual(self.maximum.read_text(), "2000000\n")
        self.assertFalse((self.root / "state/effective").exists())
        self.assertEqual(self.options.stat().st_mode & 0o777, 0o600)
        self.run_shell("dispatch boot")
        self.assertEqual(self.value()["heat"], 0)
        self.boot.write_text("bbbb-0002\n")
        self.run_shell("dispatch boot")
        self.assertEqual(self.value()["heat"], 2)
        self.assertEqual(self.maximum.read_text(), "1400000\n")
        self.assertEqual(self.change("now", "0")["bootHeat"], 2)
        self.assertEqual(self.maximum.read_text(), "2000000\n")
        self.assertEqual(self.value()["heat"], 0)
        self.run_shell("dispatch boot")
        self.assertEqual(self.maximum.read_text(), "2000000\n")
        self.boot.write_text("cccc-0003\n")
        self.run_shell("dispatch boot")
        self.assertEqual(self.maximum.read_text(), "1400000\n")

    def test_legacy_and_unrelated_settings(self):
        self.write("state/options","80 en eco 3 0")
        self.assertEqual(self.value()["heat"], 3)
        self.assertEqual(self.value()["bootHeat"], 3)
        self.assertEqual(self.change("boot","0")["heat"],3)
        self.run_shell("set_options 85 id eco keep 0")
        opts = self.value()
        self.assertEqual([opts["heat"],opts["bootHeat"],opts["care"]],[3,0,85])
        self.assertEqual(self.options.read_text().splitlines()[0],"85 id eco 0 0")
        self.boot.write_text("bbbb-0002\n")
        self.assertEqual(self.value()["heat"],0)
        self.assertEqual(self.change("now","1")["heat"],3)
        self.assertEqual(self.change("level","2")["bootHeat"],0)
        self.run_shell("dispatch reset")
        self.assertFalse(self.options.exists())
        self.assertEqual(self.value()["heat"],0)
        self.assertEqual(self.value()["bootHeat"],0)

    def test_threshold_and_cancellation(self):
        self.env["STATUS"]="2"
        self.change("now","1")
        self.assertEqual(self.maximum.read_text(),"1400000\n")
        self.change("level","3")
        self.assertEqual(self.maximum.read_text(),"2000000\n")
        self.change("boot","1")
        self.change("boot","0")
        self.assertEqual(self.value()["bootHeat"],0)
        self.assertEqual(self.value()["heat"],3)
        self.boot.write_text("bbbb-0002\n")
        self.assertEqual(self.value()["heat"],0)
        self.assertEqual(self.value()["heatLevel"],3)

    def test_boot_edit_never_touches_runtime(self):
        self.run_shell('perf_tick() { exit 89; }; start_monitor() { exit 90; }; set_heat boot 1')
        self.assertEqual(self.value()["bootHeat"],2)
        self.assertFalse((self.root/"state/reason").exists())

    def test_rollback_rejects_partial_state(self):
        self.change("boot","1")
        original=self.options.read_bytes()
        self.run_shell('perf_tick() { [ "$HEAT" = 0 ]; }; set_heat now 1',ok=False)
        self.assertEqual(self.options.read_bytes(),original)
        self.assertFalse((self.root/"state/options.new").exists())
        self.assertEqual(self.value()["heat"],0)
        self.assertFalse((self.root/"state/problem").exists())

    def test_invalid_inputs_session_and_symlink(self):
        for args in [("now","2"),("level","1"),("level","4"),("boot","true"),("boot","1","extra"),("now",),("../x","1")]:
            self.run_shell('set_heat "$@"',*args,ok=False)
        self.assertFalse(self.options.exists())
        self.boot.unlink()
        self.assertFalse(self.value()["canSeparate"])
        self.run_shell("set_heat now 1",ok=False)
        self.assertFalse(self.options.exists())
        self.boot.write_text("bbbb-0002\n")
        temp=self.root/"state/options.new"
        temp.symlink_to(self.boot)
        self.run_shell("set_heat now 1",ok=False)
        self.assertEqual(self.boot.read_text(),"bbbb-0002\n")
        for bad in ["abc","kyro-heat-v1 2 0 ../x","kyro-heat-v1 3 1 bbbb-0002","kyro-heat-v1 2 0 bbbb-0002\njunk"]:
            self.write("state/options","80 en battery 2 0\n"+bad)
            self.run_shell("options_json",ok=False)

    def test_transient_boot_id_failure_preserves_saved_choices(self):
        self.change("now","1")
        before=self.options.read_bytes()
        self.boot.unlink()
        self.assertFalse(self.value()["canSeparate"])
        self.run_shell("set_options 85 en battery keep 0",ok=False)
        self.assertEqual(before,self.options.read_bytes())
        self.boot.write_text("aaaa-0001\n")
        self.assertEqual(self.value()["heat"],2)
        self.assertEqual(self.value()["bootHeat"],0)

    def test_forced_or_incomplete_status_keeps_display_pending(self):
        flag = self.write("state/display_pending","120")
        self.write("thermal_limit_refresh_rate","0")
        for script in ["echo 'IsStatusOverride: true'", "exit 1"]:
            self.write("bin/dumpsys","#!/bin/sh\necho 'Thermal Status: 0'\n"+script)
            self.run_shell('_kyroo_rule_display() { exit 85; }; _kyroo_resume_display 120')
            self.assertTrue(flag.exists())
        self.write("bin/dumpsys","#!/bin/sh\necho 'Thermal Status: 0'\necho 'IsStatusOverride: false'")
        self.run_shell('_kyroo_rule_display() { :; }; _kyroo_resume_display 120')
        self.assertFalse(flag.exists())

    def test_override_and_partial_dumpsys_are_untrusted(self):
        for output in ["echo 'IsStatusOverride: true'","exit 1","echo 'Thermal Status: 0'"]:
            self.write("bin/dumpsys","#!/bin/sh\necho 'Thermal Status: 0'\n"+output)
            self.run_shell("HEAT=2; perf_tick")
            self.assertEqual((self.root/"state/reason").read_text(),"thermalUnknown\n")
        self.write('bin/dumpsys',"#!/bin/sh\necho 'IsStatusOverride: false'\necho 'Thermal Status: 0'")
        self.run_shell("HEAT=2; perf_tick")
        self.assertEqual((self.root/"state/reason").read_text(),"none\n")
        self.assertEqual(self.maximum.read_text(),"2000000\n")


if __name__ == "__main__":
    unittest.main()
