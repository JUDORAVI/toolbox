"""Shared scaffolding for the 12 SRE repos. Projects are defined in gen.py."""
import os
import pathlib
import shutil

BASE = pathlib.Path(os.environ.get("SRE_REPOS_DIR", str(pathlib.Path.home() / "projects" / "platform-repos")))

GO_MOD = r'''module __MODULE__

go 1.22
'''

MAIN_GO = r'''package main

import (
	"context"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"__MODULE__/internal/app"
)

func main() {
	addr := flag.String("addr", env("ADDR", ":8080"), "listen address")
	health := flag.Bool("health", false, "run a local health check and exit")
	flag.Parse()

	if *health {
		os.Exit(checkHealth(*addr))
	}

	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo})))
	store := app.NewStore(app.Seed())
	server, err := app.NewServer(store)
	if err != nil {
		slog.Error("server init failed", "err", err)
		os.Exit(1)
	}

	httpServer := &http.Server{
		Addr:              *addr,
		Handler:           server.Routes(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	go func() {
		slog.Info("listening", "addr", *addr, "project", app.ProjectSlug)
		if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			slog.Error("http server failed", "err", err)
			os.Exit(1)
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.SIGTERM)
	<-stop

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = httpServer.Shutdown(ctx)
	slog.Info("shutdown complete")
}

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func checkHealth(addr string) int {
	base := "http://" + addr
	if strings.HasPrefix(addr, ":") {
		base = "http://127.0.0.1" + addr
	}
	client := &http.Client{Timeout: 2 * time.Second}
	resp, err := client.Get(base + "/api/health")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		fmt.Fprintln(os.Stderr, "unhealthy status", resp.StatusCode)
		return 1
	}
	return 0
}
'''

APP_GO = r'''package app

import (
	"encoding/json"
	"fmt"
	"math"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Action is a domain transition exposed by the UI and API.
type Action struct {
	Key   string
	Label string
}

// Item is the generic record rendered by the dashboard. Each project's
// domain.go gives it meaning through Evaluate, Act and Summary.
type Item struct {
	ID        string         `json:"id"`
	Name      string         `json:"name"`
	Owner     string         `json:"owner"`
	Status    string         `json:"status"`
	Score     float64        `json:"score"`
	Fields    map[string]any `json:"fields"`
	CreatedAt time.Time      `json:"createdAt"`
	UpdatedAt time.Time      `json:"updatedAt"`
}

type Event struct {
	At      time.Time `json:"at"`
	Kind    string    `json:"kind"`
	Message string    `json:"message"`
}

type Store struct {
	mu       sync.RWMutex
	items    map[string]*Item
	order    []string
	events   []Event
	seq      atomic.Int64
	requests atomic.Int64
	actions  atomic.Int64
	created  atomic.Int64
}

func NewStore(seed []Item) *Store {
	s := &Store{items: make(map[string]*Item)}
	now := time.Now().UTC()
	for i := range seed {
		it := seed[i]
		if it.Fields == nil {
			it.Fields = map[string]any{}
		}
		if it.ID == "" {
			it.ID = s.nextID()
		}
		if it.CreatedAt.IsZero() {
			it.CreatedAt = now
		}
		it.UpdatedAt = now
		_ = Evaluate(&it)
		s.items[it.ID] = &it
		s.order = append(s.order, it.ID)
	}
	s.addEvent("boot", fmt.Sprintf("service started with %d %s records", len(seed), ResourceName))
	return s
}

func (s *Store) nextID() string {
	return fmt.Sprintf("%s-%d", ProjectSlug, s.seq.Add(1))
}

func (s *Store) List() []Item {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]Item, 0, len(s.order))
	for _, id := range s.order {
		if it, ok := s.items[id]; ok {
			out = append(out, *it)
		}
	}
	sort.SliceStable(out, func(i, j int) bool {
		return out[i].CreatedAt.Before(out[j].CreatedAt)
	})
	return out
}

func (s *Store) Get(id string) (Item, bool) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	it, ok := s.items[id]
	if !ok {
		return Item{}, false
	}
	return *it, true
}

func (s *Store) Create(it Item) (Item, error) {
	if strings.TrimSpace(it.Name) == "" {
		return Item{}, fmt.Errorf("name is required")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if it.Fields == nil {
		it.Fields = map[string]any{}
	}
	if it.ID == "" {
		it.ID = s.nextID()
	}
	now := time.Now().UTC()
	it.CreatedAt, it.UpdatedAt = now, now
	Defaults(&it)
	if err := Evaluate(&it); err != nil {
		return Item{}, err
	}
	s.items[it.ID] = &it
	s.order = append(s.order, it.ID)
	s.created.Add(1)
	s.addEventLocked("created", it.Name+" added")
	return it, nil
}

func (s *Store) Delete(id string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.items[id]; !ok {
		return false
	}
	delete(s.items, id)
	for i, v := range s.order {
		if v == id {
			s.order = append(s.order[:i], s.order[i+1:]...)
			break
		}
	}
	s.addEventLocked("deleted", id+" removed")
	return true
}

func (s *Store) Apply(id, action string) (Item, string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	it, ok := s.items[id]
	if !ok {
		return Item{}, "", fmt.Errorf("item not found")
	}
	if err := Evaluate(it); err != nil {
		return Item{}, "", err
	}
	msg, err := Act(it, action)
	if err != nil {
		return Item{}, "", err
	}
	it.UpdatedAt = time.Now().UTC()
	if err := Evaluate(it); err != nil {
		return Item{}, "", err
	}
	s.actions.Add(1)
	s.addEventLocked("action", fmt.Sprintf("%s: %s (%s)", it.Name, action, msg))
	return *it, msg, nil
}

func (s *Store) Simulate() (Item, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.order) == 0 {
		return Item{}, fmt.Errorf("no items to simulate")
	}
	id := s.order[len(s.order)-1]
	it := s.items[id]
	Simulate(it)
	it.UpdatedAt = time.Now().UTC()
	if err := Evaluate(it); err != nil {
		return Item{}, err
	}
	s.addEventLocked("simulate", it.Name+" simulated -> "+it.Status)
	return *it, nil
}

func (s *Store) Summary() map[string]any {
	return Summary(s.List())
}

func (s *Store) Events() []Event {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]Event, len(s.events))
	copy(out, s.events)
	return out
}

func (s *Store) addEvent(kind, msg string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.addEventLocked(kind, msg)
}

func (s *Store) addEventLocked(kind, msg string) {
	s.events = append(s.events, Event{At: time.Now().UTC(), Kind: kind, Message: msg})
	if len(s.events) > 200 {
		s.events = s.events[len(s.events)-200:]
	}
}

func (s *Store) Metrics() string {
	items := s.List()
	return fmt.Sprintf(`# HELP app_items Number of tracked records.
# TYPE app_items gauge
app_items %d
# HELP app_actions_total Domain actions executed.
# TYPE app_actions_total counter
app_actions_total %d
# HELP app_created_total Records created.
# TYPE app_created_total counter
app_created_total %d
# HELP app_requests_total HTTP requests served.
# TYPE app_requests_total counter
app_requests_total %d
`, len(items), s.actions.Load(), s.created.Load(), s.requests.Load())
}

// ---- typed field helpers -------------------------------------------------

func Num(it *Item, key string) float64 {
	v, ok := it.Fields[key]
	if !ok {
		return 0
	}
	switch n := v.(type) {
	case float64:
		return n
	case float32:
		return float64(n)
	case int:
		return float64(n)
	case int64:
		return float64(n)
	case json.Number:
		f, _ := n.Float64()
		return f
	case string:
		f, _ := strconv.ParseFloat(n, 64)
		return f
	}
	return 0
}

func Str(it *Item, key string) string {
	v, ok := it.Fields[key]
	if !ok {
		return ""
	}
	if s, ok := v.(string); ok {
		return s
	}
	return fmt.Sprint(v)
}

func SetNum(it *Item, key string, v float64) {
	if it.Fields == nil {
		it.Fields = map[string]any{}
	}
	it.Fields[key] = v
}

func SetStr(it *Item, key, v string) {
	if it.Fields == nil {
		it.Fields = map[string]any{}
	}
	it.Fields[key] = v
}

func Round(v float64, places int) float64 {
	p := math.Pow(10, float64(places))
	return math.Round(v*p) / p
}

func Clamp(v, lo, hi float64) float64 {
	if v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}

func CloneItem(it Item) Item {
	cp := it
	cp.Fields = make(map[string]any, len(it.Fields))
	for k, v := range it.Fields {
		cp.Fields[k] = v
	}
	return cp
}
'''

