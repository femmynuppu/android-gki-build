"""Exercise the four libraries together. Android files and commands are local fixtures."""
from pathlib import Path
import os
import subprocess
import json
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / 'module'
PREFIX = '''
umask 077
. "$MODDIR/lib/config.sh"
. "$MODDIR/lib/perf.sh"
. "$MODDIR/lib/monitor.sh"
. "$MODDIR/lib/memory.sh"
. "$MODDIR/lib/control.sh"
start_monitor() { :; }
dispatch "$@"
'''


class Control(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = r = Path(tmp.name)
        self.env = dict(os.environ, MODDIR=str(MODULE), STATE=str(r/'state'),
                        SYSROOT=str(r), MODULES=str(r/'modules'), PATH=f"{r}/bin:/bin:/usr/bin")
        (r/'state').mkdir()
        (r/'modules').mkdir()
        self.conn = self.write('proc/sys/net/ipv4/tcp_congestion_control', 'cubic')
        self.cc = self.write('proc/sys/net/ipv4/tcp_available_congestion_control', 'reno cubic bbr')
        self.battery = self.write('sys/class/power_supply/battery/status','Charging')
        self.write('proc/meminfo','MemTotal: 8000000 kB\nMemAvailable: 4200000 kB')
        cpu = 'sys/devices/system/cpu/cpufreq/policy0/'
        self.maximum = self.write(cpu+'scaling_max_freq','2000000')
        self.write(cpu+'scaling_min_freq','450000')
        self.write(cpu+'scaling_available_frequencies','450000 1200000 1400000 1600000 2000000')
        self.write('bin/timeout','#!/bin/sh\nshift\nexec "$@"')
        self.write('bin/dumpsys',"""#!/bin/sh
case "$1" in
display) echo 'supportedModes [{id=1,fps=60.0},{id=2,fps=90.0},{id=3,fps=120.0},{id=4,fps=144.0}]' ;;
thermalservice) echo "Thermal Status: ${STATUS:-0}" ;;
power) echo "mWakefulness=${WAKE:-Awake}" ;;
activity) echo 'topResumedActivity=ActivityRecord{2323 u0 com.example.game/.Main}' ;;
esac""")
        self.write('bin/settings',"""#!/bin/sh
case "$2:$3" in system:peak_refresh_rate|system:min_refresh_rate|secure:miui_refresh_rate|system:thermal_limit_refresh_rate) ;; *) exit 3;; esac
case "$1" in
get) cat "$SYSROOT/$3" 2>/dev/null || echo null ;;
put) [ "$4" != "$FAIL_HZ" ] || exit 1; echo "$4" > "$SYSROOT/$3" ;;
delete) rm -f "$SYSROOT/$3" ;;
esac""")

    def write(self, rel, value):
        f = self.root / rel
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text(value+'\n')
        if rel.startswith("bin/"):
            f.chmod(0o700)
        return f

    def call(self, *args, success=True):
        result = subprocess.run(['/bin/sh','-c',PREFIX,'test',*args],env=self.env,
                                capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode == 0,success,(args,result.returncode,result.stdout,result.stderr))
        if success and result.stdout:
            return json.loads(result.stdout)

    def test_clock_table_and_hardware_range(self):
        self.assertEqual(self.call('clocks'),[
            {'max':2000000,'ceiling':2000000,'steps':[450000,1200000,1400000,1600000,2000000]},None,None,None])
        args=('apply','custom','stock','0','0','0','0','1','-','-','0')
        for bad in ['0,0,0,0','1000000,0,0,0','1200000,0,0,950000000',
                    '1200000,0,0,-1','1200000,0,0','450000,,0,0','01200000,0,0,0','1200000,0,0,0,0']:
            self.call(*args,bad,success=False)
            self.assertEqual(self.maximum.read_text().strip(),'2000000')
        self.write('state/original/cpu_policy0_max','450000')
        self.assertEqual(self.call(*args,'1600000,0,0,0')['config']['limits'],'1600000,0,0,0')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.call(*args,'1200000,0,0,0')
        self.assertEqual(self.maximum.read_text().strip(),'1200000')
        self.call(*args,'1600000,0,0,0')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.maximum.write_text('1400000\n')  # OEM override
        self.call(*args,'2000000,0,0,0')
        self.assertEqual(self.maximum.read_text().strip(),'1400000')
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'1400000')

    def test_repeated_boot_and_ownership(self):
        boot=self.write('proc/sys/kernel/random/boot_id','aaaa-0000')
        self.call('apply','balanced','stock','0','0','0','0','0','-')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.assertEqual(self.call('clocks')[0]['ceiling'],2000000)
        for _ in range(2):
            self.call('boot')
            self.assertEqual(self.maximum.read_text().strip(),'1600000')
        boot.write_text("bbbb-1111\n")
        self.assertEqual(self.call('clocks')[0]['ceiling'],1600000)
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')

    def test_custom_sample_reports_readback(self):
        self.call('apply','custom','stock','0','0','0','0','0','-','-','0','1600000,0,0,0')
        self.maximum.write_text('1400000\n')
        self.write('bin/kyroo-metrics',"""#!/bin/sh
echo '{"hz":null}'""")
        self.env['MODDIR']=str(self.root)
        output=subprocess.check_output(['/bin/sh','-c','. "$1"; sample sample','test',
                                        str(MODULE/'lib/sample.sh')],env=self.env,text=True)
        result=json.loads(output)
        self.assertEqual(result['mode'],'custom')
        self.assertEqual(result['caps'],[1400000,None,None,None])
        self.env['MODDIR']=str(MODULE)
        self.assertEqual(self.call('clocks')[0]['ceiling'],1400000)
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'1400000')

    def test_clock_minimum_and_rejected_apply(self):
        args=('apply','custom','stock','0','0','0','0','1','-','-','0')
        self.call(*args,'1400000,0,0,0')
        self.maximum.with_name("scaling_min_freq").write_text("1200000\n")
        self.call(*args,'450000,0,0,0',success=False)
        self.assertEqual(self.maximum.read_text().strip(),'1400000')
        self.assertEqual(self.call('status')['config']['limits'],'1400000,0,0,0')
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'2000000')
        self.maximum.with_name('scaling_available_frequencies').write_text('1200000 invalid\n')
        self.assertIsNone(self.call('clocks')[0])

    def test_eco_and_custom_app(self):
        s=self.call('apply','eco','stock','0','0','0','0','0','-','com.example.game:custom:inherit','0','1400000,0,0,0')
        self.assertEqual(s['config']['profile'],'eco')
        self.assertEqual(self.maximum.read_text().strip(),'1400000')
        self.write('bin/dumpsys','#!/bin/sh\necho topResumedActivity=com.example.other/.Main')
        self.call('tick')
        self.assertEqual(self.maximum.read_text().strip(),'450000')
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'2000000')

    def test_private_profile_slots(self):
        self.write('state/config','stock stock 0 0 0 0 1 - 8 auto 0 - 0')
        self.assertEqual(self.call('profiles'),[])
        args=('apply','custom','stock','0','0','0','0','1','-','-','0')
        self.call(*args,'1200000,0,0,0')
        automatic=[item for item in self.call('profiles') if item['slot'] >= 6]
        self.assertEqual([item['slot'] for item in automatic],[6])
        saved=self.call('save','1')[0]
        self.assertEqual(saved['config']['limits'],'1200000,0,0,0')
        self.assertEqual((self.root/'state/profile.1').stat().st_mode & 0o777,0o600)
        for i in range(2,6):
            self.assertEqual(len(self.call('save',str(i))),i+1)
        for bad in ['0','6','../config','1.0','1;echo']:
            self.call('save',bad,success=False)
        self.write('state/config','stock stock 0 0 0 0 0 - 4 lz4 1 - 0')
        self.call('restore','1','1234567890',success=False)
        s=self.call('restore','1',str(saved['time']))
        self.assertEqual(s['previous']['profile'],'stock')
        self.assertEqual(s['config']['profile'],'custom')
        self.assertEqual(s['config']['size'],4)
        self.assertEqual(s['config']['algo'],'lz4')
        self.assertEqual(s['config']['managed'],1)
        self.write('state/profile.3','invalid\n1234567890')
        self.call('restore','3','1234567890',success=False)
        self.assertEqual(len(self.call('profiles')),6)
        self.call('save','3')
        self.assertEqual(len(self.call('profiles')),7)

    def test_goodix_doze_defers_and_revalidates_on_wake(self):
        base='sys/devices/platform/goodix_ts.0/'
        self.write(base+'driver_info','DriverVersion:v1.2.2')
        chip=self.write(base+'chip_info','patch_pid:')
        report=self.write(base+'switch_report_rate','touch report rate::240HZ')
        self.write('state/config','stock stock 1 0 0 0 0 - 8 auto 0 - 0')
        self.env['WAKE']='Dozing'
        self.call('boot')
        self.call('tick')
        self.assertEqual(report.read_text().strip(),'touch report rate::240HZ')
        self.assertFalse((self.root/'state/problem').exists())
        self.assertFalse((self.root/'state/original/touch').exists())
        chip.write_text("patch_pid:other\n")
        self.call('tick',success=False)
        self.env['WAKE']='Awake'
        chip.write_text("patch_pid:\n")
        self.call('tick',success=False)
        chip.write_text("patch_pid:9916R\n")
        mock=PREFIX.replace('dispatch "$@"',"""_kyroo_touch_write(){
            echo "touch report rate::${1}HZ" > "$SYSROOT/sys/devices/platform/goodix_ts.0/switch_report_rate"
        }
        dispatch "$@" """)
        subprocess.run(['/bin/sh','-c',mock,'test','tick'],env=self.env,check=True)
        self.assertEqual(report.read_text().strip(),'touch report rate::480HZ')
        self.assertEqual((self.root/'state/original/touch').read_text().strip(),'240')

    def test_touch_game_precedence(self):
        args=('apply','stock','stock','0','0','0','0','0','-')
        for rule in ['com.example.game:stock:inherit:game','com.example.game:eco:60:bad','com.example.game:eco:60:game:x']:
            self.call(*args,rule,'1',success=False)
        # A fake Goodix callback records the requested mode, including on app exit.
        mock=PREFIX.replace('dispatch "$@"','''_kyroo_touch_supported(){ return 0; }
_kyroo_apply_touch(){
    echo "$1" > "$STATE/target_touch"
    if [ "$1" = 1 ]; then echo 240 > "$STATE/original/touch"; else rm -f "$STATE/original/touch"; fi
}
dispatch "$@"''')
        def action(*opts):
            result=subprocess.run(['/bin/sh','-c',mock,'test',*opts],env=self.env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            return (self.root/'state/target_touch').read_text().strip()
        self.assertEqual(action(*args,'com.example.game:balanced:inherit:game','1'),'1')
        self.battery.write_text('Discharging\n')
        self.assertEqual(action('tick'),'1')
        self.assertEqual(action('toggle','touch','0'),'1')
        self.env['WAKE']='Dozing'
        self.assertEqual(action('tick'),'0')
        self.env['WAKE']='Awake'
        self.assertEqual(action('tick'),'1')
        self.write('bin/dumpsys','#!/bin/sh\necho topResumedActivity=com.example.other/.Main')
        self.assertEqual(action('tick'),'0')

    def test_guard_exact_boundary_and_psi(self):
        for available,expected in [('109','normal'),('101','normal'),('100','low'),('0','low'),('bad','unknown')]:
            self.write('proc/meminfo','MemTotal: 1000 kB\nMemAvailable: '+available+' kB')
            self.call('toggle','guard','1')
            self.assertEqual((self.root/'state/pressure').read_text().strip(),expected)
        for value,expected in [('4.99','normal'),('5.00','low')]:
            self.write('proc/pressure/memory','some avg10='+value+' avg60=0.00')
            self.call('toggle','guard','1')
            self.assertEqual((self.root/'state/pressure').read_text().strip(),expected)

    def test_defaults_and_conflicts(self):
        s = self.call('status')
        self.assertEqual(s['config']['size'],8)
        self.assertEqual(s['config']['managed'],0)
        self.assertTrue(s['mem']['bbr'])
        self.assertEqual(s['perf']['hz'],[60,90,120,144])
        self.assertFalse(s['perf']['touch'])
        for module in ['thermal_engine_disabler_only','perfmtk','HOS3_13T_Tweaks','femii-kernel-optimizer']:
            other=self.root/'modules'/module
            other.mkdir()
            self.call('boot')
            self.assertTrue(self.call('status')['blocked'])
            self.call('apply','balanced','60','0','0','0','0','1','-',success=False)
            (other/'disable').touch()
            self.assertTrue(self.call('status')['blocked'])
            self.assertEqual(self.conn.read_text().strip(),'cubic')
        self.call('boot')
        self.assertEqual(self.conn.read_text().strip(),'bbr')
        self.assertFalse(self.call('status')['blocked'])
        self.call('reset')
        self.assertEqual(self.conn.read_text().strip(),'cubic')

    def test_detect_disabled_thermal_zones(self):
        zone=self.write("sys/class/thermal/thermal_zone0/mode","disabled")
        self.assertTrue(self.call("status")["thermalDisabled"])
        self.call("boot")
        self.assertTrue(self.call("status")["blocked"])
        self.assertEqual(self.conn.read_text().strip(),"cubic")
        zone.write_text("enabled\n")
        self.call("boot")
        self.assertFalse(self.call("status")["blocked"])

    def test_unsupported_and_bad_input(self):
        self.cc.write_text('reno cubic\n')
        self.call('boot')
        self.assertEqual(self.conn.read_text().strip(),'cubic')
        for args in [('apply','stock','75','0','0','0','0','1','-'),
                     ('apply','stock','stock','1','0','0','0','1','-'),
                     ('apply','stock','stock','0','0','1','0','1','-'),
                     ('memory','3','auto'),('memory','24','zstd'),('memory','8','-x'),
                     ('status','extra'),('arbitrary',)]:
            self.call(*args,success=False)
        for bad in ['one','com.example;false','com.test,com.test','com..game','../','com.test\nfoo']:
            self.call('apply','stock','stock','0','0','1','0','0',bad,success=False)
        self.assertFalse((self.root/'state/config').exists())
        self.assertFalse((self.root/'state/config.new').exists())

    def test_switch_and_rollback(self):
        self.write('peak_refresh_rate','90')
        s=self.call('apply','balanced','120','0','0','0','0','1','-')
        self.assertEqual(s['config']['profile'],'balanced')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.assertEqual((self.root/'min_refresh_rate').read_text().strip(),'120.0')
        self.assertEqual((self.root/'state/config').stat().st_mode & 0o777,0o600)
        self.env['FAIL_HZ']='144.0'
        self.call('apply','battery','144','0','0','0','0','0','-',success=False)
        self.assertEqual(self.call('status')['config']['hz'],'120')
        self.assertEqual((self.root/'peak_refresh_rate').read_text().strip(),'120.0')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.call('reset')
        self.assertEqual(self.maximum.read_text().strip(),'2000000')
        self.assertFalse((self.root/'min_refresh_rate').exists())
        self.assertEqual((self.root/'peak_refresh_rate').read_text().strip(),'90')

    def test_thermal_defer_then_resume(self):
        miui=self.write('miui_refresh_rate','120')
        user=self.write('user_refresh_rate','120')
        cap=self.write('thermal_limit_refresh_rate','60')
        self.env['STATUS']='3'
        state=self.call('apply','stock','90','0','0','0','0','1','-','-','0')
        self.assertEqual(state['config']['hz'],'90')
        self.assertEqual(cap.read_text().strip(),'60')
        self.assertEqual(miui.read_text().strip(),'120')
        self.assertTrue((self.root/'state/display_pending').exists())
        cap.write_text('0\n')
        self.call('tick')
        self.assertEqual(miui.read_text().strip(),'120')
        self.env['STATUS']='0'
        self.call('tick')
        self.assertEqual(miui.read_text().strip(),'90')
        self.assertEqual(user.read_text().strip(),'120')
        self.assertEqual((self.root/'peak_refresh_rate').read_text().strip(),'90.0')
        self.assertFalse((self.root/'state/display_pending').exists())
        self.call('reset')
        self.assertEqual(miui.read_text().strip(),'120')
        self.assertEqual(user.read_text().strip(),'120')
        self.assertEqual(cap.read_text().strip(),'0')

    def test_toggle_only_touches_requested_feature(self):
        self.call('apply','stock','120','0','0','0','0','1','-','-','0')
        self.write('bin/settings','#!/bin/sh\necho called > "$SYSROOT/unexpected"\nexit 1')
        self.write('bin/dumpsys','#!/bin/sh\necho called > "$SYSROOT/unexpected"\nexit 1')
        state=self.call('toggle','guard','1')
        self.assertEqual(state['config']['guard'],1)
        self.assertEqual(state['previous']['guard'],0)
        self.assertEqual(self.call('toggle','bbr','0')['tcp'],'cubic')
        self.assertFalse((self.root/'unexpected').exists())
        for obsolete in ['protect','charge']:
            self.call('toggle',obsolete,'1',success=False)
            self.call('toggle',obsolete,'0',success=False)
        self.assertEqual(self.maximum.read_text().strip(),'2000000')
        self.assertFalse((self.root/'unexpected').exists())
        for args in [('touch','1'),('guard','2'),('guard','0','1'),('bad','0')]:
            self.call('toggle',*args,success=False)
        self.assertEqual(self.call('toggle','guard','0')['previous']['guard'],1)

    def test_retired_triggers_in_legacy_config_and_slots(self):
        old='stock stock 0 1 1 1 0 com.example.game 8 auto 0 - 0 0,0,0,0'
        cfg=self.write('state/config',old)
        self.write('state/profile.1',old+'\n1797207826')
        self.write('state/previous',old)
        s=self.call('status')
        for item in [s['config'],s['previous'],self.call('profiles')[0]['config']]:
            self.assertFalse({'protect','charge','apps'} & item.keys())
        self.call('boot')
        self.assertEqual(self.maximum.read_text().strip(),'2000000')
        self.assertEqual((self.root/'state/reason').read_text().strip(),'none')
        self.assertEqual((self.root/'state/pressure').read_text().strip(),'normal')
        self.battery.write_text('Discharging\n')
        self.call('tick')
        self.assertEqual((self.root/'state/reason').read_text().strip(),'none')
        self.call('restore','1','1797207826')
        self.assertEqual(cfg.read_text().split()[4:8], ['0','0','0','-'])
        self.call('apply','stock','stock','0','0','1','1','0','-',success=False)
        self.assertEqual(self.maximum.read_text().strip(),'2000000')

    def test_retired_trigger_not_a_monitor_or_charging_rule(self):
        cfg=self.write('state/config','stock stock 0 0 1 1 0 com.example.game 8 auto 0')
        self.call('boot')
        self.call('tick',success=False)
        self.assertEqual(self.maximum.read_text().strip(),'2000000')
        cfg.write_text('stock stock 0 0 1 1 0 com.example.game 8 auto 0 com.example.game:balanced:inherit 0\n')
        self.call('boot')
        self.assertEqual(self.maximum.read_text().strip(),'1600000')
        self.assertEqual((self.root/'state/reason').read_text().strip(),'rule')
        self.call('toggle','guard','1')
        self.assertEqual(cfg.read_text().split()[4:8], ['0','0','0','-'])
        self.assertIn('com.example.game:balanced:inherit',cfg.read_text())

    def test_live_upgrade_avoids_raising_caps_when_hot(self):
        self.write("state/config","stock 120 0 0 1 1 1 - 8 auto 0 - 0 0,0,0,0")
        self.write("state/effective","battery:120")
        reason=self.write("state/reason","charging")
        self.write("state/clock_cpu_policy0","2000000 1400000 fixture")
        self.maximum.write_text("1400000\n")
        self.env["STATUS"]="3"
        for _ in range(2):
            self.call("tick")
            self.assertEqual(self.maximum.read_text().strip(),"1400000")
            self.assertEqual(reason.read_text().strip(),"cooldown")
        self.env["STATUS"]="0"
        self.call("tick")
        self.assertEqual(self.maximum.read_text().strip(),"2000000")
        self.assertEqual(reason.read_text().strip(),"none")
        self.call("tick")
        self.assertEqual(self.maximum.read_text().strip(),"2000000")

    def test_app_rules_and_screen_off(self):
        args=('apply','balanced','90','0','0','0','0','1','-')
        self.write('state/config','stock stock 0 0 0 0 1 - 8 auto 0')
        self.assertEqual(self.call('status')['config']['sleep'],0)
        for bad in ['com.example.game:stock:85','com.example:stock:60,com.example:battery:90',
                    'com.example:bad:90','com.example:stock:60;false', 'com.example:stock']:
            self.call(*args,bad,'1',success=False)
        self.call(*args,'-','2',success=False)
        rule='com.example:stock:inherit,com.example.game:performance:120'
        state=self.call(*args,rule,'1')
        self.assertEqual(state['previous']['profile'],'stock')
        self.assertEqual(state['config']['rules'],rule)
        actual=lambda name:(self.root/name).read_text().strip()
        self.assertEqual(actual('state/effective'),'performance:120')
        self.assertEqual(actual('state/reason'),'rule')
        self.assertEqual(actual('peak_refresh_rate'),'120.0')
        self.env['WAKE']='Dozing'
        self.call('tick')
        self.assertEqual(actual('state/effective'),'battery:stock')
        self.assertEqual(actual('state/reason'),'sleep')
        self.assertFalse((self.root/'peak_refresh_rate').exists())
        self.env['WAKE']='Awake'
        self.call('tick')
        self.assertEqual(actual('state/effective'),'performance:120')
        self.call(*args,'-','0')
        self.assertEqual(self.call('status')['previous']['rules'],rule)
        self.assertEqual(actual('peak_refresh_rate'),'90.0')
        self.assertEqual(actual('state/effective'),'balanced:90')

    def test_hyperos_display_mode(self):
        self.write('bin/dumpsys', """#!/bin/sh
echo 'DisplayDeviceInfo{"Built-in Screen": x, modeId 3, renderFrameRate 60.0, defaultModeId 2, supportedModes [{id=1, width=1220, fps=60.0}, {id=2, fps=144.0}, {id=3, fps=120.00001}]}'""")
        self.env['BB']=str(self.write('bin/box','#!/bin/sh\nexec "$@"'))
        out=subprocess.check_output(['/bin/sh','-c','. "$1"; display_hz','test',str(MODULE/'lib/sample.sh')],env=self.env,text=True)
        self.assertEqual(round(float(out)),120)

    def test_thermal_vote_limits_panel(self):
        self.write('bin/dumpsys', """#!/bin/sh
cat <<'OUTPUT'
DisplayDeviceInfo{"Built-in Screen": x, modeId 1, renderFrameRate 60.0, supportedModes [{id=1, fps=60.0}, {id=3, fps=120.00001}]}
  mVoteHistory:
      PRIORITY_THERMAL_LIMIT_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=90.0 }
  mVotesByDisplay:
    -1:
      PRIORITY_THERMAL_LIMIT_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=60.0 }
      PRIORITY_MIUI_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=120.0 }
    2:
      PRIORITY_THERMAL_LIMIT_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=30.0 }
  SensorObserver
OUTPUT""")
        self.env['BB']=str(self.write('bin/box','#!/bin/sh\nexec "$@"'))
        out=subprocess.check_output(['/bin/sh','-c','. "$1"; display_snapshot','test',str(MODULE/'lib/sample.sh')],env=self.env,text=True)
        self.assertEqual(out.strip(),'60 60 120')

    def test_surfaceflinger_overrides_stale_framework_rate(self):
        self.write('bin/dumpsys', """#!/bin/sh
case "$1" in
display) echo 'DisplayDeviceInfo{"Built-in Screen": x, modeId 3, supportedModes [{id=3, fps=120.00001}]}' ;;
SurfaceFlinger) cat <<'OUTPUT'
Display 9
    connectionType=External
    activeMode={id=1, vsyncRate=90.00 Hz, group=0}
Display 1
    connectionType=Internal
    renderRate=30.00 Hz
    activeMode={id=0, hwcId=0, resolution=1220x2712, vsyncRate=60.00 Hz, group=-1}
    displayModes=
        {id=2, vsyncRate=144.00 Hz}
OUTPUT
;;
esac""")
        self.env['BB']=str(self.write('bin/box','#!/bin/sh\nexec "$@"'))
        self.write('bin/kyroo-metrics',"""#!/bin/sh
echo '{"hz":null}'""")
        self.env['MODDIR']=str(self.root)
        output=subprocess.check_output(['/bin/sh','-c','. "$1"; sample panel','test',str(MODULE/'lib/sample.sh')],env=self.env,text=True)
        self.assertEqual(json.loads(output)['displayHz'],60)

    def test_sample_fallback(self):
        self.write('bin/dumpsys',"""#!/bin/sh
echo 'supportedModes [{id=4,fps=144.0}]'
echo 'activeMode={id=2, width=1220, height=2712, fps=90.0}'""")
        self.write('bin/kyroo-metrics',"""#!/bin/sh
echo '{"hz":null,"temp":32}'""")
        self.env['BB']=str(self.write('bin/box','#!/bin/sh\nexec "$@"'))
        self.env['MODDIR']=str(self.root)
        self.write('state/reason','malformed')
        for mode,expected in [('sample',None),('panel',90)]:
            output=subprocess.check_output(['/bin/sh','-c','. "$1"; sample "$2"','test',
                                str(MODULE/'lib/sample.sh'),mode],env=self.env,text=True)
            data=json.loads(output)
            self.assertEqual(data['displayHz'],expected)
            self.assertEqual(data['reason'],'unknown')
            self.assertEqual(data['tcp'],'cubic')

if __name__=='__main__':
    unittest.main()
