// Type-check the explicitly selected Go packages in a go list -deps -export
// manifest. Use compiler exports only for dependencies outside that cohort.
package main

import (
	"encoding/json"
	"go/ast"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"io"
	"log"
	"os"
	"path/filepath"
)

type manifest struct {
	Dir, ImportPath, Export string
	GoFiles                 []string
	DepOnly                 bool
	Module                  struct{ GoVersion string }
}

type imports struct {
	checked  map[string]*types.Package
	external types.Importer
}

func (i imports) Import(path string) (*types.Package, error) {
	if pkg := i.checked[path]; pkg != nil {
		return pkg, nil
	}
	return i.external.Import(path)
}

type endpoint struct {
	File   string
	Offset int
}

type site struct {
	Line, Column, Caller int
	Name, Kind           string
	Target, Candidate    *endpoint
}

func must(err error) {
	if err != nil {
		log.Fatal(err)
	}
}

// Never credit a closure's call to an enclosing named declaration.
func owner(stack []ast.Node) *ast.FuncDecl {
	for i := len(stack) - 1; i >= 0; i-- {
		switch n := stack[i].(type) {
		case *ast.FuncLit:
			return nil
		case *ast.FuncDecl:
			return n
		}
	}
	return nil
}

// An intentionally naive offline candidate. Use only declared receiver
// spellings and the active package's ASTs, without consulting type facts.
type method struct{ receiver, name string }

func receiver(fn *ast.FuncDecl) string {
	if fn.Recv == nil {
		return ""
	}
	expr := ast.Unparen(fn.Recv.List[0].Type)
	if ptr, ok := expr.(*ast.StarExpr); ok {
		expr = ast.Unparen(ptr.X)
	}
	if id, ok := expr.(*ast.Ident); ok {
		return id.Name
	}
	return ""
}

func candidate(fn *ast.FuncDecl, fun ast.Expr, methods map[method]*endpoint) *endpoint {
	sel, ok := fun.(*ast.SelectorExpr)
	if !ok || fn.Recv == nil {
		return nil
	}
	id, ok := sel.X.(*ast.Ident)
	names := fn.Recv.List[0].Names
	if !ok || len(names) != 1 || id.Name != names[0].Name {
		return nil
	}
	return methods[method{receiver(fn), sel.Sel.Name}]
}

func callee(expr ast.Expr) *ast.Ident {
	switch n := ast.Unparen(expr).(type) {
	case *ast.Ident:
		return n
	case *ast.SelectorExpr:
		return n.Sel
	case *ast.IndexExpr:
		return callee(n.X)
	case *ast.IndexListExpr:
		return callee(n.X)
	}
	return nil
}

func classify(value types.TypeAndValue, obj types.Object, pkg *types.Package, deps imports,
	decls map[token.Pos]*endpoint) (string, *endpoint) {
	fn, _ := obj.(*types.Func)
	switch {
	case value.IsType():
		return "conversion", nil
	case value.IsBuiltin():
		return "builtin", nil
	case fn == nil:
		return "indirect", nil
	case fn.Pkg() == nil || deps.checked[fn.Pkg().Path()] == nil:
		return "external", nil
	}
	target := decls[fn.Origin().Pos()]
	recv := fn.Signature().Recv()
	switch {
	case target == nil:
		if recv == nil || !types.IsInterface(recv.Type()) {
			log.Fatalf("unmapped function %v", fn)
		}
		return "interface", nil
	case recv != nil:
		return "method", target
	case fn.Pkg() != pkg:
		return "import", target
	default:
		return "function", target
	}
}

func main() {
	root, err := os.Getwd()
	must(err)
	fs := token.NewFileSet()
	exports := map[string]string{}
	deps := imports{map[string]*types.Package{}, importer.ForCompiler(fs, "gc", func(path string) (io.ReadCloser, error) {
		return os.Open(exports[path])
	})}
	decls := map[token.Pos]*endpoint{}
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var pkg manifest
		err := in.Decode(&pkg)
		if err == io.EOF {
			break
		}
		must(err)
		exports[pkg.ImportPath] = pkg.Export
		if pkg.DepOnly {
			continue
		}
		methods := map[method]*endpoint{}
		var files []*ast.File
		for _, name := range pkg.GoFiles {
			file, err := filepath.Rel(root, filepath.Join(pkg.Dir, name))
			must(err)
			tree, err := parser.ParseFile(fs, filepath.ToSlash(file), nil, 0)
			must(err)
			files = append(files, tree)
			for _, d := range tree.Decls {
				if fn, ok := d.(*ast.FuncDecl); ok {
					start := fs.PositionFor(fn.Pos(), false)
					decls[fn.Name.Pos()] = &endpoint{start.Filename, start.Offset}
					if recv := receiver(fn); recv != "" {
						methods[method{recv, fn.Name.Name}] = decls[fn.Name.Pos()]
					}
				}
			}
		}
		cfg := types.Config{Importer: deps}
		if pkg.Module.GoVersion != "" {
			cfg.GoVersion = "go" + pkg.Module.GoVersion
		}
		info := types.Info{Types: map[ast.Expr]types.TypeAndValue{}, Uses: map[*ast.Ident]types.Object{}}
		checked, err := cfg.Check(pkg.ImportPath, fs, files, &info)
		must(err)
		deps.checked[pkg.ImportPath] = checked
		for _, file := range files {
			sites := []site{}
			unkeyed := 0
			ast.PreorderStack(file, nil, func(node ast.Node, stack []ast.Node) bool {
				call, ok := node.(*ast.CallExpr)
				if !ok {
					return true
				}
				id := callee(call.Fun)
				if id == nil { // No identifier to join, e.g. factory()()
					unkeyed++
					return true
				}
				loc := fs.PositionFor(id.Pos(), false)
				row := site{Line: loc.Line, Column: loc.Column, Caller: -1, Name: id.Name}
				if caller := owner(stack); caller != nil {
					row.Caller = fs.PositionFor(caller.Pos(), false).Offset
					row.Candidate = candidate(caller, call.Fun, methods)
				}
				row.Kind, row.Target = classify(info.Types[call.Fun], info.Uses[id], checked, deps, decls)
				sites = append(sites, row)
				return true
			})
			must(out.Encode(map[string]any{"file": fs.PositionFor(file.Pos(), false).Filename, "sites": sites, "unkeyed": unkeyed}))
		}
	}
}