SERVER_GO = r'''package app

import (
	"encoding/json"
	"fmt"
	"html/template"
	"io/fs"
	"log/slog"
	"net/http"
	"sort"
	"strings"
	"time"
)

type KV struct {
	Key   string
	Value any
}

type PageData struct {
	Title       string
	Tagline     string
	Description string
	Resource    string
	Items       []Item
	Summary     map[string]any
	Actions     []Action
	Started     time.Time
}

type Server struct {
	store *Store
	tmpl  *template.Template
}

func NewServer(store *Store) (*Server, error) {
	funcs := template.FuncMap{
		"sortedKeys": func(m map[string]any) []string {
			keys := make([]string, 0, len(m))
			for k := range m {
				keys = append(keys, k)
			}
			sort.Strings(keys)
			return keys
		},
		"clock": func(t time.Time) string {
			if t.IsZero() {
				return "-"
			}
			return t.Format("15:04:05")
		},
		"pairs": func(m map[string]any) []KV {
			keys := make([]string, 0, len(m))
			for k := range m {
				keys = append(keys, k)
			}
			sort.Strings(keys)
			out := make([]KV, 0, len(keys))
			for _, k := range keys {
				out = append(out, KV{Key: k, Value: m[k]})
			}
			return out
		},
		"statusClass": func(s string) string {
			x := strings.ToLower(strings.ReplaceAll(strings.ReplaceAll(s, "_", "-"), " ", "-"))
			ok := []string{"healthy", "operational", "up", "optimal", "allow", "approved", "balanced", "in-sync", "completed", "healed", "resolved", "promote", "promoted", "sync"}
			warn := []string{"risk", "watch", "degraded", "hold", "review", "drift", "rightsize", "running", "investigating", "mitigated", "maintenance"}
			for _, k := range ok {
				if strings.Contains(x, k) {
					return "ok"
				}
			}
			for _, k := range warn {
				if strings.Contains(x, k) {
					return "warn"
				}
			}
			return "bad"
		},
	}
	tmpl, err := template.New("index.html").Funcs(funcs).ParseFS(WebFS, "web/templates/index.html")
	if err != nil {
		return nil, err
	}
	return &Server{store: store, tmpl: tmpl}, nil
}

func (s *Server) pageData() PageData {
	return PageData{
		Title:       ProjectName,
		Tagline:     ProjectTagline,
		Description: ProjectDescription,
		Resource:    ResourceName,
		Items:       s.store.List(),
		Summary:     s.store.Summary(),
		Actions:     Actions,
		Started:     time.Now().UTC(),
	}
}

func (s *Server) Routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /", s.index)
	mux.HandleFunc("GET /partials/items", s.itemsPartial)
	static, _ := fs.Sub(WebFS, "web/static")
	mux.Handle("GET /static/", http.StripPrefix("/static/", http.FileServer(http.FS(static))))
	mux.HandleFunc("GET /api/health", s.health)
	mux.HandleFunc("GET /api/ready", s.health)
	mux.HandleFunc("GET /api/items", s.listItems)
	mux.HandleFunc("POST /api/items", s.createItem)
	mux.HandleFunc("GET /api/items/{id}", s.getItem)
	mux.HandleFunc("DELETE /api/items/{id}", s.deleteItem)
	mux.HandleFunc("POST /api/items/{id}/action", s.applyAction)
	mux.HandleFunc("GET /api/summary", s.summary)
	mux.HandleFunc("POST /api/simulate", s.simulate)
	mux.HandleFunc("GET /api/events", s.eventStream)
	mux.HandleFunc("GET /metrics", s.metrics)
	return s.withMiddleware(mux)
}

func (s *Server) withMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		s.store.requests.Add(1)
		start := time.Now()
		w.Header().Set("X-Content-Type-Options", "nosniff")
		defer func() {
			if rec := recover(); rec != nil {
				slog.Error("panic recovered", "err", rec, "path", r.URL.Path)
				http.Error(w, "internal server error", http.StatusInternalServerError)
			}
		}()
		defer func() {
			slog.Info("request", "method", r.Method, "path", r.URL.Path, "duration_ms", time.Since(start).Milliseconds())
		}()
		next.ServeHTTP(w, r)
	})
}

func (s *Server) index(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path != "/" {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	if err := s.tmpl.ExecuteTemplate(w, "index.html", s.pageData()); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
	}
}

func (s *Server) itemsPartial(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	if err := s.tmpl.ExecuteTemplate(w, "items", s.pageData()); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
	}
}

func (s *Server) health(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"status": "ok", "service": ProjectSlug, "time": time.Now().UTC(),
	})
}

func (s *Server) listItems(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"items": s.store.List(), "summary": s.store.Summary(), "count": len(s.store.List()),
	})
}

func (s *Server) getItem(w http.ResponseWriter, r *http.Request) {
	it, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeError(w, http.StatusNotFound, fmt.Errorf("item not found"))
		return
	}
	writeJSON(w, http.StatusOK, it)
}

func (s *Server) createItem(w http.ResponseWriter, r *http.Request) {
	var it Item
	if strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		if err := json.NewDecoder(r.Body).Decode(&it); err != nil {
			writeError(w, http.StatusBadRequest, err)
			return
		}
	} else {
		if err := r.ParseForm(); err != nil {
			writeError(w, http.StatusBadRequest, err)
			return
		}
		it.Name = r.FormValue("name")
		it.Owner = r.FormValue("owner")
		it.Fields = map[string]any{}
		for k, v := range r.PostForm {
			if k == "name" || k == "owner" || len(v) == 0 {
				continue
			}
			it.Fields[k] = v[0]
		}
	}
	created, err := s.store.Create(it)
	if err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if isHTMX(r) {
		s.itemsPartial(w, r)
		return
	}
	writeJSON(w, http.StatusCreated, created)
}

func (s *Server) deleteItem(w http.ResponseWriter, r *http.Request) {
	if !s.store.Delete(r.PathValue("id")) {
		writeError(w, http.StatusNotFound, fmt.Errorf("item not found"))
		return
	}
	if isHTMX(r) {
		s.itemsPartial(w, r)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"deleted": true})
}

func (s *Server) applyAction(w http.ResponseWriter, r *http.Request) {
	action := ""
	if strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		var body struct {
			Action string `json:"action"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			writeError(w, http.StatusBadRequest, err)
			return
		}
		action = body.Action
	} else {
		_ = r.ParseForm()
		action = r.FormValue("action")
	}
	it, msg, err := s.store.Apply(r.PathValue("id"), action)
	if err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if isHTMX(r) {
		s.itemsPartial(w, r)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"item": it, "message": msg})
}

func (s *Server) summary(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"service": ProjectSlug, "summary": s.store.Summary(), "count": len(s.store.List()),
	})
}

func (s *Server) simulate(w http.ResponseWriter, r *http.Request) {
	it, err := s.store.Simulate()
	if err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if isHTMX(r) {
		s.itemsPartial(w, r)
		return
	}
	writeJSON(w, http.StatusOK, it)
}

func (s *Server) metrics(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
	_, _ = w.Write([]byte(s.store.Metrics()))
}

func (s *Server) eventStream(w http.ResponseWriter, r *http.Request) {
	flusher, ok := w.(http.Flusher)
	if !ok {
		writeError(w, http.StatusInternalServerError, fmt.Errorf("streaming unsupported"))
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.Header().Set("X-Accel-Buffering", "no")
	last := 0
	for {
		events := s.store.Events()
		for _, ev := range events[last:] {
			fmt.Fprintf(w, "data: %s | %s\n\n", ev.At.Format("15:04:05"), ev.Message)
		}
		last = len(events)
		flusher.Flush()
		select {
		case <-r.Context().Done():
			return
		case <-time.After(2 * time.Second):
		}
	}
}

func isHTMX(r *http.Request) bool {
	return r.Header.Get("HX-Request") == "true"
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, err error) {
	writeJSON(w, status, map[string]any{"error": err.Error()})
}
'''

