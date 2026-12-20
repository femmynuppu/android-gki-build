//go:build linux && arm64

package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"os"
	"strconv"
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
	if success {
		success = probe("HCI", vhci) && success
		success = probe("NFC", nfc) && success
		success = probe("WIFI", adHoc) && success
	}
	logf("FINISH success=%t", success)
	time.Sleep(150 * time.Millisecond)
	syscall.Reboot(syscall.LINUX_REBOOT_CMD_POWER_OFF)
	for {
		time.Sleep(time.Second)
	}
}

func checked(ok bool, msg string) {
	if !ok {
		panic(msg)
	}
}
func probe(name string, fn func()) (success bool) {
	defer func() {
		if x := recover(); x != nil {
			logf("FAIL %s: %v", name, x)
		}
	}()
	fn()
	logf("TEST %s OK", name)
	return true
}
func pathText(p string) string {
	d, err := os.ReadFile(p)
	must(err)
	return strings.TrimSpace(string(d))
}

// vhci creates an in-memory Bluetooth controller. This does not test a physical radio.
func vhci() {
	var major, minor int
	_, err := fmt.Sscanf(pathText("/sys/class/misc/vhci/dev"), "%d:%d", &major, &minor)
	must(err)
	must(syscall.Mknod("/dev/vhci", syscall.S_IFCHR|0600, (major<<8)|(minor&255)|((minor&0xfff00)<<12)))
	before, err := os.ReadDir("/sys/class/bluetooth")
	must(err)
	checked(len(before) == 0, "expected no pre-existing Bluetooth controller in QEMU")
	f, e := os.OpenFile("/dev/vhci", os.O_RDWR|syscall.O_NONBLOCK, 0)
	must(e)
	defer f.Close()
	n, e := f.Write([]byte{0xff, 0x80})
	must(e)
	checked(n == 2, "vhci init")
	// hci_vhci can purge the raw controller's reply queue on close/flush.
	// Check the kernel's registered device and its lifetime instead of a
	// nonblocking read racing that cleanup.
	after, e := os.ReadDir("/sys/class/bluetooth")
	must(e)
	checked(len(after) == 1 && strings.HasPrefix(after[0].Name(), "hci"), "expected one virtual controller")
	name := after[0].Name()
	path := "/sys/class/bluetooth/" + name
	dest, e := os.Readlink(path)
	must(e)
	checked(strings.Contains(dest, "/virtual/bluetooth/"), "unexpected physical Bluetooth device")
	must(f.Close())
	_, e = os.Stat(path)
	checked(os.IsNotExist(e), "virtual controller still registered after close")
	logf("BLUETOOTH virtual controller %s registered and released", name)
}

var le = binary.LittleEndian

