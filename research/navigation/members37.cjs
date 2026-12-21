"use strict";

// Inspect compiler choices independently of Synapse on a trusted temporary project.
const path = require("node:path");
const ts = require(process.argv[2]);
const root = process.cwd();
const options = process.argv[3] === "--emit-mode" ? {module: ts.ModuleKind.NodeNext} : {};
const config = ts.getParsedCommandLineOfConfigFile(path.join(root, "tsconfig.json"), options, {
    ...ts.sys,
    onUnRecoverableConfigFileDiagnostic(d) { throw Error(String(d.code)); },
});
if (ts.version !== "6.0.3" || config.errors.length) throw Error("Unexpected compiler or config");
const service = ts.createLanguageService({
    ...ts.sys,
    getCompilationSettings: () => config.options,
    getScriptFileNames: () => config.fileNames,
    getScriptVersion: () => "1",
    getScriptSnapshot(file) {
        const text = ts.sys.readFile(file);
        return text === undefined ? undefined : ts.ScriptSnapshot.fromString(text);
    },
    getDefaultLibFileName: ts.getDefaultLibFilePath,
});
const program = service.getProgram();
const errors = ts.getPreEmitDiagnostics(program).filter(d => d.category === ts.DiagnosticCategory.Error);
if (errors.length) throw Error("Compiler errors " + errors.map(d => d.code));
const checker = program.getTypeChecker();
function position(file, start) {
    const {line, character} = file.getLineAndCharacterOfPosition(start);
    return path.basename(file.fileName) + ":" + (line + 1) + ":" + (character + 1);
}
const rows = {};
function visit(node) {
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
        const {name, expression} = node.expression;
        if (["write", "flush", "next", "peek", "read"].includes(name.text)) {
            const file = name.getSourceFile();
            const decl = checker.getResolvedSignature(node)?.getDeclaration();
            const owner = ts.findAncestor(node, ts.isFunctionLike);
            const receiver = checker.getSymbolAtLocation(expression)?.valueDeclaration;
            const impl = service.getImplementationAtPosition(file.fileName, name.getStart()) ?? [];
            rows[position(file, name.getStart())] = {
                name: name.text,
                owner: owner?.name && position(file, owner.name.getStart()),
                receiver: receiver && ts.SyntaxKind[receiver.kind],
                selected: decl?.name && position(decl.getSourceFile(), decl.name.getStart()),
                implementations: impl.map(i => position(program.getSourceFile(i.fileName), i.textSpan.start)),
            };
        }
    }
    ts.forEachChild(node, visit);
}
for (const file of program.getSourceFiles()) if (!file.isDeclarationFile) visit(file);
process.stdout.write(JSON.stringify(rows));
service.dispose();
