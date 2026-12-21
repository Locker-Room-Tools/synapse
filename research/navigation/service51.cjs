"use strict";

// Only for the generated native51 fixture. The service reads compiler libraries from disk.
const assert = require("node:assert/strict");
const path = require("node:path");
const ts = require(process.argv[2]);
assert.equal(ts.version, "6.0.3");
const root = process.cwd();
const file = path.join(root, "render.tsx");
const original = ts.sys.readFile(file);
const config = ts.getParsedCommandLineOfConfigFile(path.join(root, "tsconfig.json"), {}, {
    ...ts.sys,
    onUnRecoverableConfigFileDiagnostic: d => { throw Error(String(d.code)); },
});
assert.deepEqual(config.errors, []);
let text = original;
let version = 0;
const service = ts.createLanguageService({
    ...ts.sys,
    getCompilationSettings: () => config.options,
    getScriptFileNames: () => config.fileNames,
    getScriptVersion: name => String(name === file ? version : 0),
    getScriptSnapshot(name) {
        const source = name === file ? text : ts.sys.readFile(name);
        return source === undefined ? undefined : ts.ScriptSnapshot.fromString(source);
    },
    getDefaultLibFileName: ts.getDefaultLibFilePath,
});

function definition(token) {
    const pos = text.lastIndexOf(token);
    assert.ok(pos >= 0);
    return (service.getDefinitionAtPosition(file, pos) ?? []).map(d =>
        [path.basename(d.fileName), d.name, d.textSpan.start]);
}

for (const name of ["blue", "green", "missing", "blue"]) {
    text = original.replace("blue()", name + "()");
    version++;
    const errors = service.getSemanticDiagnostics(file).map(d => d.code);
    const target = definition(name + "()");
    assert.deepEqual(errors, name === "missing" ? [2304] : []);
    const leaf = ts.sys.readFile(path.join(root, "leaf.ts"));
    assert.deepEqual(target, name === "missing" ? [] : [["leaf.ts", name, leaf.indexOf(name)]]);
    for (const token of ["Card", "callback"]) {
        assert.deepEqual(definition(token), [["render.tsx", token, text.indexOf(token)]]);
    }
    console.log("Language Service", version, name, errors, target);
}
service.dispose();
