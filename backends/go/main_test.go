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

func TestWorkspaceCall(t *testing.T) {
	root, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	r := request{Root: root, Workspace: true, Hashes: map[string]string{}}
	r.Build.GOOS, r.Build.GOARCH = runtime.GOOS, runtime.GOARCH
	write := func(name, content string) {
		t.Helper()
		path := filepath.Join(root, name)
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(content), 0600); err != nil {
			t.Fatal(err)
		}
		r.Hashes[name] = fmt.Sprintf("%x", sha256.Sum256([]byte(content)))
	}
	const work = "go 1.26.0\nuse (\n ./api\n ./rates\n)\n"
	write("go.work", work)
	write("api/go.mod", "module example.org/api\ngo 1.26.0\n")
	write("rates/go.mod", "module example.org/rates\ngo 1.26.0\n")
	write("api/order.go", "package api\nimport \"example.org/rates\"\nfunc Total() int { return rates.Price() }\n")
	write("rates/price.go", "package rates\nfunc Price() int { return 7 }\n")
	write("ignored/go.mod", "module example.org/ignored\ngo 1.26.0\n")
	write("ignored/invalid.go", "package ignored\nvar _ = missing\n")
	t.Setenv("GOWORK", "off")
	t.Setenv("GOPROXY", "off")
	result, err := r.load(false)
	if err != nil {
		t.Fatal(err)
	}
	facts := result.(map[string]any)["Facts"].([]fact)
	if len(facts) != 1 || facts[0].Site.File != "api/order.go" || facts[0].Target.File != "rates/price.go" || facts[0].Role != "call" {
		t.Fatalf("wrong cross-module calls: %+v", facts)
	}
	for _, bad := range []string{"go 1.26.0\nuse ./api\n", work + "use ../external\n", work + "replace example.org/a => ../outside\n"} {
		write("go.work", bad)
		if _, err := r.load(false); err == nil {
			t.Fatalf("accepted %q", bad)
		}
	}
	write("go.work", work)
	write("rates/go.mod", "module example.org/rates\ngo 1.26.0\nreplace example.org/a => ../outside\n")
	if _, err := r.load(false); err == nil {
		t.Fatal("accepted module replacement")
	}
	write("rates/go.mod", "module example.org/rates\ngo 1.26.0\n")
	delete(r.Hashes, "rates/go.mod")
	if _, err := r.load(false); err == nil {
		t.Fatal("accepted missing module hash")
	}
}
