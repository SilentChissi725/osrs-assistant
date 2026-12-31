// The tray icon. It uses only functions of Windows, no extra libraries.
package main

import (
	"context"
	_ "embed"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"unsafe"
)

//go:embed icon.png
var iconPNG []byte

const (
	runKey = `Software\Microsoft\Windows\CurrentVersion\Run`

	wmDestroy, wmCommand, wmLeftUp, wmRightUp = 0x0002, 0x0111, 0x0202, 0x0205
	wmTray, wmStatus                          = 0x8001, 0x8002 // WM_APP + 1, WM_APP + 2

	menuLink, menuStart, menuQuit = 1, 2, 3
	currentUser                   = 0x80000001
)

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	advapi32 = syscall.NewLazyDLL("advapi32.dll")

	registerClass     = user32.NewProc("RegisterClassExW")
	createWindow      = user32.NewProc("CreateWindowExW")
	defWindowProc     = user32.NewProc("DefWindowProcW")
	getMessage        = user32.NewProc("GetMessageW")
	dispatchMessage   = user32.NewProc("DispatchMessageW")
	postMessage       = user32.NewProc("PostMessageW")
	postQuit          = user32.NewProc("PostQuitMessage")
	registerMessage   = user32.NewProc("RegisterWindowMessageW")
	createPopupMenu   = user32.NewProc("CreatePopupMenu")
	appendMenu        = user32.NewProc("AppendMenuW")
	trackPopupMenu    = user32.NewProc("TrackPopupMenu")
	destroyMenu       = user32.NewProc("DestroyMenu")
	setForeground     = user32.NewProc("SetForegroundWindow")
	getCursorPos      = user32.NewProc("GetCursorPos")
	createIcon        = user32.NewProc("CreateIconFromResourceEx")
	messageBox        = user32.NewProc("MessageBoxW")
	openClipboard     = user32.NewProc("OpenClipboard")
	closeClipboard    = user32.NewProc("CloseClipboard")
	getClipboardData  = user32.NewProc("GetClipboardData")
	notifyIcon        = shell32.NewProc("Shell_NotifyIconW")
	globalLock        = kernel32.NewProc("GlobalLock")
	globalUnlock      = kernel32.NewProc("GlobalUnlock")
	globalSize        = kernel32.NewProc("GlobalSize")
	moveMemory        = kernel32.NewProc("RtlMoveMemory")
	createMutex       = kernel32.NewProc("CreateMutexW")
	regSetKeyValue    = advapi32.NewProc("RegSetKeyValueW")
	regDeleteKeyValue = advapi32.NewProc("RegDeleteKeyValueW")
	regGetValue       = advapi32.NewProc("RegGetValueW")
)

type windowClass struct {
	size, style                        uint32
	proc                               uintptr
	classExtra, windowExtra            int32
	instance, icon, cursor, background uintptr
	menuName, className                *uint16
	smallIcon                          uintptr
}

type point struct{ x, y int32 }

type message struct {
	window         uintptr
	message        uint32
	wParam, lParam uintptr
	time           uint32
	at             point
}

type trayData struct {
	size                uint32
	window              uintptr
	id, flags, callback uint32
	icon                uintptr
	tip                 [128]uint16
	state, stateMask    uint32
	info                [256]uint16
	version             uint32
	infoTitle           [64]uint16
	infoFlags           uint32
	guid                struct {
		a    uint32
		b, c uint16
		d    [8]byte
	}
	balloonIcon uintptr
}

type tray struct {
	window  uintptr
	icon    uintptr
	created uintptr // message that Windows sends when the task bar starts again
	up      *Uploader
	wake    chan struct{}

	mutex  sync.Mutex
	status string
}

func text(value string) *uint16 {
	result, err := syscall.UTF16PtrFromString(value)
	if err != nil {
		return new(uint16)
	}
	return result
}

func pointer[T any](value *T) uintptr { return uintptr(unsafe.Pointer(value)) }

func show(value string, problem bool) {
	kind := uintptr(0x40) // information
	if problem {
		kind = 0x30 // warning
	}
	messageBox.Call(0, pointer(text(value)), pointer(text(title)), kind|0x10000) // in front of other windows
}

func clipboard() (string, error) {
	// The clipboard belongs to one thread.
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if ok, _, _ := openClipboard.Call(0); ok == 0 {
		return "", errors.New("a different program uses the clipboard. Try again")
	}
	defer closeClipboard.Call()
	handle, _, _ := getClipboardData.Call(13) // CF_UNICODETEXT
	if handle == 0 {
		return "", nil
	}
	size, _, _ := globalSize.Call(handle)
	address, _, _ := globalLock.Call(handle)
	if address == 0 || size < 2 {
		return "", nil
	}
	defer globalUnlock.Call(handle)
	buffer := make([]uint16, min(size/2, 8192))
	moveMemory.Call(pointer(&buffer[0]), address, uintptr(len(buffer)*2))
	return syscall.UTF16ToString(buffer), nil
}

func startsWithWindows() bool {
	result, _, _ := regGetValue.Call(currentUser, pointer(text(runKey)), pointer(text(title)), 2, 0, 0, 0)
	return result == 0
}

func setStartWithWindows(on bool) bool {
	if !on {
		result, _, _ := regDeleteKeyValue.Call(currentUser, pointer(text(runKey)), pointer(text(title)))
		return result == 0
	}
	program, err := os.Executable()
	if err != nil {
		return false
	}
	value, err := syscall.UTF16FromString(`"` + program + `"`)
	if err != nil {
		return false
	}
	result, _, _ := regSetKeyValue.Call(currentUser, pointer(text(runKey)), pointer(text(title)), 1, pointer(&value[0]), uintptr(len(value)*2))
	return result == 0
}