EMBED_GO = r'''package app

import "embed"

//go:embed web/templates/index.html web/static/app.css web/static/app.js
var WebFS embed.FS
'''

DOMAIN_TEST = r'''package app

import "testing"

func TestSeedEvaluates(t *testing.T) {
	items := Seed()
	if len(items) == 0 {
		t.Fatal("seed must not be empty")
	}
	for i := range items {
		if err := Evaluate(&items[i]); err != nil {
			t.Fatalf("evaluate %s: %v", items[i].Name, err)
		}
		if items[i].Status == "" {
			t.Fatalf("%s has empty status", items[i].Name)
		}
	}
}

func TestEveryAction(t *testing.T) {
	base := Seed()[0]
	for _, a := range Actions {
		it := CloneItem(base)
		if err := Evaluate(&it); err != nil {
			t.Fatalf("seed evaluate: %v", err)
		}
		if _, err := Act(&it, a.Key); err != nil {
			t.Fatalf("action %s: %v", a.Key, err)
		}
		if err := Evaluate(&it); err != nil {
			t.Fatalf("re-evaluate after %s: %v", a.Key, err)
		}
	}
}
'''

SERVER_TEST = r'''package app

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func newTestServer(t *testing.T) *httptest.Server {
	t.Helper()
	srv, err := NewServer(NewStore(Seed()))
	if err != nil {
		t.Fatalf("new server: %v", err)
	}
	ts := httptest.NewServer(srv.Routes())
	t.Cleanup(ts.Close)
	return ts
}

func TestHealthAndSummary(t *testing.T) {
	ts := newTestServer(t)
	for _, path := range []string{"/api/health", "/api/summary", "/api/items", "/metrics"} {
		resp, err := http.Get(ts.URL + path)
		if err != nil {
			t.Fatalf("GET %s: %v", path, err)
		}
		resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			t.Fatalf("GET %s: status %d", path, resp.StatusCode)
		}
	}
}

func TestCreateAndAct(t *testing.T) {
	ts := newTestServer(t)
	resp, err := http.Post(ts.URL+"/api/items", "application/json",
		bytes.NewBufferString(`{"name":"test-record","owner":"qa"}`))
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusCreated {
		t.Fatalf("create status %d", resp.StatusCode)
	}
	var it Item
	if err := json.NewDecoder(resp.Body).Decode(&it); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if it.ID == "" {
		t.Fatal("created item has no id")
	}
	body := bytes.NewBufferString(`{"action":"` + Actions[0].Key + `"}`)
	actResp, err := http.Post(ts.URL+"/api/items/"+it.ID+"/action", "application/json", body)
	if err != nil {
		t.Fatalf("action: %v", err)
	}
	defer actResp.Body.Close()
	if actResp.StatusCode != http.StatusOK {
		t.Fatalf("action status %d", actResp.StatusCode)
	}
}
'''

