// Independent compiler inventory. No VS Code build scripts or source are executed.
import ts = require("typescript");

declare const process: { argv: string[] };
const [, , directory, manifest] = process.argv;
const root = ts.sys.resolvePath(directory) + "/";
type Candidate = {
    file: string;
    line: number;
    column: number;
    name: string;
    start: number;
    end: number;
};
const input: { sites: Candidate[] } = JSON.parse(ts.sys.readFile(manifest)!);
const pending = new Map(input.sites.map(s => [`${s.file}:${s.line}:${s.column}`, s]));
if (!pending.size || pending.size !== input.sites.length) throw Error("Empty or duplicate sites");

const files = ts.sys.readDirectory(root + "src", [".ts"]).filter(
    file => /registerSingleton|createDecorator|refineServiceDecorator|export\s*\{[^}]*\}\s*from/.test(ts.sys.readFile(file)!),
);
const program = ts.createProgram(files, {
    module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
    noResolve: true, noLib: true, types: [],
});
const checker = program.getTypeChecker();

function value(node: ts.Node): ts.Declaration | undefined {
    const symbol = checker.getSymbolAtLocation(node);
    if (!symbol) return;
    if (!(symbol.flags & ts.SymbolFlags.Alias)) return symbol.valueDeclaration;
    if (symbol.declarations?.some(ts.isTypeOnlyImportOrExportDeclaration)) return;
    return checker.getAliasedSymbol(symbol).valueDeclaration;
}

function platform(module: string, name: string): ts.FunctionDeclaration {
    const path = root + "src/vs/platform/instantiation/common/" + module + ".ts";
    for (const statement of program.getSourceFile(path)!.statements) {
        if (ts.isFunctionDeclaration(statement) && statement.name?.text === name && statement.body) {
            // A symbol's value declaration can be its first overload.
            const declaration = value(statement.name);
            if (declaration && ts.isFunctionDeclaration(declaration)) return declaration;
        }
    }
    throw Error("Missing canonical function " + name);
}

const registrar = platform("extensions", "registerSingleton");
const factory = platform("instantiation", "createDecorator");

function location(node: ts.Node): string {
    const source = node.getSourceFile();
    const line = source.getLineAndCharacterOfPosition(node.getStart()).line + 1;
    return source.fileName.slice(root.length) + ":" + line;
}

const refine = platform("instantiation", "refineServiceDecorator");

function service(node: ts.Expression, depth = 0): string | undefined {
    if (!ts.isIdentifier(node)) return;
    const declaration = value(node);
    if (!declaration || !ts.isVariableDeclaration(declaration)) return;
    const list = declaration.parent;
    if (!ts.isVariableDeclarationList(list) || !(list.flags & ts.NodeFlags.Const)) return;
    const init = declaration.initializer;
    if (!init || !ts.isCallExpression(init) || init.arguments.length !== 1) return;
    const fn = value(init.expression);
    if (fn === refine && depth < 2) {
        const base = service(init.arguments[0], depth + 1);
        return base && location(declaration) + " -> " + base;
    }
    if (fn === factory && ts.isStringLiteral(init.arguments[0])) {
        return location(declaration) + " " + init.arguments[0].text;
    }
}

const rows = [];
for (const source of program.getSourceFiles()) {
    if (source.isDeclarationFile) continue;
    for (const statement of source.statements) {
        if (!ts.isExpressionStatement(statement)) continue;
        const call = statement.expression;
        if (!ts.isCallExpression(call) || !ts.isIdentifier(call.expression)) continue;
        const [id, arg] = call.arguments;
        if (!arg) continue;
        const canonical = value(call.expression) === registrar;
        if (!canonical && call.expression.text !== "registerSingleton") continue;

        const pos = source.getLineAndCharacterOfPosition(arg.getStart());
        const prefix = source.text.slice(arg.getStart() - pos.character, arg.getStart());
        const key = location(arg) + ":" + (new TextEncoder().encode(prefix).length + 1);
        const selected = pending.get(key);
        pending.delete(key);
        const decl = ts.isIdentifier(arg) ? value(arg) : undefined;
        const implementation = decl && ts.isClassDeclaration(decl) && decl.parent === source
            ? decl : undefined;
        const matches = !!implementation && (!selected || (
            implementation.name?.text === selected.name
            && source.getLineAndCharacterOfPosition(implementation.getStart()).line + 1 === selected.start
            && source.getLineAndCharacterOfPosition(implementation.end).line + 1 === selected.end
        ));
        const target = service(id);
        rows.push({
            key, candidate: !!selected, registrar: canonical, implementation: matches,
            service: target ?? null, id: id.getText(), argument: arg.getText(),
            declaration: implementation ? location(implementation) : null,
        });
    }
}
if (pending.size) throw Error("Unmatched candidate coordinates " + [...pending.keys()].join(", "));
console.log(JSON.stringify({ compiler: ts.version, files: files.length, rows }));
