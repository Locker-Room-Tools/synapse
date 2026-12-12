// Independent compiler inventory. No VS Code build scripts or source are executed.
import ts = require("typescript");

declare const process: { argv: string[] };
const [, , directory, manifest, mode] = process.argv;
const workspace = mode === "--workspace-targets";
const expand = workspace || mode === "--targets";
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
if (workspace) {
    for (const path of ts.sys.readDirectory(root, [".ts"])) {
        if (!path.startsWith(root + "src/") && ts.sys.readFile(path)?.includes("registerSingleton")) {
            files.push(path);
        }
    }
}
// Include modules supplying arguments to registrations, without traversing
// every transitive dependency of the application.
function argumentModules(paths: string[]): Set<string> {
    const result = new Set<string>();
    for (const path of paths) {
        const text = ts.sys.readFile(path)!;
        if (!text.includes("registerSingleton")) continue;
        const source = ts.createSourceFile(path, text, ts.ScriptTarget.Latest);
        const imports = new Map<string, string>();
        const registrars = new Set(["registerSingleton"]);
        for (const statement of source.statements) {
            if (!ts.isImportDeclaration(statement) || !ts.isStringLiteral(statement.moduleSpecifier)) continue;
            const group = statement.importClause?.namedBindings;
            if (!group || !ts.isNamedImports(group)) continue;
            for (const spec of group.elements) {
                if (spec.propertyName?.text === "registerSingleton") registrars.add(spec.name.text);
                imports.set(spec.name.text, statement.moduleSpecifier.text);
            }
        }
        for (const statement of source.statements) {
            if (!ts.isExpressionStatement(statement)) continue;
            const call = statement.expression;
            if (!ts.isCallExpression(call) || !ts.isIdentifier(call.expression)
                || !registrars.has(call.expression.text)) continue;
            const [token, arg] = call.arguments;
            if (!arg) continue;
            const args = ts.isNewExpression(arg) ? [token, arg.expression, arg.arguments?.[0]] : [token, arg];
            for (const node of args) {
                if (!node || !ts.isIdentifier(node)) continue;
                const spec = imports.get(node.text);
                if (!spec || (!spec.startsWith("./") && !spec.startsWith("../"))) continue;
                const target = ts.resolveModuleName(spec, path, options, ts.sys).resolvedModule;
                if (target?.resolvedFileName.startsWith(root + "src/") && target.extension === ts.Extension.Ts) {
                    result.add(target.resolvedFileName);
                }
            }
        }
    }
    return result;
}

const options: ts.CompilerOptions = {
    module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
    noResolve: true, noLib: true, types: [],
};
if (expand) {
    const added = argumentModules(files);
    for (const file of added) if (!files.includes(file)) files.push(file);
}
const program = ts.createProgram(files, options);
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
    if (fn !== factory) return;
    let key = init.arguments[0];
    if (expand && ts.isIdentifier(key)) {
        const constant = value(key);
        if (!constant || !ts.isVariableDeclaration(constant) || !constant.initializer
            || !ts.isVariableDeclarationList(constant.parent)
            || !(constant.parent.flags & ts.NodeFlags.Const)) return;
        key = constant.initializer;
    }
    if (ts.isStringLiteral(key)) return location(declaration) + " " + key.text;
}

function classTarget(arg: ts.Expression): { shape: string; classSite: string | null } {
    if (ts.isClassExpression(arg)) return { shape: "inline", classSite: location(arg) };
    let ctor = arg;
    const wrapped = ts.isNewExpression(arg);
    if (wrapped) {
        const descriptor = value(arg.expression);
        const first = arg.arguments?.[0];
        if (!first || !descriptor || !ts.isClassDeclaration(descriptor)
            || descriptor.name?.text !== "SyncDescriptor"
            || descriptor.getSourceFile().fileName !== root + "src/vs/platform/instantiation/common/descriptors.ts") {
            return { shape: "unknown-wrapper", classSite: null };
        }
        ctor = first;
    }
    // Type assertions preserve the expression's value. Keep the cast visible.
    const asserted = ts.isAsExpression(ctor);
    while (ts.isAsExpression(ctor)) ctor = ctor.expression;
    const decl = ts.isIdentifier(ctor) ? value(ctor) : undefined;
    if (!decl || !ts.isClassDeclaration(decl) || !ts.isSourceFile(decl.parent)
        || decl.getSourceFile().isDeclarationFile || decl.modifiers?.some(
            m => m.kind === ts.SyntaxKind.DeclareKeyword || m.kind === ts.SyntaxKind.AbstractKeyword
        )) return { shape: "unknown", classSite: null };
    const scope = decl.parent === arg.getSourceFile() ? "local" : "imported";
    const shape = wrapped ? "descriptor" : asserted ? "asserted-" + scope : scope;
    return { shape, classSite: location(decl) };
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
        const binding = expand ? classTarget(arg) : undefined;
        rows.push({
            ...(binding && {
                ...binding, confirmed: canonical && !!target && !!binding.classSite && (!selected || matches),
            }),
            key, callSite: location(call), candidate: !!selected, registrar: canonical, implementation: matches,
            service: target ?? null, id: id.getText(), argument: arg.getText(),
            declaration: implementation ? location(implementation) : null,
        });
    }
}
if (pending.size) throw Error("Unmatched candidate coordinates " + [...pending.keys()].join(", "));
console.log(JSON.stringify({ compiler: ts.version, files: files.length, rows }));