INDEX_HTML = r'''<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__ · SRE</title>
<link rel="stylesheet" href="/static/app.css">
<script src="https://unpkg.com/htmx.org@2.0.4" defer></script>
</head>
<body>
<div class="bg" aria-hidden="true"></div>
<header class="top">
  <div class="brand">
    <span class="dot"></span>
    <div><h1>__NAME__</h1><p>__TAGLINE__</p></div>
  </div>
  <div class="meta">
    <span class="pill">Go · HTMX · Terraform</span>
    <span class="pill">{{.Resource}}s: {{len .Items}}</span>
  </div>
</header>
<main>
  <section class="hero panel">
    <div>
      <h2>__DESC__</h2>
      <p class="muted">In-memory demo service. Every mutation is available over a small JSON API and rendered with HTMX.</p>
    </div>
    <div class="hero-actions">
      <a class="btn ghost" href="/metrics">Prometheus metrics</a>
      <button class="btn" hx-post="/api/simulate" hx-target="#items" hx-swap="innerHTML">Simulate</button>
    </div>
  </section>
  <section class="cards">
    {{range $k := sortedKeys .Summary}}
    <article class="card"><span class="muted">{{$k}}</span><strong>{{index $.Summary $k}}</strong></article>
    {{end}}
  </section>
  <section class="panel">
    <div class="panel-head"><h2>{{.Resource}}s</h2><span class="muted">auto-refresh 5s</span></div>
    <form class="create" hx-post="/api/items" hx-target="#items" hx-swap="innerHTML" hx-on::after-request="this.reset()">
      <input name="name" placeholder="Name" required>
      <input name="owner" placeholder="Owner / team">
      <button class="btn" type="submit">Add {{.Resource}}</button>
    </form>
    <div id="items" hx-get="/partials/items" hx-trigger="every 5s" hx-swap="innerHTML">
      {{template "items" .}}
    </div>
  </section>
  <section class="panel">
    <div class="panel-head"><h2>Live activity</h2><span class="muted">server-sent events</span></div>
    <div id="log" class="log"></div>
  </section>
</main>
<footer><span>__NAME__</span><span>Demo / research software · not production advice</span></footer>
<script src="/static/app.js" defer></script>
</body>
</html>

{{define "items"}}
<table>
<thead><tr><th>Name</th><th>Owner</th><th>Status</th><th>Score</th><th>Signals</th><th>Actions</th></tr></thead>
<tbody>
{{range $it := .Items}}
<tr>
<td><strong>{{$it.Name}}</strong><div class="muted tiny">{{$it.ID}}</div></td>
<td>{{$it.Owner}}</td>
<td><span class="badge {{statusClass $it.Status}}">{{$it.Status}}</span></td>
<td class="num">{{printf "%.1f" $it.Score}}</td>
<td class="signals">{{range pairs $it.Fields}}<span class="chip">{{.Key}} <b>{{.Value}}</b></span>{{end}}</td>
<td class="actions">
{{range $a := $.Actions}}<button class="btn tiny" hx-post="/api/items/{{$it.ID}}/action" hx-vals='{"action":"{{$a.Key}}"}' hx-target="#items" hx-swap="innerHTML">{{$a.Label}}</button>{{end}}
<button class="btn tiny danger" hx-delete="/api/items/{{$it.ID}}" hx-target="#items" hx-swap="innerHTML">Delete</button>
</td>
</tr>
{{else}}
<tr><td colspan="6" class="muted">No {{.Resource}}s yet — add one above.</td></tr>
{{end}}
</tbody>
</table>
{{end}}
'''

APP_CSS = r''':root{
  --bg:#070b14; --panel:#0d1424; --panel2:#111a2e; --line:#1e2b47;
  --text:#e7edf9; --muted:#8ea0c0; --brand:#5eead4; --brand2:#818cf8;
  --ok:#34d399; --warn:#fbbf24; --bad:#fb7185;
  --radius:16px;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  background:var(--bg); color:var(--text); min-height:100vh; line-height:1.5;
}
.bg{
  position:fixed; inset:0; z-index:-1;
  background:
    radial-gradient(60rem 60rem at 10% -10%, rgba(94,234,212,.12), transparent 60%),
    radial-gradient(50rem 50rem at 110% 10%, rgba(129,140,248,.16), transparent 60%),
    linear-gradient(180deg,#070b14 0%,#070b14 100%);
}
main{max-width:1200px;margin:0 auto;padding:24px}
.top{max-width:1200px;margin:0 auto;padding:24px 24px 8px;display:flex;justify-content:space-between;gap:16px;align-items:flex-start;flex-wrap:wrap}
.brand{display:flex;gap:12px;align-items:center}
.dot{width:14px;height:14px;border-radius:50%;background:var(--brand);box-shadow:0 0 18px var(--brand)}
h1{font-size:1.35rem;margin:0;letter-spacing:.02em}
.brand p{margin:2px 0 0;color:var(--muted);font-size:.85rem}
.meta{display:flex;gap:8px;flex-wrap:wrap}
.pill{font-size:.72rem;color:var(--muted);border:1px solid var(--line);padding:6px 10px;border-radius:999px;background:rgba(13,20,36,.7)}
.panel{background:linear-gradient(180deg,var(--panel),var(--panel2));border:1px solid var(--line);border-radius:var(--radius);padding:20px;margin-bottom:18px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.hero{display:flex;justify-content:space-between;gap:18px;align-items:center;flex-wrap:wrap}
.hero h2{margin:0 0 6px;font-size:1.05rem;font-weight:600;max-width:62ch}
.hero p{margin:0;max-width:70ch}
.hero-actions{display:flex;gap:10px;flex-wrap:wrap}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:18px}
.card{background:rgba(13,20,36,.75);border:1px solid var(--line);border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:6px}
.card strong{font-size:1.5rem;letter-spacing:.02em}
.muted{color:var(--muted)}
.tiny{font-size:.72rem}
.panel-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-bottom:12px}
.panel-head h2{margin:0;font-size:1rem}
.create{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
input{background:#0a1120;border:1px solid var(--line);color:var(--text);border-radius:10px;padding:10px 12px;min-width:180px;flex:1}
input:focus{outline:2px solid rgba(94,234,212,.35);border-color:var(--brand)}
.btn{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#04121a;border:0;border-radius:10px;padding:9px 14px;font-weight:700;cursor:pointer;text-decoration:none;display:inline-block;font-size:.82rem}
.btn:hover{filter:brightness(1.08)}
.btn.ghost{background:transparent;border:1px solid var(--line);color:var(--text);font-weight:600}
.btn.tiny{padding:5px 9px;font-size:.72rem;border-radius:8px}
.btn.danger{background:rgba(251,113,133,.12);color:var(--bad);border:1px solid rgba(251,113,133,.35)}
table{width:100%;border-collapse:collapse;font-size:.85rem}
th{text-align:left;color:var(--muted);font-weight:600;font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;padding:8px 10px;border-bottom:1px solid var(--line)}
td{padding:10px;border-bottom:1px solid rgba(30,43,71,.6);vertical-align:top}
tr:hover td{background:rgba(94,234,212,.03)}
.num{font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;font-size:.7rem;font-weight:700;letter-spacing:.04em}
.badge.ok{background:rgba(52,211,153,.12);color:var(--ok);border:1px solid rgba(52,211,153,.3)}
.badge.warn{background:rgba(251,191,36,.12);color:var(--warn);border:1px solid rgba(251,191,36,.3)}
.badge.bad{background:rgba(251,113,133,.12);color:var(--bad);border:1px solid rgba(251,113,133,.3)}
.signals{display:flex;gap:6px;flex-wrap:wrap;max-width:420px}
.chip{background:rgba(129,140,248,.08);border:1px solid rgba(129,140,248,.22);border-radius:8px;padding:2px 7px;font-size:.7rem;color:var(--muted)}
.chip b{color:var(--text);font-weight:600}
.actions{display:flex;gap:6px;flex-wrap:wrap;min-width:190px}
.log{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.75rem;max-height:240px;overflow:auto;display:flex;flex-direction:column;gap:6px}
.logline{padding:6px 9px;border-radius:8px;background:rgba(7,11,20,.65);border:1px solid var(--line)}
footer{max-width:1200px;margin:0 auto;padding:10px 24px 30px;display:flex;justify-content:space-between;gap:12px;color:var(--muted);font-size:.75rem;flex-wrap:wrap}
@media (max-width:760px){
  .signals{max-width:220px}
  .actions{min-width:120px}
  th:nth-child(2),td:nth-child(2){display:none}
}
'''

