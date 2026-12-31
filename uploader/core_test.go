package main

import (
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type server struct {
	*httptest.Server
	snapshots []map[string]any
	requests  int
	code      int // answer for snapshots
}

func start(t *testing.T) *server {
	s := &server{code: 200}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/pair", func(w http.ResponseWriter, r *http.Request) {
		io.WriteString(w, `{"token":"secret"}`)
	})
	mux.HandleFunc("POST /v1/snapshot", func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer secret" {
			t.Error("no token")
		}
		if s.code != 200 {
			w.WriteHeader(s.code)
			io.WriteString(w, `{"error":"refused text"}`)
		}
		reader, err := gzip.NewReader(r.Body)
		if err != nil {
			t.Error(err)
			return
		}
		var data map[string]any
		json.NewDecoder(reader).Decode(&data)
		s.snapshots = append(s.snapshots, data)
		if s.code == 200 {
			io.WriteString(w, `{}`)
		}
	})
	s.Server = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		s.requests++
		mux.ServeHTTP(w, r)
	}))
	t.Cleanup(s.Close)
	return s
}

func (s *server) text(fingerprint string) string {
	if fingerprint == "" {
		sum := sha256.Sum256(s.Certificate().Raw)
		fingerprint = hex.EncodeToString(sum[:])
	}
	data, _ := json.Marshal(link{strings.TrimPrefix(s.URL, "https://"), fingerprint, "code"})
	return "OSRS1-" + base64.RawURLEncoding.EncodeToString(data)
}

type setup struct {
	*Uploader
	last string
}

func uploader(t *testing.T) *setup {
	folder := t.TempDir()
	s := &setup{}
	s.Uploader = NewUploader(folder, filepath.Join(t.TempDir(), "a", "settings.json"), func(text string) { s.last = text })
	s.sleep = func(context.Context, time.Duration) {}
	return s
}

func (s *setup) write(t *testing.T, name, content string, age time.Duration) {
	path := filepath.Join(s.Folder, name)
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
	when := time.Now().Add(-age)
	os.Chtimes(path, when, when)
}