func u32(n int) []byte { data := make([]byte, 4); le.PutUint32(data, uint32(n)); return data }
func attr(index int, d []byte) []byte {
	n := 4 + len(d)
	r := make([]byte, (n+3) & ^3)
	le.PutUint16(r, uint16(n))
	le.PutUint16(r[2:], uint16(index))
	copy(r[4:], d)
	return r
}
func genl(family, cmd, flags int, attrs ...[]byte) []byte {
	fd, e := syscall.Socket(syscall.AF_NETLINK, syscall.SOCK_RAW, syscall.NETLINK_GENERIC)
	must(e)
	defer syscall.Close(fd)
	must(syscall.SetsockoptTimeval(fd, syscall.SOL_SOCKET, syscall.SO_RCVTIMEO, &syscall.Timeval{Sec: 3}))
	data := make([]byte, 20)
	le.PutUint16(data[4:], uint16(family))
	le.PutUint16(data[6:], uint16(flags|1))
	le.PutUint32(data[8:], 1)
	data[16] = byte(cmd)
	data[17] = 1
	for _, a := range attrs {
		data = append(data, a...)
	}
	le.PutUint32(data, uint32(len(data)))
	must(syscall.Sendto(fd, data, 0, &syscall.SockaddrNetlink{Family: syscall.AF_NETLINK}))
	reply := make([]byte, 16384)
	n, _, e := syscall.Recvfrom(fd, reply, 0)
	must(e)
	checked(n >= 16, "short netlink response")
	switch le.Uint16(reply[4:6]) {
	case syscall.NLMSG_ERROR:
		checked(n >= 20, "short netlink ack")
		errno := int32(le.Uint32(reply[16:20]))
		if errno != 0 {
			panic(fmt.Sprintf("family %d command %d: %s", family, cmd, syscall.Errno(-errno)))
		}
		return nil
	case syscall.NLMSG_DONE:
		checked(n >= 20 && le.Uint32(reply[16:]) == 0, "netlink dump failed")
		return nil
	}
	checked(n >= 20, "short generic netlink payload")
	return reply[20:n]
}
func family(name string) int {
	data := genl(16, 3, 0, attr(2, append([]byte(name), 0)))
	for len(data) >= 4 {
		n := int(le.Uint16(data))
		checked(n >= 4 && n <= len(data), "netlink nla size")
		if le.Uint16(data[2:4]) == 1 && n >= 6 {
			return int(le.Uint16(data[4:]))
		}
		padded := (n + 3) & ^3
		checked(padded <= len(data), "truncated netlink attribute")
		data = data[padded:]
	}
	panic("missing " + name + " family")
}
func nfc() {
	// NFC_CMD_GET_DEVICE with NLM_F_DUMP succeeds with an empty list in QEMU.
	f := family("nfc")
	d := genl(f, 1, 0x300)
	logf("NFC generic netlink family %d, query complete, controller payload %d bytes", f, len(d))
}
func ifUp(name string, on bool) {
	fd, e := syscall.Socket(syscall.AF_INET, syscall.SOCK_DGRAM, 0)
	must(e)
	defer syscall.Close(fd)
	var req [40]byte
	copy(req[:], name)
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.SIOCGIFFLAGS, uintptr(unsafe.Pointer(&req[0])))
	if errno != 0 {
		panic(errno)
	}
	if on {
		req[16] |= syscall.IFF_UP
	} else {
		req[16] &^= syscall.IFF_UP
	}
	_, _, errno = syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.SIOCSIFFLAGS, uintptr(unsafe.Pointer(&req[0])))
	if errno != 0 {
		panic(errno)
	}
}
func adHoc() {
	// Use only the two mac80211_hwsim devices loaded in this isolated guest.
	// SET_INTERFACE selects IBSS. JOIN_IBSS gives both interfaces the same BSSID.
	f := family("nl80211")
	var ids []int
	for _, name := range []string{"wlan0", "wlan1"} {
		id, e := strconv.Atoi(pathText("/sys/class/net/" + name + "/ifindex"))
		must(e)
		ids = append(ids, id)
		genl(f, 6, 4, attr(3, u32(id)), attr(5, u32(1)))
		ifUp(name, true)
		defer ifUp(name, false)
		genl(f, 43, 4, attr(3, u32(id)), attr(52, []byte("gki-radio-test")), attr(38, u32(2412)), attr(60, nil), attr(6, []byte{2, 0, 1, 2, 3, 4}))
		defer genl(f, 44, 4, attr(3, u32(id)))
	}
	for i := 0; i < 45; i++ {
		if pathText("/sys/class/net/wlan0/carrier") == "1" && pathText("/sys/class/net/wlan1/carrier") == "1" {
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	for _, name := range []string{"wlan0", "wlan1"} {
		checked(pathText("/sys/class/net/"+name+"/carrier") == "1", name+" has no carrier")
	}
	time.Sleep(1400 * time.Millisecond)
	logf("WIFI simulated networks up, nl80211 family %d", f)
	// IEEE local experimental protocol, limited to the guest's mac80211_hwsim pair.
	for i := 0; i < 2; i++ {
		const proto = 0xb588
		rx, err := syscall.Socket(syscall.AF_PACKET, syscall.SOCK_DGRAM, proto)
		must(err)
		defer syscall.Close(rx)
		tx, err := syscall.Socket(syscall.AF_PACKET, syscall.SOCK_DGRAM, proto)
		must(err)
		defer syscall.Close(tx)
		must(syscall.Bind(rx, &syscall.SockaddrLinklayer{Ifindex: ids[1-i], Protocol: proto}))
		must(syscall.SetsockoptTimeval(rx, syscall.SOL_SOCKET, syscall.SO_RCVTIMEO, &syscall.Timeval{Sec: 3}))
		frame := bytes.Repeat([]byte("gki-radio-payload-"+strconv.Itoa(i)), 32)
		for iter := 0; iter < 3; iter++ {
			frame[0] = byte(iter)
			must(syscall.Sendto(tx, frame, 0, &syscall.SockaddrLinklayer{Ifindex: ids[i], Protocol: proto, Halen: 6, Addr: [8]uint8{255, 255, 255, 255, 255, 255}}))
			var r [2048]byte
			n, src, err := syscall.Recvfrom(rx, r[:], 0)
			must(err)
			checked(src.(*syscall.SockaddrLinklayer).Ifindex == ids[1-i] && bytes.Equal(frame, r[:n]), "wrong frame contents or interface")
		}
		logf("WIFI wlan%d -> wlan%d 3 x %d bytes verified", i, 1-i, len(frame))
	}
}