APP_JS = r'''(function () {
  const log = document.getElementById('log');
  if (!log || typeof EventSource === 'undefined') return;
  const line = (text, cls) => {
    const el = document.createElement('div');
    el.className = 'logline ' + (cls || '');
    el.textContent = text;
    log.prepend(el);
    while (log.children.length > 60) log.lastChild.remove();
  };
  const es = new EventSource('/api/events');
  es.onmessage = (e) => line(e.data);
  es.addEventListener('action', (e) => line(e.data, 'muted'));
  es.onerror = () => line('event stream reconnecting...', 'muted');
})();
'''

DOCKERFILE = r'''# syntax=docker/dockerfile:1
FROM golang:1.22-alpine AS build
WORKDIR /src
COPY go.mod ./
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/server ./cmd/server

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/server /server
USER nonroot:nonroot
EXPOSE 8080
ENV ADDR=:8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 CMD ["/server","-health"]
ENTRYPOINT ["/server"]
'''

DOCKERIGNORE = r'''.git
.gitignore
.github
terraform
k8s
observability
data
*.md
''' 

COMPOSE = r'''services:
  app:
    build: .
    ports:
      - "8080:8080"
    environment:
      ADDR: ":8080"
    healthcheck:
      test: ["CMD", "/server", "-health"]
      interval: 30s
      timeout: 3s
      retries: 3
      start_period: 5s
  prometheus:
    image: prom/prometheus:v2.54.1
    ports:
      - "9090:9090"
    volumes:
      - ./observability/prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - ./observability/alerts.yml:/etc/prometheus/alerts.yml:ro
'''

MAKEFILE = r'''.PHONY: run test build docker fmt vet terraform-fmt

run:
	go run ./cmd/server

test:
	go test -race ./...

build:
	CGO_ENABLED=0 go build -trimpath -o bin/server ./cmd/server

docker:
	docker build -t __SLUG__:dev .

fmt:
	gofmt -w .

vet:
	go vet ./...

terraform-fmt:
	terraform -chdir=terraform/ecs fmt -recursive
	terraform -chdir=terraform/eks fmt -recursive
'''

GITIGNORE = r'''bin/
dist/
*.exe
*.test
*.out
.env
.env.*
!.env.example
.terraform/
*.tfstate
*.tfstate.*
crash.log
.DS_Store
.idea/
.vscode/
coverage.out
'''

LICENSE = r'''MIT License

Copyright (c) 2026 JUDORAVI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
'''

CI = r'''name: ci
on:
  push:
    branches: [main]
  pull_request:
jobs:
  go:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with:
          go-version: "1.22"
          cache: true
      - name: gofmt
        run: test -z "$(gofmt -l .)"
      - run: go vet ./...
      - run: go test -race ./...
      - run: go build ./...
  docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - run: docker build -t __SLUG__:ci .
  terraform:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        dir: [terraform/ecs, terraform/eks]
    defaults:
      run:
        working-directory: ${{ matrix.dir }}
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
      - run: terraform init -backend=false
      - run: terraform validate
'''

PROMETHEUS = r'''global:
  scrape_interval: 15s
  evaluation_interval: 15s
rule_files:
  - alerts.yml
scrape_configs:
  - job_name: app
    metrics_path: /metrics
    static_configs:
      - targets: ["app:8080"]
'''

ALERTS = r'''groups:
  - name: __SLUG__
    rules:
      - alert: AppDown
        expr: up{job="app"} == 0
        for: 2m
        labels:
          severity: critical
        annotations:
          summary: "__NAME__ is down"
          description: "No scrape target has been up for 2 minutes."
      - alert: HighRequestLatency
        expr: histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m])) > 0.5
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "p95 latency above 500ms"
      - alert: RecordBacklog
        expr: app_items > 1000
        for: 15m
        labels:
          severity: warning
        annotations:
          summary: "Record backlog is growing"
'''

