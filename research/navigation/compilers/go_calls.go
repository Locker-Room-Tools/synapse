// Count compiler-classified calls in an active standard library package.
package main

import (
	"flag"
	"fmt"
	"go/ast"
	"go/build"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"log"
	"path/filepath"
)

func main() {
	sites := flag.Bool("sites", false, "emit bare call sites and package targets as TSV")
	path := flag.String("package", "encoding/json", "standard library import path")
	flag.Parse()
	pkg, err := build.Default.Import(*path, "", 0)
	if err != nil {
		log.Fatal(err)
	}
	fs := token.NewFileSet()
	var files []*ast.File
	for _, f := range pkg.GoFiles {
		n, e := parser.ParseFile(fs, filepath.Join(pkg.Dir, f), nil, 0)
		if e != nil {
			log.Fatal(e)
		}
		files = append(files, n)
	}
	facts := types.Info{Types: map[ast.Expr]types.TypeAndValue{}, Uses: map[*ast.Ident]types.Object{}}
	cfg := types.Config{Importer: importer.Default()}
	if _, err := cfg.Check(*path, fs, files, &facts); err != nil {
		log.Fatal(err)
	}
	tally := map[string]int{}
	for _, f := range files {
		ast.Inspect(f, func(node ast.Node) bool {
			call, ok := node.(*ast.CallExpr)
			if !ok {
				return true
			}
			flag := facts.Types[call.Fun]
			tag := "other"
			switch {
			case flag.IsType():
				tag = "conversion"
			case flag.IsBuiltin():
				tag = "builtin"
			default:
				tag = "call"
			}
			tally[tag]++
			if id, ok := call.Fun.(*ast.Ident); ok {
				loc := fs.Position(id.Pos())
				if !*sites && id.Name == "len" && filepath.Base(loc.Filename) == "encode.go" && loc.Line == 595 {
					fmt.Println(loc, tag)
				}
				decl := token.Position{}
				if tag == "call" {
					if obj, ok := facts.Uses[id].(*types.Func); ok && obj.Pkg() != nil && obj.Pkg().Path() == *path {
						tag = "local-function"
						tally[tag]++
						decl = fs.Position(obj.Pos())
					}
				}
				if *sites {
					fmt.Printf("%s\t%d\t%d\t%s\t%s\t%s\t%d\n", filepath.Base(loc.Filename),
						loc.Line, loc.Column, id.Name, tag, filepath.Base(decl.Filename), decl.Line)
				}
			}
			return true
		})
	}
	if !*sites {
		fmt.Println(len(files), tally)
	}
}