func (t *tray) notify(action uintptr) bool {
	t.mutex.Lock()
	status := t.status
	t.mutex.Unlock()
	data := trayData{window: t.window, id: 1, flags: 1 | 2 | 4, callback: wmTray, icon: t.icon}
	data.size = uint32(unsafe.Sizeof(data))
	tip, _ := syscall.UTF16FromString(title + "\n" + status)
	copy(data.tip[:len(data.tip)-1], tip)
	ok, _, _ := notifyIcon.Call(action, pointer(&data))
	return ok != 0
}

func (t *tray) say(status string) {
	t.mutex.Lock()
	t.status = status
	t.mutex.Unlock()
	postMessage.Call(t.window, wmStatus, 0, 0)
}

func (t *tray) menu() {
	t.mutex.Lock()
	status := t.status
	t.mutex.Unlock()
	menu, _, _ := createPopupMenu.Call()
	defer destroyMenu.Call(menu)
	add := func(flags, id uintptr, label string) { appendMenu.Call(menu, flags, id, pointer(text(label))) }
	for _, line := range strings.Split(status, "\n") {
		add(0x2, 0, line) // grey: only information
	}
	add(0x800, 0, "") // line
	add(0, menuLink, "Link with the text I copied in Discord")
	checked := uintptr(0)
	if startsWithWindows() {
		checked = 0x8
	}
	add(checked, menuStart, "Start with Windows")
	add(0, menuQuit, "Quit")
	var at point
	getCursorPos.Call(pointer(&at))
	setForeground.Call(t.window) // If not, the menu stays open when the player clicks next to it.
	trackPopupMenu.Call(menu, 0, uintptr(at.x), uintptr(at.y), 0, t.window, 0)
}

func (t *tray) link() {
	copied, err := clipboard()
	if err == nil {
		err = t.up.Link(context.Background(), copied)
	}
	if err != nil {
		show("Not linked: "+err.Error()+".", true)
		return
	}
	setStartWithWindows(true)
	select {
	case t.wake <- struct{}{}:
	default:
	}
	show("This PC is linked. Your account data is on its way.\n\nThe program now starts with Windows. You can change that in its menu. To check, type /account list in Discord.", false)
}

func (t *tray) handle(window, number, wParam, lParam uintptr) uintptr {
	switch number {
	case wmTray:
		if lParam == wmLeftUp || lParam == wmRightUp {
			t.menu()
		}
		return 0
	case wmStatus:
		t.notify(1)
		return 0
	case wmCommand:
		switch wParam & 0xffff {
		case menuLink:
			go t.link()
		case menuStart:
			if !setStartWithWindows(!startsWithWindows()) {
				go show("Windows did not accept the change.", true)
			}
		case menuQuit:
			t.notify(2)
			postQuit.Call(0)
		}
		return 0
	case wmDestroy:
		postQuit.Call(0)
		return 0
	}
	if t.created != 0 && number == t.created {
		t.notify(0)
	}
	result, _, _ := defWindowProc.Call(window, number, wParam, lParam)
	return result
}

// open makes the hidden window that gets the messages of the icon.
func (t *tray) open() error {
	t.created, _, _ = registerMessage.Call(pointer(text("TaskbarCreated")))
	t.icon, _, _ = createIcon.Call(pointer(&iconPNG[0]), uintptr(len(iconPNG)), 1, 0x00030000, 32, 32, 0)
	name := text("OSRSAssistantUploader")
	class := windowClass{proc: syscall.NewCallback(t.handle), className: name}
	class.size = uint32(unsafe.Sizeof(class))
	if ok, _, err := registerClass.Call(pointer(&class)); ok == 0 {
		return err
	}
	window, _, err := createWindow.Call(0, pointer(name), pointer(text(title)), 0, 0, 0, 0, 0, 0, 0, 0, 0)
	if window == 0 {
		return err
	}
	t.window = window
	return nil
}

func loop() {
	var next message
	for {
		if more, _, _ := getMessage.Call(pointer(&next), 0, 0, 0); int32(more) <= 0 {
			return
		}
		dispatchMessage.Call(pointer(&next))
	}
}

func main() {
	runtime.LockOSThread()
	if _, _, err := createMutex.Call(0, 0, pointer(text(`Local\OSRSAssistantUploader`))); err == syscall.ERROR_ALREADY_EXISTS {
		show("The program runs already. Look for its icon next to the clock.", false)
		return
	}
	home, homeErr := os.UserHomeDir()
	settings, settingsErr := os.UserConfigDir()
	if homeErr != nil || settingsErr != nil {
		show("Windows does not tell where your user folder is.", true)
		return
	}
	t := &tray{status: "Starting", wake: make(chan struct{}, 1)}
	t.up = NewUploader(filepath.Join(home, ".runelite", "account-data-exporter"), filepath.Join(settings, title, "settings.json"), t.say)
	if err := t.open(); err != nil {
		show("The program cannot start: "+err.Error(), true)
		return
	}
	t.notify(0)
	if startsWithWindows() {
		setStartWithWindows(true) // The player possibly moved the program.
	}
	ctx, stop := context.WithCancel(context.Background())
	defer stop()
	go t.up.Run(ctx, t.wake)
	if !t.up.Linked() {
		go show("Welcome. To link this PC:\n\n1. In Discord, type /register and copy the text that starts with OSRS1-\n2. Click the icon next to the clock (it can be behind the small arrow)\n3. Click \"Link with the text I copied in Discord\"", false)
	}
	loop()
}
