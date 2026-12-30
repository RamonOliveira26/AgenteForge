package main

import (
	"net/http/httptest"
	"strings"
	"testing"
	"testing/fstest"
)

func TestStatic(t *testing.T) {
	handler := site(fstest.MapFS{
		"index.html":    {Data: []byte("application")},
		"assets/app.js": {Data: []byte("script")},
	}, "1.0.0", "fixture")
	for _, row := range []struct {
		method, path string
		code         int
		body         string
	}{
		{"GET", "/", 200, "application"},
		{"GET", "/runs", 200, "application"},
		{"GET", "/assets/app.js", 200, "script"},
		{"HEAD", "/assets/app.js", 200, ""},
		{"GET", "/assets/missing", 404, ""},
		{"GET", "/assets/", 404, ""},
		{"GET", "/assets/../index.html", 404, ""},
		{"GET", "/api/v1/runs", 404, ""},
		{"POST", "/runs", 405, ""},
		{"GET", "/healthz", 200, "ok"},
		{"GET", "/readyz", 200, "ok"},
		{"GET", "/version", 200, "fixture"},
	} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(row.method, row.path, nil))
		if w.Code != row.code || !strings.Contains(w.Body.String(), row.body) ||
			w.Header().Get("X-Content-Type-Options") != "nosniff" ||
			!strings.Contains(w.Header().Get("Content-Security-Policy"), "frame-ancestors 'none'") {
			t.Errorf("%s %s: got %d %q", row.method, row.path, w.Code, w.Body.String())
		}
	}
}
