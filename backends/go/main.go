// Report compiler-selected local calls in an explicitly trusted Go module or workspace.
package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"go/types"
	"maps"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"

	"golang.org/x/mod/modfile"
	"golang.org/x/tools/go/packages"
	"golang.org/x/tools/go/types/typeutil"
)

type request struct {
	Root      string
	Workspace bool
	Build     struct {
		GOOS, GOARCH string
		Tags         []string
	}
	Hashes map[string]string
}

type location struct {
	File       string
	Start, End int
}

type fact struct {
	Site, Target location
	Owner        *location
	Role, Symbol string
}

type selection struct {
	Files, Imports []string
}

type module struct {
	Version, GoVersion, Replacement, ReplacementVersion string
}

func (r request) relative(path string) string {
	name, err := filepath.Rel(r.Root, path)
	if err != nil || !filepath.IsLocal(name) {
		return ""
	}
	return filepath.ToSlash(name)
}

func (r request) checkInput(name string, describe bool) error {
	data, err := os.ReadFile(filepath.Join(r.Root, name))
	if name == "go.sum" && os.IsNotExist(err) && r.Hashes[name] == "" {
		return nil
	}
	if err != nil || (!describe && fmt.Sprintf("%x", sha256.Sum256(data)) != r.Hashes[name]) {
		return fmt.Errorf("missing or changed %s", name)
	}
	return nil
}

// Workspace requests run against a private copy of captured inputs.
func (r request) workspaceModules() ([]string, map[string]bool, error) {
	data, err := os.ReadFile(filepath.Join(r.Root, "go.work"))
	if err != nil || fmt.Sprintf("%x", sha256.Sum256(data)) != r.Hashes["go.work"] {
		return nil, nil, fmt.Errorf("missing or changed go.work")
	}
	work, err := modfile.ParseWork("go.work", data, nil)
	if err != nil || len(work.Use) == 0 || len(work.Replace) != 0 {
		return nil, nil, fmt.Errorf("unsupported Go workspace")
	}
	var patterns []string
	modules := map[string]bool{}
	for _, use := range work.Use {
		dir := strings.TrimPrefix(use.Path, "./")
		if !filepath.IsLocal(dir) || dir == "." || strings.ContainsAny(dir, `/\:*?[]`) || strings.Contains(dir, "...") {
			return nil, nil, fmt.Errorf("expected a direct module directory")
		}
		name := dir + "/go.mod"
		path := filepath.Join(r.Root, name)
		if modules[name] || r.Hashes[name] == "" {
			return nil, nil, fmt.Errorf("untracked or duplicate module %s", name)
		}
		resolved, err := filepath.EvalSymlinks(path)
		if err != nil || resolved != path {
			return nil, nil, fmt.Errorf("linked module %s", name)
		}
		raw, err := os.ReadFile(path)
		if err != nil || fmt.Sprintf("%x", sha256.Sum256(raw)) != r.Hashes[name] {
			return nil, nil, fmt.Errorf("changed module %s", name)
		}
		mod, err := modfile.Parse(name, raw, nil)
		if err != nil || len(mod.Replace) != 0 {
			return nil, nil, fmt.Errorf("unsupported module %s", name)
		}
		modules[name] = true
		patterns = append(patterns, "./"+dir+"/...")
	}
	return patterns, modules, nil
}

