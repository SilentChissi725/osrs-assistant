package main

import (
	"os/exec"
	"strings"
	"testing"
	"unsafe"
)

func TestSizesOfWindowsData(t *testing.T) {
	if size := unsafe.Sizeof(trayData{}); size != 976 {
		t.Error("NOTIFYICONDATAW must have 976 bytes, not", size)
	}
	if size := unsafe.Sizeof(windowClass{}); size != 80 {
		t.Error("WNDCLASSEXW must have 80 bytes, not", size)
	}
}

func TestWindowAndIcon(t *testing.T) {
	tr := &tray{}
	if err := tr.open(); err != nil {
		t.Fatal(err)
	}
	if tr.icon == 0 {
		t.Error("Windows cannot read the icon")
	}
	tr.say("test")
}

func TestClipboard(t *testing.T) {
	want := "OSRS1-" + strings.Repeat("aB3_-", 60)
	command := exec.Command("powershell", "-NoProfile", "-Command", "Set-Clipboard -Value '"+want+"'")
	if output, err := command.CombinedOutput(); err != nil {
		t.Skip("no clipboard here:", string(output))
	}
	if got, err := clipboard(); err != nil || strings.TrimSpace(got) != want {
		t.Errorf("%q %v", got, err)
	}
}

func TestStartWithWindows(t *testing.T) {
	before := startsWithWindows()
	defer setStartWithWindows(before)
	if !setStartWithWindows(true) || !startsWithWindows() {
		t.Error("cannot turn on")
	}
	if !setStartWithWindows(false) || startsWithWindows() {
		t.Error("cannot turn off")
	}
}
