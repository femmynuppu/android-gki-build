//go:build linux && arm64

// Single-purpose PID 1 for a diskless, network-isolated ARM64 guest.
package main

import (
	"bytes"
	"fmt"
	"io"
	"net"
	"os"
	"runtime/debug"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}
func check(v bool, s string) {
	if !v {
		panic(s)
	}
}
func read(path string) string {
	d, e := os.ReadFile(path)
	must(e)
	return strings.TrimSpace(string(d))
}
func write(path, s string) { must(os.WriteFile(path, []byte(s+"\n"), 0600)) }
func node(path string, mode uint32, major, minor int) {
	e := syscall.Mknod(path, mode|0600, ((major&4095)<<8)|(minor&255)|((minor&0xfff00)<<12))
	if e != syscall.EEXIST {
		must(e)
	}
}
func logf(m string, a ...any) { fmt.Printf("GKI-CHECK "+m+"\n", a...) }
func test(name string, run func()) (passed bool) {
	defer func() {
		if v := recover(); v != nil {
			logf("FAIL %s %v", name, v)
			debug.PrintStack()
		}
	}()
	run()
	logf("PASS %s", name)
	return true
}
func zram() {
	base := "/sys/block/zram0/"
	var major, minor int
	_, e := fmt.Sscanf(read(base+"dev"), "%d:%d", &major, &minor)
	must(e)
	node("/dev/zram0", syscall.S_IFBLK, major, minor)
	algs := read(base + "comp_algorithm")
	logf("zram %s", algs)
	check(strings.Contains(algs, "[lz4kd]"), "default compressor")
	page := make([]byte, 4096*64)
	for i := range page {
		page[i] = byte(i % 127)
		if i%33 == 0 {
			page[i] = byte(i / 4096)
		}
	}
	verify := make([]byte, len(page))
	for _, alg := range []string{"lz4kd", "lz4k", "lz4k_oplus", "lz4", "lz4hc", "zstd", "lzo", "lzo-rle", "deflate", "842"} {
		write(base+"comp_algorithm", alg)
		check(strings.Contains(read(base+"comp_algorithm"), "["+alg+"]"), "selection "+alg)
		write(base+"disksize", "4194304")
		f, e := os.OpenFile("/dev/zram0", os.O_RDWR|syscall.O_SYNC, 0)
		must(e)
		n, e := f.Write(page)
		must(e)
		check(n == len(page), "short write")
		must(f.Sync())
		must(f.Close())
		write("/proc/sys/vm/drop_caches", "3")
		clear(verify)
		f, e = os.Open("/dev/zram0")
		must(e)
		n, e = io.ReadFull(f, verify)
		must(e)
		must(f.Close())
		check(n == len(page) && bytes.Equal(verify, page), "data mismatch "+alg)
		mm := read(base + "mm_stat")
		var original, compressed uint64
		_, e = fmt.Sscanf(mm, "%d %d", &original, &compressed)
		must(e)
		check(original >= uint64(len(page)) && compressed > 0 && compressed < original, "no compressed pages "+alg)
		logf("roundtrip %s %d -> %d bytes", alg, original, compressed)
		write(base+"reset", "1")
	}
}
func tcp() {
	available := read("/proc/sys/net/ipv4/tcp_available_congestion_control")
	def := read("/proc/sys/net/ipv4/tcp_congestion_control")
	logf("TCP available %s default %s", available, def)
	check(def == "bbr3" && strings.Contains(" "+available+" ", " bbr "), "BBR and BBRv3")
	fd, e := syscall.Socket(syscall.AF_INET, syscall.SOCK_DGRAM, 0)
	must(e)
	var ifr [40]byte
	copy(ifr[:], "lo")
	_, _, err := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.SIOCGIFFLAGS, uintptr(unsafe.Pointer(&ifr[0])))
	if err != 0 {
		panic(err)
	}
	ifr[16] |= syscall.IFF_UP
	_, _, err = syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.SIOCSIFFLAGS, uintptr(unsafe.Pointer(&ifr[0])))
	if err != 0 {
		panic(err)
	}
	syscall.Close(fd)
	l, e := net.Listen("tcp4", "127.0.0.1:0")
	must(e)
	defer l.Close()
	b := bytes.Repeat([]byte("bbr3-smoke-test-"), 65536)
	for i := 0; i < 8; i++ {
		c, e := net.DialTimeout("tcp4", l.Addr().String(), 5*time.Second)
		must(e)
		s, e := l.Accept()
		must(e)
		deadline := time.Now().Add(10 * time.Second)
		s.SetDeadline(deadline)
		c.SetDeadline(deadline)
		result := make(chan error, 1)
		go func() { _, err := c.Write(b); result <- err }()
		out := make([]byte, len(b))
		_, e = io.ReadFull(s, out)
		must(e)
		must(<-result)
		check(bytes.Equal(b, out), "TCP contents")
		raw, e := c.(*net.TCPConn).SyscallConn()
		must(e)
		var switchErr error
		must(raw.Control(func(fd uintptr) {
			for _, cc := range []string{"cubic", "bbr", "bbr3"} {
				if switchErr = syscall.SetsockoptString(int(fd), syscall.IPPROTO_TCP, syscall.TCP_CONGESTION, cc); switchErr != nil {
					return
				}
			}
		}))
		must(switchErr)
		_, e = c.Write([]byte("bbr3"))
		must(e)
		var probe [4]byte
		_, e = io.ReadFull(s, probe[:])
		must(e)
		check(string(probe[:]) == "bbr3", "loopback after switching")
		must(s.Close())
		must(c.Close())
	}
	logf("TCP loopback %d bytes, 8 sockets, cubic/bbr/bbr3 switching", len(b)*8)
}
func main() {
	if os.Getpid() != 1 {
		os.Exit(10)
	}
	must(syscall.Mount("proc", "/proc", "proc", 0, ""))
	check(strings.Contains(read("/proc/cmdline"), "gki_smoketest=1"), "not test guest")
	must(syscall.Mount("sysfs", "/sys", "sysfs", 0, ""))
	node("/dev/ttyAMA0", syscall.S_IFCHR, 204, 64)
	f, e := os.OpenFile("/dev/ttyAMA0", os.O_RDWR, 0)
	if e == nil {
		os.Stdout = f
		os.Stderr = f
		syscall.Dup3(int(f.Fd()), 1, 0)
		syscall.Dup3(int(f.Fd()), 2, 0)
	}
	logf("BOOT %s", read("/proc/version"))
	logf("page size %d", os.Getpagesize())
	ok := test("identity", func() {
		check(strings.HasPrefix(read("/proc/sys/kernel/osrelease"), "6.12.38-android16-5"), "release")
		check(os.Getpagesize() == 4096, "page size")
	})
	ok = test("BBG_LSM", func() {
		must(syscall.Mount("securityfs", "/sys/kernel/security", "securityfs", 0, ""))
		names := read("/sys/kernel/security/lsm")
		logf("LSMs %s", names)
		for _, name := range []string{"capability", "selinux", "baseband_guard", "bpf"} {
			check(strings.Contains(","+names+",", ","+name+","), name+" not registered")
		}
	}) && ok
	ok = test("VPNHide_registration", func() {
		for _, p := range []string{"/proc/vpnhide_ctl", "/proc/vpnhide_diag"} {
			_, e := os.Stat(p)
			must(e)
		}
	}) && ok
	ok = test("TCP_BBR3", tcp) && ok
	ok = test("ZRAM", zram) && ok
	logf("FINISH success=%t", ok)
	syscall.Sync()
	time.Sleep(time.Second / 4)
	syscall.Reboot(syscall.LINUX_REBOOT_CMD_POWER_OFF)
	for {
		time.Sleep(time.Second)
	}
}
