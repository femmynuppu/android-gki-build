"""Offline tests for the reversible render-thread affinity helper."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "module/lib/render.sh"


class RenderRouting(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sys = self.root / "sys"
        self.state = self.root / "state"
        self.bin = self.root / "bin"
        self.proc = self.sys / "proc"
        self.state.mkdir()
        self.bin.mkdir()
        (self.sys / "affinity").mkdir(parents=True)
        (self.proc / "sys/kernel/random").mkdir(parents=True)
        (self.proc / "sys/kernel/random/boot_id").write_text("01234567-89ab-cdef-0123-456789abcdef\n")
        self.uid = 10123
        self.pid = 4242
        self.tid = 4243
        self.package = "com.example.game"
        self.process(self.pid, self.tid)
        (self.sys / f"affinity/{self.tid}").write_text("0-7\n")
        (self.bin / "cmd").write_text(
            "#!/bin/sh\ncase \"$*\" in *com.example.game*) printf 'package:com.example.game uid:10123\\n' ;; esac\n"
        )
        (self.bin / "taskset").write_text("""#!/bin/sh
set -eu
[ "$1" = -p ] && [ "$#" = 3 ] || exit 2
printf '%s\\n' "$*" >> "$SYSROOT/taskset.log"
[ "${TASKSET_DENY:-}" != "$2:$3" ] || exit 1
case "$2" in
    ff) cpus=0-7 ;;
    f0) cpus=4-7 ;;
    f) cpus=0-3 ;;
    *) exit 2 ;;
esac
printf '%s\\n' "$cpus" > "$SYSROOT/affinity/$3"
status=$(find "$SYSROOT/proc" -path "*/task/$3/status" -print -quit)
if [ -n "$status" ]; then
    awk -v cpus="$cpus" '$1=="Cpus_allowed_list:" {$2=cpus} {print}' "$status" > "$status.new"
    mv "$status.new" "$status"
