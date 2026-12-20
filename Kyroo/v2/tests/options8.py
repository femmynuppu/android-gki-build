"""Driver and command fixtures. Never write to a real Android interface."""
import json
import subprocess
import unittest
import integration


class ExtraSettings(unittest.TestCase):
    setUp = integration.Control.setUp
    write = integration.Control.write

    def run_shell(self, script, *args, ok=True):
        prep = integration.PREFIX.replace('dispatch "$@"', '''
. "$MODDIR/lib/options.sh"
read_config && read_options || exit 1
''')
        result = subprocess.run(['/bin/sh','-c',prep + script,'test',*args],
                                env=self.env, capture_output=True, text=True,timeout=10)
        self.assertEqual(result.returncode == 0,ok,(script,args,result))
        return result.stdout.strip()

    def test_defaults_and_validation(self):
        self.assertEqual(json.loads(self.run_shell("options_json"))["care"],0)
        for arg in ["74 id battery 2 0","91 id eco 0 0","088 id eco 2 0","80 en stock 2 0",
                    "80 id eco 1 0","80 en eco 3 2","80 de eco 3 0","80 id eco 0 0 xyz"]:
            self.run_shell('set_options "$@"',*arg.split(),ok=False)
        self.assertFalse((self.root/'state/options').exists())
        self.write("state/options","87 en eco 3 0 extra")
        self.run_shell("options_json",ok=False)

    def test_charge_alert(self):
        level=self.write('sys/class/power_supply/battery/capacity','79')
        self.write('bin/cmd','#!/bin/sh\necho "$*" >> "$SYSROOT/alerts"')
        self.run_shell('set_options 80 en eco 0 0 && care_tick')
        self.assertFalse((self.root/'alerts').exists())
        level.write_text("80\n")
        self.run_shell('care_tick && care_tick')
        self.assertEqual((self.root/'alerts').read_text().count('Battery at 80%'),1)
        self.battery.write_text('Discharging\n')
        self.run_shell('care_tick')
        self.battery.write_text('Charging\n')
        self.run_shell('care_tick')
        self.assertEqual(len((self.root/'alerts').read_text().splitlines()),2)
        self.run_shell('set_options 90 id battery 0 0 && care_tick')
        self.assertEqual(len((self.root/'alerts').read_text().splitlines()),2)
        self.write('bin/cmd','#!/bin/sh\nexit 1')
        self.run_shell('set_options 75 id battery 0 0 && care_tick')
        self.assertEqual((self.root/'state/care-alert').read_text(),'failed\n')
        self.run_shell("extras_reset")
        self.assertFalse((self.root/'state/care-alert').exists())

    def test_readahead_ownership(self):
        file=self.write('proc/sys/vm/page-cluster','3')
        boot=self.write('proc/sys/kernel/random/boot_id','aaaa-0000')
        header='Filename Type Size Used Priority\n/dev/block/zram0 partition 8388604 2078336 -2'
        swaps=self.write('proc/swaps',header+'\n/dev/block/sda3 partition 1024 0 -3')
        self.run_shell('set_options 0 id battery 0 1',ok=False)
        self.assertEqual(file.read_text(),'3\n')
        swaps.write_text(header+'\n')
        self.run_shell('set_options 0 id battery 0 1 && page_mode 1')
        self.assertEqual(file.read_text(),'0\n')
        self.run_shell('extras_reset')
        self.assertEqual(file.read_text(),'3\n')
        self.run_shell('set_options 0 id battery 0 1')
        file.write_text('2\n')
        self.run_shell('extras_reset')
        self.assertEqual(file.read_text(),'2\n')
        self.run_shell('set_options 0 id battery 0 1')
        boot.write_text('bbbb-0000\n')
        self.run_shell('extras_reset')
        self.assertEqual(file.read_text(),'0\n')

    def test_thermal_screen_and_app(self):
        self.env["STATUS"]="3"
        self.run_shell('set_options 0 id eco 3 0')
        self.assertEqual((self.root/'state/reason').read_text(),'thermal\n')
        self.assertEqual(self.maximum.read_text(),'1400000\n')
        self.env["STATUS"]="0"
        self.run_shell('perf_tick')
        self.assertEqual(self.maximum.read_text(),'2000000\n')
        self.env["WAKE"]="Asleep"
        self.run_shell('SLEEP_MODE=1; perf_tick')
        self.assertEqual((self.root/'state/effective').read_text(),'eco:stock\n')
        self.run_shell('valid_rules com.example.game:performance:120:both')
        self.run_shell('valid_rules com.example.game:performance:120:render')
        self.run_shell('valid_rules com.example.game:performance:120:render:bad',ok=False)
        self.run_shell('''render_sync() { echo "$1" > "$STATE/route"; }
RULES=com.example.game:performance:inherit:render
perf_tick''')
        self.assertEqual((self.root/'state/route').read_text(),'com.example.game\n')

    def test_unknown_thermal_status_fails_safe_until_valid_readback(self):
        self.write('bin/dumpsys', """#!/bin/sh
case "$1" in
thermalservice)
    case "${THERMAL_OUTPUT:-normal}" in
        unavailable) exit 1 ;;
        malformed) echo 'Thermal Status: hot' ;;
        *) echo "Thermal Status: ${STATUS:-0}" ;;
    esac ;;
power) echo "mWakefulness=${WAKE:-Awake}" ;;
*) exit 1 ;;
esac
""")
        self.env['THERMAL_OUTPUT']='unavailable'
        self.run_shell('set_options 0 id battery 2 0')
        self.assertEqual((self.root/'state/reason').read_text(), 'thermalUnknown\n')
        self.assertEqual((self.root/'state/effective').read_text(), 'battery:stock\n')
        self.assertEqual(self.maximum.read_text(), '1400000\n')

        self.env['THERMAL_OUTPUT']='malformed'
        self.run_shell('perf_tick')
        self.assertEqual((self.root/'state/reason').read_text(), 'thermalUnknown\n')
        self.assertEqual(self.maximum.read_text(), '1400000\n')

        self.env['THERMAL_OUTPUT']='normal'
        self.env['STATUS']='0'
        self.run_shell('perf_tick')
        self.assertEqual((self.root/'state/reason').read_text(), 'none\n')
        self.assertEqual((self.root/'state/effective').read_text(), 'stock:stock\n')
        self.assertEqual(self.maximum.read_text(), '2000000\n')

    def test_thermal_threshold_and_screen_off_priority_with_missing_service(self):
        self.write('bin/dumpsys', """#!/bin/sh
case "$1" in
thermalservice) case "${THERMAL_OUTPUT:-normal}" in unavailable) exit 1 ;; *) echo "Thermal Status: ${STATUS:-0}" ;; esac ;;
power) echo "mWakefulness=${WAKE:-Awake}" ;;
*) exit 1 ;;
esac
""")
        self.env['THERMAL_OUTPUT']='normal'
        self.env['STATUS']='2'
        self.run_shell('set_options 0 id battery 3 0')
        self.assertEqual((self.root/'state/reason').read_text(), 'none\n')
        self.assertEqual(self.maximum.read_text(), '2000000\n')

        self.env['THERMAL_OUTPUT']='unavailable'
        self.run_shell('perf_tick')
        self.assertEqual((self.root/'state/reason').read_text(), 'thermalUnknown\n')
        self.assertEqual(self.maximum.read_text(), '1400000\n')

        self.env['WAKE']='Asleep'
        self.run_shell('SLEEP_MODE=1; perf_tick')
        self.assertEqual((self.root/'state/reason').read_text(), 'sleep\n')
        self.assertEqual((self.root/'state/effective').read_text(), 'battery:stock\n')

    def test_thermal_monitor_remains_opt_in(self):
        self.write('bin/dumpsys', '#!/bin/sh\nexit 1')
        self.run_shell('perf_tick')
        self.assertEqual((self.root/'state/reason').read_text(), 'none\n')
        self.assertEqual((self.root/'state/effective').read_text(), 'stock:stock\n')
        self.assertEqual(self.maximum.read_text(), '2000000\n')

    def test_game_allowlist(self):
        self.write('bin/cmd',"""#!/bin/sh
case "$1 $2" in
"activity get-current-user") echo 0 ;;
"game list-modes") echo "$3 current mode: $(cat "$SYSROOT/game"), available game modes: [standard,custom]" ;;
"game mode") [ "$3 $4 $6" = "--user 0 com.example.game" ] || exit 1; echo "$5" > "$SYSROOT/game" ;;
*) exit 1 ;;
esac""")
        game=self.write('game','standard')
        self.assertEqual(json.loads(self.run_shell('game_modes com.example.game'))['available'],'standard,custom')
        for pkg in ['com.a,com.b','-','com.bad;id','com.bad/','com..bad']:
            self.run_shell('game_set "$1" custom',pkg,ok=False)
        self.run_shell('game_set com.example.game performance',ok=False)
        self.assertEqual(game.read_text(),'standard\n')
        self.assertEqual(json.loads(self.run_shell('game_set com.example.game custom'))['current'],'custom')
        self.assertEqual(game.read_text(),'custom\n')


if __name__ == '__main__':
    unittest.main()
