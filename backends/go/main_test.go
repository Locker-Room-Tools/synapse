package main

import (
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestExplicitTypeArguments(t *testing.T) {
	root := t.TempDir()
	r := request{Root: root, Hashes: map[string]string{}}
	r.Build.GOOS, r.Build.GOARCH = runtime.GOOS, runtime.GOARCH
	files := map[string]string{
		"go.mod":       "module example.org/demo\n\ngo 1.26.0\n",
		"pair/pair.go": "package pair\nfunc Make[K, V any]() {}\n",
		"main.go": `package demo
import "example.org/demo/pair"
func Single[T any]() {}
func Run(handlers []func(), i int) {
	(Single[int])()
	pair.Make[int, string]()
	handlers[i]()
}
`,
	}
	for name, content := range files {
		path := filepath.Join(root, name)
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(content), 0600); err != nil {
			t.Fatal(err)
		}
		r.Hashes[name] = fmt.Sprintf("%x", sha256.Sum256([]byte(content)))
	}
	result, err := r.load(false)
	if err != nil {
		t.Fatal(err)
	}
	facts := result.(map[string]any)["Facts"].([]fact)
	if len(facts) != 2 {
		t.Fatalf("want two static calls, got %+v", facts)
	}
	text := func(l location) string { return files[l.File][l.Start:l.End] }
	for i, name := range []string{"Single", "Make"} {
		f := facts[i]
		if f.Role != "call" || f.Owner == nil || text(*f.Owner) != "Run" ||
			text(f.Site) != name || text(f.Target) != name || f.Site == f.Target {
			t.Errorf("incorrect evidence for %s: %+v", name, f)
		}
	}
}
