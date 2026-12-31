// The uploader sends the files of the RuneLite plugin "Account Data Exporter" to the OSRS Assistant.
// It only reads those files. This file works on each system; main_windows.go is the tray icon.
package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

const (
	title       = "OSRS Assistant"
	checkEvery  = time.Minute
	betweenSend = 11 * time.Second // the server accepts one upload in 10 seconds
	longestWait = 15 * time.Minute
	refusedWait = time.Hour
)

// The server never gets these. exportDirectory has the Windows user name. The others say what the
// player does at this moment: that is private, and the assistant does not need it.
var removed = []string{"exportDirectory", "fps", "animation", "world", "gameState", "location", "status", "combat", "effects"}

// The plugin changes these with each export, also if nothing happened to the account.
var ignored = map[string]bool{"timestamp": true, "timestampIso": true, "lastSeenTimestamp": true, "fromCache": true, "loaded": true, "boostedLevel": true}

// Settings are in a file of the Windows user. Sent holds the content that the server has, for each file.
type Settings struct {
	Address     string            `json:"address"`
	Fingerprint string            `json:"fingerprint"`
	Token       string            `json:"token"`
	Sent        map[string]string `json:"sent"`
	LastName    string            `json:"last_name"` // the last account that the server received
	LastTime    time.Time         `json:"last_time"`
}

type link struct {
	Address     string `json:"a"`
	Fingerprint string `json:"f"`
	Code        string `json:"c"`
}

// serverError is an answer of the server with a text for the player.
type serverError struct {
	status int
	text   string
}

func (e *serverError) Error() string { return e.text }

func parseLink(text string) (link, error) {
	var result link
	packed, found := strings.CutPrefix(strings.Trim(strings.TrimSpace(text), "`"), "OSRS1-")
	if !found {
		return result, errors.New("the clipboard has no link text. In Discord, type /register, copy the text that starts with OSRS1- and try again")
	}
	data, err := base64.RawURLEncoding.DecodeString(packed)
	if err == nil {
		err = json.Unmarshal(data, &result)
	}
	if raw, hexErr := hex.DecodeString(result.Fingerprint); err != nil || hexErr != nil || len(raw) != 32 || result.Address == "" || result.Code == "" {
		return result, errors.New("the link text is not complete. Copy all of it")
	}
	return result, nil
}

// lookupPort finds the public port of a tunnel. playit.gg writes it in the DNS entry that Minecraft uses,
// also for a tunnel that is not for Minecraft.
func lookupPort(ctx context.Context, name string) (string, error) {
	_, found, err := net.DefaultResolver.LookupSRV(ctx, "minecraft", "tcp", name)
	if err != nil {
		return "", err
	}
	if len(found) == 0 || found[0].Port == 0 {
		return "", errors.New("the entry has no port")
	}
	return net.JoinHostPort(strings.TrimSuffix(found[0].Target, "."), fmt.Sprint(found[0].Port)), nil
}