func check(t *testing.T, u *setup) {
	t.Helper()
	if err := u.Check(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestSendsOnlyRealChanges(t *testing.T) {
	s, u := start(t), uploader(t)
	account := `{"rsn":"A","timestamp":%,"fps":50,"animation":{"x":1},"exportDirectory":"C:\\Users\\me","totalXp":4611686018427387905}`
	u.write(t, "A.json", strings.Replace(account, "%", "1", 1), time.Hour)
	u.write(t, "Old alt.json", `{"rsn":"Old alt"}`, 48*time.Hour)
	u.write(t, "latest.json", `{"rsn":"latest"}`, 0)
	before, _ := os.ReadFile(filepath.Join(u.Folder, "A.json"))
	if err := u.Link(context.Background(), " `"+s.text("")+"`\r\n"); err != nil {
		t.Fatal(err)
	}
	check(t, u)
	if len(s.snapshots) != 1 || s.snapshots[0]["rsn"] != "A" {
		t.Fatal("only the account that was played last must be sent", s.snapshots)
	}
	for _, name := range removed {
		if _, found := s.snapshots[0][name]; found {
			t.Error(name, "was sent")
		}
	}
	u.write(t, "A.json", strings.Replace(account, "%", "2", 1), 0)
	check(t, u)
	if len(s.snapshots) != 1 || s.requests != 2 {
		t.Fatal("only the time changed: the server must get nothing at all", len(s.snapshots), s.requests)
	}
	u.write(t, "A.json", strings.Replace(account, "905", "906", 1), 0)
	u.write(t, "A.json", strings.Replace(strings.Replace(account, "905", "906", 1), "%", "3", 1), 0)
	u.write(t, "Old alt.json", `{"rsn":"Old alt","totalXp":1}`, 0)
	check(t, u)
	if len(s.snapshots) != 3 {
		t.Fatal("both changed accounts must be sent, also after a small change of a large number", len(s.snapshots))
	}
	again := NewUploader(u.Folder, u.File, u.Say)
	again.Check(context.Background())
	if len(s.snapshots) != 3 || !again.Linked() {
		t.Fatal("a new start must not send again")
	}
	if len(before) == 0 {
		t.Fatal()
	}
	entries, _ := os.ReadDir(u.Folder)
	if len(entries) != 3 {
		t.Fatal("the uploader wrote in the folder of the plugin")
	}
}

func TestRefusesADifferentServer(t *testing.T) {
	s, u := start(t), uploader(t)
	if err := u.Link(context.Background(), s.text(strings.Repeat("ab", 32))); err == nil || u.Linked() {
		t.Fatal("linked to a server with a different certificate", err)
	}
}

func TestLinkTextProblems(t *testing.T) {
	u := uploader(t)
	for _, text := range []string{"", "hello", "OSRS1-", "OSRS1-abc", "OSRS1-e30"} {
		if err := u.Link(context.Background(), text); err == nil {
			t.Error("accepted", text)
		}
	}
}

func TestAHalfWrittenFileWaits(t *testing.T) {
	s, u := start(t), uploader(t)
	u.write(t, "A.json", `{"rsn":"A"`, 0)
	if err := u.Link(context.Background(), s.text("")); err != nil {
		t.Fatal(err)
	}
	check(t, u)
	u.write(t, "A.json", `{"rsn":"A"}`, 0)
	check(t, u)
	if len(s.snapshots) != 1 {
		t.Fatal(len(s.snapshots))
	}
}

func TestServerAnswers(t *testing.T) {
	s, u := start(t), uploader(t)
	u.write(t, "A.json", `{"rsn":"A"}`, 0)
	if err := u.Link(context.Background(), s.text("")); err != nil {
		t.Fatal(err)
	}
	s.code = 500
	if u.Check(context.Background()) == nil {
		t.Fatal("a server problem must cause a longer wait")
	}
	s.code = 409
	check(t, u)
	check(t, u)
	if len(s.snapshots) != 2 {
		t.Fatal("refused data was sent again at once", len(s.snapshots))
	}
	s.code = 401
	u.paused = map[string]time.Time{}
	check(t, u)
	if u.Linked() || !strings.HasPrefix(u.last, "Not linked any more") {
		t.Fatal("still linked", u.last)
	}
	s.Close()
	u.settings.Token = "secret"
	if err := u.Check(context.Background()); err == nil || strings.Contains(err.Error(), "127.0.0.1") && strings.Contains(err.Error(), "https") {
		t.Fatal("offline", err)
	}
}

func TestFindsThePort(t *testing.T) {
	s, u := start(t), uploader(t)
	u.write(t, "A.json", `{"rsn":"A"}`, 0)
	real := strings.TrimPrefix(s.URL, "https://")
	answer, asked := "", 0
	u.lookup = func(_ context.Context, name string) (string, error) {
		asked++
		if name != "name.example.com" {
			t.Error(name)
		}
		if answer == "" {
			return "", errors.New("no such host")
		}
		return answer, nil
	}
	sum := sha256.Sum256(s.Certificate().Raw)
	data, _ := json.Marshal(link{"name.example.com", hex.EncodeToString(sum[:]), "code"})
	text := "OSRS1-" + base64.RawURLEncoding.EncodeToString(data)
	if err := u.Link(context.Background(), text); err == nil || !strings.Contains(err.Error(), "port of name.example.com") {
		t.Fatal(err)
	}
	answer = real
	if err := u.Link(context.Background(), text); err != nil {
		t.Fatal(err)
	}
	check(t, u)
	check(t, u)
	if asked != 2 || len(s.snapshots) != 1 {
		t.Fatal("one lookup is sufficient while the server answers", asked, len(s.snapshots))
	}
	// The tunnel gets a new port.
	u.found = "127.0.0.1:1"
	u.write(t, "A.json", `{"rsn":"A","totalXp":1}`, 0)
	if u.Check(context.Background()) == nil {
		t.Fatal("no server there")
	}
	check(t, u)
	if asked != 3 {
		t.Fatal("did not look for the new port", asked)
	}
}

func TestShowsTheLastExport(t *testing.T) {
	s, u := start(t), uploader(t)
	if err := u.Link(context.Background(), s.text("")); err != nil {
		t.Fatal(err)
	}
	if text := u.lastSent(time.Now()); text != "Linked. Nothing sent yet" {
		t.Error(text)
	}
	u.write(t, "Tester One.json", `{"rsn":"Tester One"}`, 0)
	check(t, u)
	if !strings.HasPrefix(u.last, "Last sent: Tester One, ") || strings.Contains(u.last, "No change") {
		t.Error(u.last)
	}
	again := NewUploader(u.Folder, u.File, u.Say)
	again.settings.LastTime = time.Date(2026, 12, 31, 16, 5, 0, 0, time.Local)
	again.Check(context.Background())
	if !strings.HasPrefix(u.last, "Last sent: Tester One, ") || !strings.Contains(u.last, "\nNo change, checked ") {
		t.Error("a new start must know the last export", u.last)
	}
	if text := again.lastSent(time.Date(2026, 12, 31, 20, 0, 0, 0, time.Local)); text != "Last sent: Tester One, 16:05" {
		t.Error(text)
	}
	if text := again.lastSent(time.Date(2027, 1, 2, 9, 0, 0, 0, time.Local)); text != "Last sent: Tester One, 31 Dec 16:05" {
		t.Error(text)
	}
	if longest := len(title) + 1 + len("Last sent: Twelve Chars, 31 Dec 16:05\nNo change, checked 16:05"); longest > 127 {
		t.Error("too long for the text of a Windows icon", longest)
	}
}

// The real sample file: normal play without progress must not be a change.
func TestWhatIsAChange(t *testing.T) {
	raw, err := os.ReadFile("../tests/samples/account-example.json")
	if err != nil {
		t.Fatal(err)
	}
	hash := func(change func(map[string]any)) string {
		var data map[string]any
		if err := json.Unmarshal(raw, &data); err != nil {
			t.Fatal(err)
		}
		change(data)
		content, _ := json.Marshal(data)
		path := filepath.Join(t.TempDir(), "a.json")
		os.WriteFile(path, content, 0o600)
		_, result, err := readAccount(path)
		if err != nil {
			t.Fatal(err)
		}
		return result
	}
	part := func(data map[string]any, names ...string) map[string]any {
		for _, name := range names {
			data = data[name].(map[string]any)
		}
		return data
	}
	same := hash(func(map[string]any) {})
	for name, change := range map[string]func(map[string]any){
		"walk": func(d map[string]any) { part(d, "location")["worldX"] = 1 },
		"new time": func(d map[string]any) {
			d["timestamp"] = 1
			part(d, "inventory")["lastSeenTimestamp"] = 1
			part(d, "equipment")["lastSeenTimestamp"] = 1
		},
		"health":     func(d map[string]any) { part(d, "skills", "Hitpoints")["boostedLevel"] = 1 },
		"run energy": func(d map[string]any) { part(d, "status")["runEnergyPercent"] = 1 },
		"fight":      func(d map[string]any) { part(d, "combat")["durationMs"] = 1 },
		"hop and leave": func(d map[string]any) {
			d["world"] = 1
			d["gameState"] = "LOGIN_SCREEN"
			part(d, "inventory")["fromCache"] = true
		},
	} {
		if hash(change) != same {
			t.Error("this must not be a change:", name)
		}
	}
	for name, change := range map[string]func(map[string]any){
		"XP":        func(d map[string]any) { part(d, "skills", "Attack")["xp"] = 1 },
		"quest":     func(d map[string]any) { part(d, "quests")["finished"] = 1 },
		"item":      func(d map[string]any) { part(d, "inventory")["items"].([]any)[0].(map[string]any)["quantity"] = 7 },
		"bank open": func(d map[string]any) { part(d, "bank")["lastSeenTimestamp"] = 1 },
	} {
		if hash(change) == same {
			t.Error("this must be a change:", name)
		}
	}
}

// Asks real DNS, to prove that the lookup works on Windows. No internet: skip.
func TestRealLookup(t *testing.T) {
	if _, err := net.LookupHost("example.com"); err != nil {
		t.Skip("no DNS here")
	}
	_, found, err := net.DefaultResolver.LookupSRV(context.Background(), "xmpp-server", "tcp", "jabber.org")
	if err != nil || len(found) == 0 || found[0].Port == 0 {
		t.Skip("the example entry is gone:", err)
	}
	t.Log("found port", found[0].Port)
}
