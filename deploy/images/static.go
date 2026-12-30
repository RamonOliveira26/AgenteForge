// Serve the immutable web bundle. TLS terminates at the ingress controller.
package main

import (
	"context"
	"encoding/json"
	"io/fs"
	"log"
	"mime"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"
)

func site(root fs.FS, version, revision string) http.Handler {
	files := http.FileServerFS(root)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h := w.Header()
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'")
		h.Set("Cache-Control", "no-store")
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			h.Set("Allow", "GET, HEAD")
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		path := r.URL.Path
		switch {
		case path == "/healthz" || path == "/readyz":
			w.Write([]byte("ok"))
		case path == "/version":
			h.Set("Content-Type", "application/json")
			json.NewEncoder(w).Encode(map[string]string{"version": version, "revision": revision})
		case path == "/api" || strings.HasPrefix(path, "/api/") || path == "/assets":
			http.NotFound(w, r)
		case strings.HasPrefix(path, "/assets/"):
			name := strings.TrimPrefix(path, "/")
			if !fs.ValidPath(name) || strings.Contains(name, "\\") {
				http.NotFound(w, r)
				return
			}
			info, err := fs.Stat(root, name)
			if err != nil || !info.Mode().IsRegular() {
				http.NotFound(w, r)
				return
			}
			h.Set("Cache-Control", "public, max-age=31536000, immutable")
			files.ServeHTTP(w, r)
		default:
			r.URL.Path = "/"
			files.ServeHTTP(w, r)
		}
	})
}

func main() {
	mime.AddExtensionType(".js", "text/javascript; charset=utf-8")
	mime.AddExtensionType(".css", "text/css; charset=utf-8")
	root := os.DirFS("/www")
	if _, err := fs.Stat(root, "index.html"); err != nil {
		log.Fatal(err)
	}
	srv := &http.Server{
		Addr:              ":8080",
		Handler:           site(root, os.Getenv("AF_BUILD_VERSION"), os.Getenv("AF_BUILD_REVISION")),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       60 * time.Second,
		MaxHeaderBytes:    32 << 10,
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer stop()
	go func() {
		if err := srv.ListenAndServe(); err != http.ErrServerClosed {
			log.Fatal(err)
		}
	}()
	<-ctx.Done()
	deadline, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	if err := srv.Shutdown(deadline); err != nil {
		log.Fatal(err)
	}
}