GRAFANA = r'''{
  "annotations": {"list": []},
  "editable": true,
  "panels": [
    {"type": "stat", "title": "Tracked records", "gridPos": {"h": 5, "w": 6, "x": 0, "y": 0},
     "targets": [{"expr": "app_items", "refId": "A"}]},
    {"type": "stat", "title": "Actions / sec", "gridPos": {"h": 5, "w": 6, "x": 6, "y": 0},
     "targets": [{"expr": "rate(app_actions_total[5m])", "refId": "A"}]},
    {"type": "timeseries", "title": "Requests", "gridPos": {"h": 8, "w": 12, "x": 0, "y": 5},
     "targets": [{"expr": "rate(app_requests_total[5m])", "refId": "A"}]}
  ],
  "schemaVersion": 39,
  "title": "__NAME__",
  "uid": "__SLUG__",
  "version": 1
}
'''

OTEL = r'''receivers:
  otlp:
    protocols:
      grpc: {endpoint: 0.0.0.0:4317}
      http: {endpoint: 0.0.0.0:4318}
processors:
  batch: {}
exporters:
  debug: {verbosity: basic}
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [debug]
'''

K8S_NAMESPACE = r'''apiVersion: v1
kind: Namespace
metadata:
  name: __SLUG__
  labels:
    app.kubernetes.io/name: __SLUG__
'''

K8S_DEPLOYMENT = r'''apiVersion: apps/v1
kind: Deployment
metadata:
  name: __SLUG__
  namespace: __SLUG__
  labels:
    app.kubernetes.io/name: __SLUG__
spec:
  replicas: 2
  selector:
    matchLabels:
      app.kubernetes.io/name: __SLUG__
  template:
    metadata:
      labels:
        app.kubernetes.io/name: __SLUG__
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 65532
      containers:
        - name: app
          image: ghcr.io/JUDORAVI/__SLUG__:latest
          imagePullPolicy: IfNotPresent
          ports:
            - containerPort: 8080
              name: http
          env:
            - name: ADDR
              value: ":8080"
          readinessProbe:
            httpGet: {path: /api/ready, port: http}
            initialDelaySeconds: 3
            periodSeconds: 10
          livenessProbe:
            httpGet: {path: /api/health, port: http}
            initialDelaySeconds: 5
            periodSeconds: 20
          resources:
            requests: {cpu: 50m, memory: 64Mi}
            limits: {cpu: 500m, memory: 256Mi}
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: {drop: ["ALL"]}
'''

K8S_SERVICE = r'''apiVersion: v1
kind: Service
metadata:
  name: __SLUG__
  namespace: __SLUG__
  labels:
    app.kubernetes.io/name: __SLUG__
spec:
  selector:
    app.kubernetes.io/name: __SLUG__
  ports:
    - name: http
      port: 80
      targetPort: http
'''

K8S_HPA = r'''apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: __SLUG__
  namespace: __SLUG__
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: __SLUG__
  minReplicas: 2
  maxReplicas: 10
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
'''

K8S_INGRESS = r'''apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: __SLUG__
  namespace: __SLUG__
  annotations:
    nginx.ingress.kubernetes.io/ssl-redirect: "true"
spec:
  ingressClassName: nginx
  rules:
    - host: __SLUG__.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: __SLUG__
                port:
                  name: http
  tls:
    - hosts: [__SLUG__.example.com]
      secretName: __SLUG__-tls
'''

K8S_SERVICEMONITOR = r'''apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: __SLUG__
  namespace: __SLUG__
  labels:
    release: kube-prometheus-stack
spec:
  selector:
    matchLabels:
      app.kubernetes.io/name: __SLUG__
  endpoints:
    - port: http
      path: /metrics
      interval: 15s
'''

K8S_KUSTOMIZATION = r'''apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: __SLUG__
resources:
  - namespace.yaml
  - deployment.yaml
  - service.yaml
  - hpa.yaml
  - ingress.yaml
  - servicemonitor.yaml
'''

TF_VERSIONS_ECS = r'''terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
}
'''

TF_VARS_ECS = r'''variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Project name used for resource prefixes"
  type        = string
  default     = "__SLUG__"
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "image" {
  description = "Container image to deploy"
  type        = string
  default     = "ghcr.io/JUDORAVI/__SLUG__:latest"
}

variable "container_port" {
  description = "Container listen port"
  type        = number
  default     = 8080
}

variable "cpu" {
  description = "Fargate task CPU units"
  type        = number
  default     = 256
}

variable "memory" {
  description = "Fargate task memory (MiB)"
  type        = number
  default     = 512
}

variable "desired_count" {
  description = "Number of tasks"
  type        = number
  default     = 2
}

variable "vpc_id" {
  description = "Existing VPC id (empty uses the default VPC)"
  type        = string
  default     = ""
}

variable "subnet_ids" {
  description = "Existing subnet ids (empty uses default VPC subnets)"
  type        = list(string)
  default     = []
}
'''

TF_MAIN_ECS = r'''provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_vpc" "default" {
  default = true
}
data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [local.vpc_id]
  }
}

locals {
  vpc_id     = var.vpc_id != "" ? var.vpc_id : data.aws_vpc.default.id
  subnet_ids = length(var.subnet_ids) > 0 ? var.subnet_ids : data.aws_subnets.default.ids
  name       = "${var.project}-${var.environment}"
  safe_name  = substr(replace(local.name, "_", "-"), 0, 24)
}

resource "aws_ecr_repository" "app" {
  name                 = var.project
  force_delete         = true
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${local.name}"
  retention_in_days = 14
}

resource "aws_ecs_cluster" "this" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.safe_name}-exec"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "task" {
  name               = "${local.safe_name}-task"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_ecs_task_definition" "app" {
  family                   = local.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([{
    name      = var.project
    image     = var.image
    essential = true
    portMappings = [{
      containerPort = var.container_port
      protocol      = "tcp"
    }]
    environment = [{ name = "ADDR", value = ":${var.container_port}" }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = data.aws_region.current.name
        awslogs-stream-prefix = "ecs"
      }
    }
    healthCheck = {
      command     = ["CMD", "/server", "-health"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 10
    }
  }])
}

resource "aws_security_group" "alb" {
  name        = "${local.safe_name}-alb"
  description = "Public ingress for ${local.name}"
  vpc_id      = local.vpc_id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "svc" {
  name        = "${local.safe_name}-svc"
  description = "ALB to task traffic for ${local.name}"
  vpc_id      = local.vpc_id

  ingress {
    from_port       = var.container_port
    to_port         = var.container_port
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_lb" "this" {
  name               = "${local.safe_name}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = local.subnet_ids
}

resource "aws_lb_target_group" "app" {
  name        = "${local.safe_name}-tg"
  port        = var.container_port
  protocol    = "HTTP"
  vpc_id      = local.vpc_id
  target_type = "ip"

  health_check {
    path                = "/api/health"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}

resource "aws_ecs_service" "app" {
  name            = local.name
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = local.subnet_ids
    security_groups  = [aws_security_group.svc.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = var.project
    container_port   = var.container_port
  }

  depends_on = [aws_lb_listener.http]
}
'''

