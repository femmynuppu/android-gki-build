//go:build linux && arm64

package main

import (
	"fmt"
	"os"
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
func logf(s string, a ...any) { fmt.Printf("GKI-RADIO "+s+"\n", a...) }
func load(name string) error {
	f, err := os.Open("/modules/" + name + ".ko")
	if err != nil {
		return err
	}
	defer f.Close()
	param := []byte{0}
	if name == "mac80211_hwsim" {
		param = []byte("radios=2\x00")
	}
	_, _, errno := syscall.Syscall(syscall.SYS_FINIT_MODULE, f.Fd(), uintptr(unsafe.Pointer(&param[0])), 0)
	if errno != 0 {
		return errno
	}
	state, e := os.ReadFile("/sys/module/" + strings.ReplaceAll(name, "-", "_") + "/initstate")
	if e != nil {
		return e
	}
	if strings.TrimSpace(string(state)) != "live" {
		return fmt.Errorf("state %q", state)
	}
	return nil
}

func wlan(name string) error {
	fd, e := syscall.Socket(syscall.AF_INET, syscall.SOCK_DGRAM, 0)
	if e != nil {
		return e
	}
	defer syscall.Close(fd)
	var req [40]byte
	copy(req[:], name)
	ioctl := func(op uintptr) error {
		_, _, err := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), op, uintptr(unsafe.Pointer(&req[0])))
		if err != 0 {
			return err
		}
		return nil
	}
	if err := ioctl(syscall.SIOCGIFFLAGS); err != nil {
		return err
	}
	req[16] |= syscall.IFF_UP
	if err := ioctl(syscall.SIOCSIFFLAGS); err != nil {
		return err
	}
	if err := ioctl(syscall.SIOCGIFFLAGS); err != nil {
		return err
	}
	if req[16]&syscall.IFF_UP == 0 {
		return fmt.Errorf("%s did not come up", name)
	}
	req[16] &^= syscall.IFF_UP
	return ioctl(syscall.SIOCSIFFLAGS)
}

func main() {
	if os.Getpid() != 1 {
		os.Exit(10)
	}
	must(syscall.Mount("proc", "/proc", "proc", 0, ""))
	must(syscall.Mount("sysfs", "/sys", "sysfs", 0, ""))
	f, e := os.OpenFile("/dev/ttyAMA0", os.O_RDWR, 0)
	if e == nil {
		os.Stdout = f
		os.Stderr = f
		syscall.Dup3(int(f.Fd()), 1, 0)
		syscall.Dup3(int(f.Fd()), 2, 0)
	}
	version, e := os.ReadFile("/proc/sys/kernel/osrelease")
	must(e)
	logf("BOOT %s", strings.TrimSpace(string(version)))
	if os.Getpagesize() != 4096 || !strings.HasPrefix(string(version), "6.12.38-android16-5-") {
		panic("wrong target")
	}
	data, e := os.ReadFile("/load-order")
	must(e)
	success := true
	for _, name := range strings.Fields(string(data)) {
		if err := load(name); err != nil {
			logf("FAIL %s %v", name, err)
			success = false
		} else {
			logf("LOADED %s", name)
		}
	}
	time.Sleep(time.Second / 4)
	for _, d := range []string{"/sys/class/ieee80211", "/sys/class/net", "/sys/class/bluetooth", "/sys/class/nfc", "/sys/class/rfkill"} {
		a, err := os.ReadDir(d)
		var names []string
		for _, f := range a {
			names = append(names, f.Name())
		}
		logf("DEVICES %s %v %v", d, names, err)
	}
	for _, af := range []int{31, 39} {
		fd, err := syscall.Socket(af, syscall.SOCK_RAW, 0)
		if err != nil {
			logf("FAIL socket family %d %v", af, err)
			success = false
		} else {
			logf("SOCKET %d OK", af)
			syscall.Close(fd)
		}
	}
	for _, name := range []string{"wlan0", "wlan1"} {
		if e := wlan(name); e != nil {
			logf("FAIL %s %v", name, e)
			success = false
		} else {
			logf("WIFI %s up/down OK", name)
		}
	}
	logf("FINISH success=%t", success)
	time.Sleep(150 * time.Millisecond)
	syscall.Reboot(syscall.LINUX_REBOOT_CMD_POWER_OFF)
	for {
		time.Sleep(time.Second)
	}
}