fi
""")
        (self.bin / "pidof").write_text("#!/bin/sh\nprintf '4242\\n'\n")
        for path in self.bin.iterdir():
            path.chmod(0o700)
        self.env = dict(os.environ, SYSROOT=str(self.sys), STATE=str(self.state), PATH=f"{self.bin}:/bin:/usr/bin")

    @staticmethod
    def stat_line(pid, comm, start):
        # proc stat fields after comm begin with field 3 (state).
        trailing = ["S"] + ["0"] * 18 + [str(start)]
        return f"{pid} ({comm}) " + " ".join(trailing) + "\n"

    def process(self, pid, tid, *, name="RenderThread", uid=10123, process_start=111, thread_start=222, package=None, affinity="0-7"):
        package = package or self.package
        proc = self.proc / str(pid)
        task = proc / "task" / str(tid)
        task.mkdir(parents=True, exist_ok=True)
        (proc / "cmdline").write_bytes((package + "\0").encode())
        (proc / "status").write_text(f"Name:\t{package}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
        (proc / "stat").write_text(self.stat_line(pid, package, process_start))
        (task / "comm").write_text(name + "\n")
        (task / "stat").write_text(self.stat_line(tid, name, thread_start))
        (task / "status").write_text(f"Name:\t{name}\nCpus_allowed_list:\t{affinity}\n")

    def run_sync(self, package=None, *, success=True):
        result = subprocess.run(
            ["/bin/sh", "-c", '. "$1"; render_sync "$2"', "test", str(LIB), package or ""],
            env=self.env, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode == 0, success, (result.returncode, result.stdout, result.stderr))
        return result

    def affinity(self, tid=None):
        return (self.sys / f"affinity/{tid or self.tid}").read_text().strip()

    def set_affinity(self, cpus, tid=None):
        target = tid or self.tid
        (self.sys / f"affinity/{target}").write_text(cpus + "\n")
        status = self.proc / str(self.pid) / "task" / str(target) / "status"
        text = "\n".join(
            "Cpus_allowed_list:\t" + cpus if line.startswith("Cpus_allowed_list:") else line
            for line in status.read_text().splitlines()
        ) + "\n"
        status.write_text(text)

    def test_routes_only_allowlisted_threads_and_restores_on_exit(self):
        self.run_sync(self.package)
        self.assertEqual(self.affinity(), "4-7")
        self.assertEqual((self.state / "routing").read_text().strip(), "active")
        record = (self.state / "render").read_text().strip().split()
        self.assertEqual(record, [
            str(self.pid), str(self.tid), "111", "222", str(self.uid),
            "01234567-89ab-cdef-0123-456789abcdef", self.package,
            "RenderThread", "0-7", "4-7",
        ])
        self.assertIn("-p f0 4243", (self.sys / "taskset.log").read_text())
        self.run_sync(self.package)
        self.assertEqual(len((self.state / "render").read_text().splitlines()), 1)
        self.run_sync()
        self.assertEqual(self.affinity(), "0-7")
        self.assertFalse((self.state / "render").exists())
        self.assertEqual((self.state / "routing").read_text().strip(), "idle")

    def test_retries_failed_restore_and_keeps_ownership_record(self):
        self.run_sync(self.package)
        self.env["TASKSET_DENY"] = "ff:4243"
        self.run_sync(success=False)
        self.assertEqual(self.affinity(), "4-7")
        self.assertTrue((self.state / "render").is_file())
        self.env.pop("TASKSET_DENY")
        self.run_sync()
        self.assertEqual(self.affinity(), "0-7")
        self.assertFalse((self.state / "render").exists())

    def test_unknown_new_package_restores_previous_game(self):
        self.run_sync(self.package)
        self.run_sync("com.other.game")
        self.assertEqual(self.affinity(), "0-7")
        self.assertFalse((self.state / "render").exists())
        self.assertEqual((self.state / "routing").read_text().strip(), "unavailable")

    def test_does_not_affect_unapproved_threads_or_other_uid(self):
        self.process(5252, 5253, name="RenderThread", uid=10124)
        self.process(6262, 6263, name="AudioTrack", uid=self.uid)
        (self.sys / "affinity/5253").write_text("0-7\n")
        (self.sys / "affinity/6263").write_text("0-7\n")
        self.run_sync(self.package)
        self.assertEqual(self.affinity(), "4-7")
        self.assertEqual(self.affinity(5253), "0-7")
        self.assertEqual(self.affinity(6263), "0-7")

    def test_does_not_restore_after_pid_reuse_or_external_affinity_change(self):
        self.run_sync(self.package)
        # A new process reuses the old PID/TID. Its start time no longer matches.
        self.process(self.pid, self.tid, process_start=333, thread_start=444)
        self.run_sync()
        self.assertEqual(self.affinity(), "4-7")

        # A system policy changes affinity after Kyroo applies it. Leave it alone.
        self.process(self.pid, self.tid)
        self.set_affinity("0-7")
        self.run_sync(self.package)
        self.assertEqual(self.affinity(), "4-7")
        self.set_affinity("0-3")
        self.run_sync(self.package)
        self.assertEqual(self.affinity(), "0-3")
        self.assertEqual((self.state / "routing").read_text().strip(), "unavailable")
        self.run_sync()
        self.assertEqual(self.affinity(), "0-3")

    def test_only_uses_big_core_intersection(self):
        self.set_affinity("0-3")
        self.run_sync(self.package)
        self.assertEqual(self.affinity(), "0-3")
        self.assertEqual((self.state / "routing").read_text().strip(), "unavailable")

    def test_pid_start_and_thread_start_are_parsed_from_stat(self):
        script = f'. "{LIB}"; _kyroo_render_stat_start "$1"'
        result = subprocess.run(["/bin/sh", "-c", script, "test", str(self.proc / str(self.pid) / "stat")],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "111")

    def test_rejects_symlinked_state(self):
        (self.state / "render").symlink_to(self.root / "outside")
        self.run_sync(self.package)
        self.assertEqual((self.state / "routing").read_text().strip(), "unavailable")


if __name__ == "__main__":
    unittest.main()