TF_OUTPUTS_ECS = r'''output "service_url" {
  description = "Public ALB URL"
  value       = "http://${aws_lb.this.dns_name}"
}

output "ecr_repository_url" {
  description = "Push the image here before applying the service"
  value       = aws_ecr_repository.app.repository_url
}

output "ecs_cluster" {
  value = aws_ecs_cluster.this.name
}
'''

TF_VERSIONS_EKS = r'''terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
}
'''

TF_VARS_EKS = r'''variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Project name used for resource prefixes"
  type        = string
  default     = "__SLUG__"
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "kubernetes_version" {
  description = "EKS control plane version"
  type        = string
  default     = "1.30"
}

variable "node_instance_types" {
  description = "Managed node group instance types"
  type        = list(string)
  default     = ["t3.small"]
}

variable "desired_size" {
  type    = number
  default = 2
}

variable "min_size" {
  type    = number
  default = 1
}

variable "max_size" {
  type    = number
  default = 4
}

variable "vpc_id" {
  description = "Existing VPC id (empty uses the default VPC)"
  type        = string
  default     = ""
}

variable "subnet_ids" {
  description = "Existing subnet ids (empty uses default VPC subnets)"
  type        = list(string)
  default     = []
}
'''

TF_MAIN_EKS = r'''provider "aws" {
  region = var.region
}

data "aws_region" "current" {}
data "aws_vpc" "default" {
  default = true
}
data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [local.vpc_id]
  }
}

locals {
  vpc_id     = var.vpc_id != "" ? var.vpc_id : data.aws_vpc.default.id
  subnet_ids = length(var.subnet_ids) > 0 ? var.subnet_ids : data.aws_subnets.default.ids
  name       = "${var.project}-${var.environment}"
  safe_name  = substr(replace(local.name, "_", "-"), 0, 24)
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["eks.amazonaws.com", "ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "cluster" {
  name               = "${local.safe_name}-eks-cluster"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_iam_role" "nodes" {
  name               = "${local.safe_name}-eks-nodes"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "nodes_worker" {
  role       = aws_iam_role.nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy"
}

resource "aws_iam_role_policy_attachment" "nodes_cni" {
  role       = aws_iam_role.nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy"
}

resource "aws_iam_role_policy_attachment" "nodes_registry" {
  role       = aws_iam_role.nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

resource "aws_eks_cluster" "this" {
  name     = local.name
  role_arn = aws_iam_role.cluster.arn
  version  = var.kubernetes_version

  vpc_config {
    subnet_ids              = local.subnet_ids
    endpoint_public_access  = true
    endpoint_private_access = true
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

resource "aws_eks_node_group" "this" {
  cluster_name    = aws_eks_cluster.this.name
  node_group_name = "${local.safe_name}-nodes"
  node_role_arn   = aws_iam_role.nodes.arn
  subnet_ids      = local.subnet_ids
  instance_types  = var.node_instance_types
  capacity_type   = "ON_DEMAND"

  scaling_config {
    desired_size = var.desired_size
    min_size     = var.min_size
    max_size     = var.max_size
  }

  update_config {
    max_unavailable = 1
  }

  depends_on = [
    aws_iam_role_policy_attachment.nodes_worker,
    aws_iam_role_policy_attachment.nodes_cni,
    aws_iam_role_policy_attachment.nodes_registry,
  ]
}
'''

TF_OUTPUTS_EKS = r'''output "cluster_name" {
  value = aws_eks_cluster.this.name
}

output "cluster_endpoint" {
  value = aws_eks_cluster.this.endpoint
}

output "cluster_ca" {
  value     = aws_eks_cluster.this.certificate_authority[0].data
  sensitive = true
}

output "configure_kubectl" {
  value = "aws eks update-kubeconfig --region ${var.region} --name ${aws_eks_cluster.this.name}"
}
'''

TF_README = r'''# Terraform for __NAME__

Two self-contained root modules:

- `terraform/ecs` — ECR + CloudWatch + ECS Fargate + ALB, with Container Insights.
- `terraform/eks` — EKS control plane + managed node group on the default VPC.

## ECS

```bash
cd terraform/ecs
terraform init
terraform plan -var="image=ghcr.io/JUDORAVI/__SLUG__:latest"
terraform apply
```

## EKS

```bash
cd terraform/eks
terraform init
terraform apply
aws eks update-kubeconfig --region us-east-1 --name __SLUG__-dev
kubectl apply -k k8s/
```

> These modules use the default VPC when `vpc_id`/`subnet_ids` are empty.
> No remote backend is configured; add one before team use.
'''