func (r request) load(describe bool) (any, error) {
	if !filepath.IsAbs(r.Root) || r.Build.GOOS == "" || r.Build.GOARCH == "" {
		return nil, fmt.Errorf("missing module or target")
	}
	patterns := []string{"./..."}
	modulesInScope := map[string]bool{"go.mod": true}
	work := "off"
	if r.Workspace {
		var err error
		patterns, modulesInScope, err = r.workspaceModules()
		if err != nil {
			return nil, err
		}
		work = filepath.Join(r.Root, "go.work")
	} else {
		for _, name := range []string{"go.mod", "go.sum"} {
			if err := r.checkInput(name, describe); err != nil {
				return nil, err
			}
		}
	}
	cfg := &packages.Config{
		Dir: r.Root, Mode: packages.LoadAllSyntax | packages.NeedModule,
		Env:        append(os.Environ(), "GOWORK="+work, "GOOS="+r.Build.GOOS, "GOARCH="+r.Build.GOARCH),
		BuildFlags: []string{"-mod=readonly", "-tags=" + strings.Join(r.Build.Tags, ",")},
		ParseFile: func(fs *token.FileSet, filename string, src []byte) (*ast.File, error) {
			if path := r.relative(filename); !describe && path != "" && fmt.Sprintf("%x", sha256.Sum256(src)) != r.Hashes[path] {
				return nil, &os.PathError{Op: "verify", Path: filename, Err: fmt.Errorf("undeclared or changed file")}
			}
			return parser.ParseFile(fs, filename, src, parser.SkipObjectResolution)
		},
	}
	pkgs, err := packages.Load(cfg, patterns...)
	if err != nil || len(pkgs) == 0 {
		return nil, fmt.Errorf("package load failed")
	}
	graph := map[string]selection{}
	for _, p := range pkgs {
		if p.IllTyped || len(p.Errors) > 0 || p.Module == nil || !p.Module.Main ||
			!modulesInScope[r.relative(p.Module.GoMod)] || len(p.Syntax) != len(p.CompiledGoFiles) {
			return nil, fmt.Errorf("incomplete Go package %s", p.PkgPath)
		}
		files := []string{}
		for _, path := range p.CompiledGoFiles {
			name := r.relative(path)
			if name == "" {
				return nil, fmt.Errorf("nonlocal source")
			}
			files = append(files, name)
		}
		slices.Sort(files)
		graph[p.PkgPath] = selection{files, slices.Sorted(maps.Keys(p.Imports))}
	}
	modules := map[string]module{}
	deps := map[string]string{}
	for p := range packages.Postorder(pkgs) {
		if p.IllTyped || len(p.Errors) != 0 || p.Types == nil {
			return nil, fmt.Errorf("incomplete dependency %s", p.PkgPath)
		}
		m := p.Module
		if m == nil {
			deps[p.PkgPath] = ""
			continue
		}
		if m.Error != nil {
			return nil, fmt.Errorf("incomplete module %s", m.Path)
		}
		info := module{Version: m.Version, GoVersion: m.GoVersion}
		if replacement := m.Replace; replacement != nil {
			info.Replacement, info.ReplacementVersion = replacement.Path, replacement.Version
			if replacement.Version == "" {
				name := r.relative(replacement.GoMod)
				if name == "" || r.checkInput(name, describe) != nil {
					return nil, fmt.Errorf("untracked local replacement %s", m.Path)
				}
			}
		}
		modules[m.Path] = info
		if !m.Main {
			deps[p.PkgPath] = m.Path
		}
	}
	build := struct {
		GOOS, GOARCH, Compiler string
		Tags                   []string
		Packages               map[string]selection
		Modules                map[string]module
		Dependencies           map[string]string
	}{r.Build.GOOS, r.Build.GOARCH, runtime.Version(), r.Build.Tags, graph, modules, deps}
	if describe {
		return build, nil
	}
	facts := []fact{}
	external := []location{}
	for _, p := range pkgs {
		span := func(pos token.Pos, name string) location {
			loc := p.Fset.PositionFor(pos, false)
			return location{r.relative(loc.Filename), loc.Offset, loc.Offset + len(name)}
		}
		for _, file := range p.Syntax {
			ast.PreorderStack(file, nil, func(node ast.Node, stack []ast.Node) bool {
				if _, ok := node.(*ast.FuncLit); ok {
					return false
				}
				call, ok := node.(*ast.CallExpr)
				if !ok {
					return true
				}
				// Locate the name only. typeutil checks the original call for static dispatch.
				callee := ast.Unparen(call.Fun)
				switch f := callee.(type) {
				case *ast.IndexExpr:
					callee = f.X
				case *ast.IndexListExpr:
					callee = f.X
				}
				var id *ast.Ident
				switch f := ast.Unparen(callee).(type) {
				case *ast.Ident:
					id = f
				case *ast.SelectorExpr:
					id = f.Sel
				default:
					return true
				}
				fn := typeutil.StaticCallee(p.TypesInfo, call)
				var owner *location
				role := "declaration"
				if fn == nil {
					fn, _ = typeutil.Callee(p.TypesInfo, call).(*types.Func)
					if fn == nil {
						return true
					}
				} else {
					for i := len(stack) - 1; i >= 0; i-- {
						if decl, ok := stack[i].(*ast.FuncDecl); ok {
							loc := span(decl.Name.Pos(), decl.Name.Name)
							owner = &loc
							role = "call"
							break
						}
					}
				}
				if fn.Pkg() != nil && fn.Pos().IsValid() {
					if _, local := graph[fn.Pkg().Path()]; !local {
						external = append(external, span(id.Pos(), id.Name))
						return true
					}
					facts = append(facts, fact{
						Site: span(id.Pos(), id.Name), Target: span(fn.Pos(), fn.Name()),
						Owner: owner, Role: role, Symbol: fn.FullName(),
					})
				}
				return true
			})
		}
	}
	return map[string]any{"Build": build, "Facts": facts, "External": external}, nil
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--info" {
		json.NewEncoder(os.Stdout).Encode(map[string]any{
			"Workspace": true, "Protocol": "synapse-go/1", "Compiler": runtime.Version(),
			"GOOS": runtime.GOOS, "GOARCH": runtime.GOARCH,
		})
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "--version" {
		fmt.Println(runtime.Version())
		return
	}
	var r request
	if err := json.NewDecoder(os.Stdin).Decode(&r); err != nil {
		os.Exit(1)
	}
	for k, v := range map[string]string{
		"GOWORK": "off", "GOENV": "off", "GOFLAGS": "", "GOPACKAGESDRIVER": "off", "GOTOOLCHAIN": "local",
		"GOPROXY": "off", "GOSUMDB": "off", "GONOPROXY": "none", "GOVCS": "*:off", "CGO_ENABLED": "0",
		"PATH": filepath.Join(runtime.GOROOT(), "bin"),
	} {
		if err := os.Setenv(k, v); err != nil {
			os.Exit(1)
		}
	}
	result, err := r.load(len(os.Args) == 2 && os.Args[1] == "--describe")
	if err != nil {
		result = map[string]string{"Gap": err.Error()}
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		os.Exit(1)
	}
}