// newClient trusts only the server with this certificate, whatever its address is.
func newClient(fingerprint string) *http.Client {
	return &http.Client{
		Timeout: 30 * time.Second,
		Transport: &http.Transport{
			Proxy: http.ProxyFromEnvironment,
			TLSClientConfig: &tls.Config{
				MinVersion:         tls.VersionTLS13,
				InsecureSkipVerify: true, // VerifyConnection below is stricter than the normal check.
				VerifyConnection: func(state tls.ConnectionState) error {
					sum := sha256.Sum256(state.PeerCertificates[0].Raw)
					if hex.EncodeToString(sum[:]) != fingerprint {
						return errors.New("this is not the server from the link text")
					}
					return nil
				},
			},
		},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
}

func call(ctx context.Context, client *http.Client, method, address, path, token string, body []byte, answer any) error {
	request, err := http.NewRequestWithContext(ctx, method, "https://"+address+path, bytes.NewReader(body))
	if err != nil {
		return errors.New("the address in the link text is not correct")
	}
	if token != "" {
		request.Header.Set("Authorization", "Bearer "+token)
	}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	data, err := io.ReadAll(io.LimitReader(response.Body, 64*1024))
	if err != nil {
		return err
	}
	if response.StatusCode != http.StatusOK {
		var problem struct {
			Error string `json:"error"`
		}
		_ = json.Unmarshal(data, &problem)
		if problem.Error == "" {
			problem.Error = fmt.Sprintf("the server answered with code %d", response.StatusCode)
		}
		return &serverError{response.StatusCode, problem.Error}
	}
	if answer == nil {
		return nil
	}
	return json.Unmarshal(data, answer)
}

// Uploader does the work. Say gets one line of status text for the player.
type Uploader struct {
	Folder string // the folder of the plugin
	File   string // the settings of the uploader
	Say    func(string)

	mutex    sync.Mutex
	settings Settings
	client   *http.Client
	paused   map[string]time.Time
	found    string // address with port, from the last lookup
	sleep    func(context.Context, time.Duration)
	lookup   func(context.Context, string) (string, error)
}

func NewUploader(folder, file string, say func(string)) *Uploader {
	u := &Uploader{Folder: folder, File: file, Say: say, paused: map[string]time.Time{}, sleep: sleep, lookup: lookupPort}
	if data, err := os.ReadFile(file); err == nil && json.Unmarshal(data, &u.settings) == nil {
		u.client = newClient(u.settings.Fingerprint)
	}
	if u.settings.Sent == nil {
		u.settings.Sent = map[string]string{}
	}
	return u
}

func sleep(ctx context.Context, wait time.Duration) {
	select {
	case <-ctx.Done():
	case <-time.After(wait):
	}
}

func (u *Uploader) Linked() bool {
	u.mutex.Lock()
	defer u.mutex.Unlock()
	return u.settings.Token != ""
}

// server gives the address with the port. If the address has none, it asks DNS and keeps the result
// until the server does not answer. Thus a new port of the tunnel needs no new link.
func (u *Uploader) server(ctx context.Context, address string) (string, error) {
	if strings.Contains(address, ":") {
		return address, nil
	}
	u.mutex.Lock()
	found := u.found
	u.mutex.Unlock()
	if found != "" {
		return found, nil
	}
	ctx, stop := context.WithTimeout(ctx, 15*time.Second)
	defer stop()
	found, err := u.lookup(ctx, address)
	if err != nil {
		return "", fmt.Errorf("cannot find the port of %s: %s", address, short(err))
	}
	u.setFound(found)
	return found, nil
}

func (u *Uploader) setFound(address string) {
	u.mutex.Lock()
	u.found = address
	u.mutex.Unlock()
}

func (u *Uploader) save() error {
	data, err := json.MarshalIndent(u.settings, "", "  ")
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(u.File), 0o700); err != nil {
		return err
	}
	if err := os.WriteFile(u.File+".new", data, 0o600); err != nil {
		return err
	}
	return os.Rename(u.File+".new", u.File)
}

// Link uses the text from Discord. It sends only the account that was played last. Other accounts
// on this PC follow when somebody plays them.
func (u *Uploader) Link(ctx context.Context, text string) error {
	parts, err := parseLink(text)
	if err != nil {
		return err
	}
	u.setFound("")
	server, err := u.server(ctx, parts.Address)
	if err != nil {
		return err
	}
	client := newClient(parts.Fingerprint)
	body, _ := json.Marshal(map[string]string{"code": parts.Code})
	var answer struct {
		Token string `json:"token"`
	}
	if err := call(ctx, client, http.MethodPost, server, "/v1/pair", "", body, &answer); err != nil {
		var refused *serverError
		if errors.As(err, &refused) {
			return err
		}
		return fmt.Errorf("the server does not answer. Is it online? (%s)", short(err))
	}
	if answer.Token == "" {
		return errors.New("the server gave no usable answer")
	}
	u.mutex.Lock()
	defer u.mutex.Unlock()
	u.settings = Settings{Address: parts.Address, Fingerprint: parts.Fingerprint, Token: answer.Token, Sent: map[string]string{}}
	u.client = client
	u.paused = map[string]time.Time{}
	for i, name := range u.files() {
		if i > 0 {
			if _, hash, err := readAccount(filepath.Join(u.Folder, name)); err == nil {
				u.settings.Sent[name] = hash
			}
		}
	}
	return u.save()
}

// files gives the account files, the newest first. latest.json is a copy that changes between accounts.
func (u *Uploader) files() []string {
	entries, err := os.ReadDir(u.Folder)
	if err != nil {
		return nil
	}
	times := map[string]time.Time{}
	var names []string
	for _, entry := range entries {
		name := entry.Name()
		if !entry.Type().IsRegular() || !strings.EqualFold(filepath.Ext(name), ".json") || strings.EqualFold(name, "latest.json") {
			continue
		}
		if info, err := entry.Info(); err == nil {
			names = append(names, name)
			times[name] = info.ModTime()
		}
	}
	sort.SliceStable(names, func(a, b int) bool { return times[names[a]].After(times[names[b]]) })
	return names
}

// readAccount gives the data to send, and a hash that changes only if the account changed.
func readAccount(path string) (packed []byte, hash string, err error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, "", err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber() // Keep each number exactly as it is.
	var data map[string]any
	if err := decoder.Decode(&data); err != nil {
		return nil, "", err // The plugin writes at this moment. The next check reads it again.
	}
	for _, name := range removed {
		delete(data, name)
	}
	full, err := json.Marshal(data)
	if err != nil {
		return nil, "", err
	}
	// The time of the bank changes only when the player opens it. The assistant tells how old it is.
	bank, _ := data["bank"].(map[string]any)
	seen := bank["lastSeenTimestamp"]
	withoutIgnored(data)
	compare, err := json.Marshal([]any{data, seen})
	if err != nil {
		return nil, "", err
	}
	var buffer bytes.Buffer
	writer := gzip.NewWriter(&buffer)
	if _, err := writer.Write(full); err != nil {
		return nil, "", err
	}
	if err := writer.Close(); err != nil {
		return nil, "", err
	}
	sum := sha256.Sum256(compare)
	return buffer.Bytes(), hex.EncodeToString(sum[:]), nil
}