README_TEMPLATE = r'''# __NAME__

<p>
  <img alt="Go" src="https://img.shields.io/badge/Go-1.22-00ADD8?logo=go&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-distroless-2496ED?logo=docker&logoColor=white">
  <img alt="Terraform" src="https://img.shields.io/badge/Terraform-AWS-7B42BC?logo=terraform&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green">
</p>

**__TAGLINE__**

__DESC__

This is one of a set of small, self-contained SRE/platform applications built with
Go, HTMX, Docker, Kubernetes manifests and Terraform. The service keeps its data
in memory, exposes a JSON API, streams activity over SSE and renders a dark
dashboard — so it runs with a single `go run` and no database.

## Architecture

```
                 ┌─────────────────────────────────────────┐
   browser ─────▶│ Go net/http + html/template + HTMX      │
                 │  ├─ /                dashboard          │
                 │  ├─ /partials/items  HTMX table         │
                 │  ├─ /api/*           JSON API           │
                 │  ├─ /api/events      SSE activity       │
                 │  └─ /metrics         Prometheus         │
                 └────────────────┬────────────────────────┘
                                  │ in-memory store
                 ┌────────────────┴────────────────────────┐
                 │ Docker (distroless) · K8s · Terraform   │
                 └─────────────────────────────────────────┘
```

## Quick start

```bash
go run ./cmd/server
# open http://127.0.0.1:8080
```

Or with Docker:

```bash
docker build -t __SLUG__:dev .
docker run --rm -p 8080:8080 __SLUG__:dev

# app + Prometheus
docker compose up --build
```

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | liveness / readiness |
| `GET` | `/api/items` | list records + summary |
| `POST` | `/api/items` | create a record |
| `GET` | `/api/items/{id}` | fetch one record |
| `DELETE` | `/api/items/{id}` | delete a record |
| `POST` | `/api/items/{id}/action` | run a domain action |
| `GET` | `/api/summary` | aggregate summary |
| `POST` | `/api/simulate` | mutate the latest record |
| `GET` | `/api/events` | SSE activity stream |
| `GET` | `/metrics` | Prometheus metrics |

Domain actions: __ACTIONS__

```bash
curl -s localhost:8080/api/items | jq
curl -s -X POST localhost:8080/api/items \
  -H 'content-type: application/json' \
  -d '{"name":"my-record","owner":"platform"}' | jq
curl -s -X POST localhost:8080/api/items/__SLUG__-1/action \
  -H 'content-type: application/json' \
  -d '{"action":"__FIRST_ACTION__"}' | jq
```

## Kubernetes

```bash
kubectl apply -k k8s/
kubectl -n __SLUG__ port-forward svc/__SLUG__ 8080:80
```

## Terraform (AWS)

- `terraform/ecs` — ECR, ECS Fargate service, ALB, CloudWatch logs.
- `terraform/eks` — EKS cluster + managed node group.

See [`terraform/README.md`](terraform/README.md).

## Observability

- `/metrics` exposes `app_items`, `app_actions_total`, `app_created_total`,
  `app_requests_total`.
- `observability/prometheus.yml` scraps the app; `alerts.yml` ships baseline
  alerts; `grafana-dashboard.json` is a starter dashboard.
- `observability/otel-collector-config.yaml` is a minimal OTLP collector config.

## Testing

```bash
go test -race ./...
go vet ./...
```

CI runs gofmt, vet, tests, a Docker build and Terraform validation on every push.

## Layout

```
cmd/server/            entrypoint + graceful shutdown
internal/app/          store, domain logic, HTTP API, embedded UI
internal/app/web/      HTMX dashboard (templates + static assets)
terraform/ecs|eks/     AWS infrastructure as code
k8s/                   namespace, deployment, service, HPA, ingress, ServiceMonitor
observability/         Prometheus, alerts, Grafana, OTel
.github/workflows/     CI
```

## Notes

- In-memory by design: restarting resets the demo data.
- No authentication is enabled; put it behind your ingress/gateway.
- MIT licensed. Demo/research software, not production advice.
'''

SECURITY_MD = r'''# Security

This project is a demo. It ships with **no authentication** and keeps data in
memory. Do not expose it directly to the public internet without putting an
authenticating proxy or gateway in front of it.

Please report vulnerabilities privately via GitHub security advisories rather
than a public issue.
'''

CONTRIBUTING_MD = r'''# Contributing

1. Fork the repo and create a branch.
2. Run `gofmt -w .`, `go vet ./...` and `go test -race ./...`.
3. Keep the JSON API and HTMX behaviour covered by tests.
4. Open a pull request describing the change and its operational impact.
'''


def render(text: str, p: dict) -> str:
    actions_md = ", ".join(f"`{k}`" for k, _ in p["actions"])
    return (text
            .replace("__SLUG__", p["slug"])
            .replace("__MODULE__", f"github.com/JUDORAVI/{p['repo']}")
            .replace("__NAME__", p["name"])
            .replace("__TAGLINE__", p["tagline"])
            .replace("__DESC__", p["description"])
            .replace("__ACTIONS__", actions_md)
            .replace("__FIRST_ACTION__", p["actions"][0][0]))


SHARED = {
    "go.mod": GO_MOD,
    "cmd/server/main.go": MAIN_GO,
    "internal/app/app.go": APP_GO,
    "internal/app/server.go": SERVER_GO,
    "internal/app/embed.go": EMBED_GO,
    "internal/app/domain_test.go": DOMAIN_TEST,
    "internal/app/server_test.go": SERVER_TEST,
    "internal/app/web/templates/index.html": INDEX_HTML,
    "internal/app/web/static/app.css": APP_CSS,
    "internal/app/web/static/app.js": APP_JS,
    "Dockerfile": DOCKERFILE,
    ".dockerignore": DOCKERIGNORE,
    "docker-compose.yml": COMPOSE,
    "Makefile": MAKEFILE,
    ".gitignore": GITIGNORE,
    "LICENSE": LICENSE,
    ".github/workflows/ci.yml": CI,
    "observability/prometheus.yml": PROMETHEUS,
    "observability/alerts.yml": ALERTS,
    "observability/grafana-dashboard.json": GRAFANA,
    "observability/otel-collector-config.yaml": OTEL,
    "k8s/namespace.yaml": K8S_NAMESPACE,
    "k8s/deployment.yaml": K8S_DEPLOYMENT,
    "k8s/service.yaml": K8S_SERVICE,
    "k8s/hpa.yaml": K8S_HPA,
    "k8s/ingress.yaml": K8S_INGRESS,
    "k8s/servicemonitor.yaml": K8S_SERVICEMONITOR,
    "k8s/kustomization.yaml": K8S_KUSTOMIZATION,
    "terraform/ecs/versions.tf": TF_VERSIONS_ECS,
    "terraform/ecs/variables.tf": TF_VARS_ECS,
    "terraform/ecs/main.tf": TF_MAIN_ECS,
    "terraform/ecs/outputs.tf": TF_OUTPUTS_ECS,
    "terraform/eks/versions.tf": TF_VERSIONS_EKS,
    "terraform/eks/variables.tf": TF_VARS_EKS,
    "terraform/eks/main.tf": TF_MAIN_EKS,
    "terraform/eks/outputs.tf": TF_OUTPUTS_EKS,
    "terraform/README.md": TF_README,
    "README.md": README_TEMPLATE,
    "SECURITY.md": SECURITY_MD,
    "CONTRIBUTING.md": CONTRIBUTING_MD,
}


def write_repo(p: dict) -> pathlib.Path:
    root = BASE / p["repo"]
    if root.exists():
        shutil.rmtree(root)
    for rel, content in SHARED.items():
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(render(content, p), encoding="utf-8")
    domain = render(p["domain"], p)
    (root / "internal/app/domain.go").write_text(domain, encoding="utf-8")
    return root