func withoutIgnored(value any) {
	switch value := value.(type) {
	case map[string]any:
		for name, part := range value {
			if ignored[name] {
				delete(value, name)
			} else {
				withoutIgnored(part)
			}
		}
	case []any:
		for _, part := range value {
			withoutIgnored(part)
		}
	}
}

// Check sends each account that changed. Without a change it sends nothing at all, so the server
// does not know when this PC is online. An error means: the server cannot be reached now.
func (u *Uploader) Check(ctx context.Context) error {
	u.mutex.Lock()
	settings, client := u.settings, u.client
	u.mutex.Unlock()
	if settings.Token == "" {
		u.Say("Not linked. Type /register in Discord")
		return nil
	}
	names := u.files()
	if len(names) == 0 {
		u.Say("No data from the plugin yet. Install Account Data Exporter in RuneLite and log in")
	}
	sent, problem := 0, ""
	for _, name := range names {
		u.mutex.Lock()
		old, pause := u.settings.Sent[name], u.paused[name]
		u.mutex.Unlock()
		packed, hash, err := readAccount(filepath.Join(u.Folder, name))
		if err != nil || hash == old || time.Now().Before(pause) {
			continue
		}
		if sent > 0 {
			u.sleep(ctx, betweenSend)
		}
		sent++
		server, err := u.server(ctx, settings.Address)
		if err != nil {
			return err
		}
		err = call(ctx, client, http.MethodPost, server, "/v1/snapshot", settings.Token, packed, nil)
		var refused *serverError
		if errors.As(err, &refused) && refused.status != http.StatusUnauthorized && refused.status != http.StatusTooManyRequests && refused.status < 500 {
			// The same data gets the same answer. Do not ask each minute.
			problem = refused.text
			u.mutex.Lock()
			u.paused[name] = time.Now().Add(refusedWait)
			u.mutex.Unlock()
			continue
		}
		if err != nil {
			return u.failed(settings.Token, err)
		}
		u.mutex.Lock()
		if u.settings.Token == settings.Token {
			u.settings.Sent[name] = hash
			u.settings.LastName = strings.TrimSuffix(name, filepath.Ext(name))
			u.settings.LastTime = time.Now()
			err = u.save()
		}
		u.mutex.Unlock()
		if err != nil {
			problem = "Cannot write the settings file"
		}
		u.Say(u.lastSent(time.Now()))
	}
	if sent == 0 && len(names) > 0 {
		now := time.Now()
		u.Say(u.lastSent(now) + "\nNo change, checked " + now.Format("15:04"))
	}
	if problem != "" {
		u.Say(problem)
	}
	return nil
}

// lastSent says what the server received last, also after a new start of the program.
func (u *Uploader) lastSent(now time.Time) string {
	u.mutex.Lock()
	defer u.mutex.Unlock()
	if u.settings.LastName == "" {
		return "Linked. Nothing sent yet"
	}
	when, form := u.settings.LastTime.In(now.Location()), "15:04"
	if when.Format(time.DateOnly) != now.Format(time.DateOnly) {
		form = "2 Jan 15:04"
	}
	return "Last sent: " + u.settings.LastName + ", " + when.Format(form)
}

// failed forgets the link if the server does not know this PC any more, for example after /account unlink.
func (u *Uploader) failed(token string, err error) error {
	var refused *serverError
	if !errors.As(err, &refused) {
		u.setFound("") // The tunnel possibly has a new port.
		return fmt.Errorf("no contact with the server (%s)", short(err))
	}
	if refused.status == http.StatusUnauthorized {
		u.mutex.Lock()
		defer u.mutex.Unlock()
		if u.settings.Token == token {
			u.settings.Token = ""
			_ = u.save()
		}
		u.Say("Not linked any more. Type /register in Discord")
		return nil
	}
	return err
}

// Run checks each minute. If the server is offline, the time between two tries becomes longer.
func (u *Uploader) Run(ctx context.Context, wake <-chan struct{}) {
	wait := checkEvery
	for ctx.Err() == nil {
		if err := u.Check(ctx); err != nil {
			u.Say(u.lastSent(time.Now()) + "\nOffline: " + err.Error())
			wait = min(wait*2, longestWait)
		} else {
			wait = checkEvery
		}
		select {
		case <-ctx.Done():
		case <-wake:
			wait = checkEvery
		case <-time.After(wait):
		}
	}
}

// short removes the address from an error text.
func short(err error) string {
	for next := errors.Unwrap(err); next != nil; next = errors.Unwrap(err) {
		err = next
	}
	return err.Error()
}
