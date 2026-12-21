"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const {createProject, inspect} = require("../../backends/typescript/calls.cjs");
const ts = require(process.argv[2]);
const mode = process.argv[3];
assert.equal(ts.version, "6.0.3");
assert.ok(["fresh", "versions", "invalidate"].includes(mode));

let service;
let previous = {};
let versions = new Map();
const host = {};
let diagnostics;

// Keep the production compiler host and selection rules for every arm.
function program(args, sources, generation) {
    const root = args.host.getCurrentDirectory();
    const changed = Object.keys({...previous, ...sources}).some(name =>
        (name in previous) !== (name in sources) ||
        (name.endsWith(".json") && previous[name] !== sources[name]));
    versions = new Map(Object.keys(sources).map(name => {
        const file = root + "/" + name;
        return [file, previous[name] === sources[name] ? versions.get(file) : String(generation)];
    }));
    previous = sources;
    return reuse(args, generation, name => versions.get(name) ?? "lib", changed);
}

function reuse({rootNames, options, host: capture}, generation, getScriptVersion, changed, reset = false) {
    if (reset) service?.cleanupSemanticCache();
    Object.assign(host, capture, {
        getScriptFileNames: () => rootNames,
        getCompilationSettings: () => options,
        getProjectVersion: () => String(generation),
        getScriptVersion,
        getScriptSnapshot(name) {
            const text = capture.readFile(name);
            return text === undefined ? undefined : ts.ScriptSnapshot.fromString(text);
        },
        hasInvalidatedResolutions: () => mode === "invalidate" && changed,
    });
    service ??= ts.createLanguageService(host);
    return service.getProgram();
}

function analyze(root, sources, generation) {
    return observe(root, Object.keys(sources).map(n => [n, false]), n => sources[n],
        args => mode === "fresh" ? ts.createProgram(args) : program(args, sources, generation));
}

function observe(root, entries, read, createProgram) {
    diagnostics = undefined;
    const api = Object.create(ts, {
        createProgram: {value: createProgram},
        getPreEmitDiagnostics: {value: p => diagnostics = ts.getPreEmitDiagnostics(p)},
    });
    const project = createProject(api, root, entries, read);
    const files = project.program.getSourceFiles().map(file => file.fileName).sort();
    assert.ok(files.every(name => project.standard(name) || project.files.has(name)), files);
    let calls = null;
    let error = null;
    try {
        calls = inspect(project).calls;
    } catch (e) {
        if (!/^(Unchecked project |Uncaptured module$)/.test(e.message)) throw e;
        error = e.message;
    }
    const issues = (diagnostics ?? ts.getPreEmitDiagnostics(project.program)).map(d => [
        d.file?.fileName, d.start, d.length, d.category, d.code,
        ts.flattenDiagnosticMessageText(d.messageText, "\n"),
    ]);
    diagnostics = undefined;
    return {files, calls, error, issues};
}

function memory() {
    global.gc();
    const {heapUsed, rss} = process.memoryUsage();
    return {heapUsed, rss};
}

async function replay() {
    const {root, frames} = JSON.parse(fs.readFileSync(0, "utf8"));
    const baseline = memory();
    const results = [];
    for (const [i, sources] of frames.entries()) {
        const start = performance.now();
        const evidence = analyze(root, sources, i + 1);
        results.push({ms: performance.now() - start, evidence});
        // Release V8's per-turn references as a request loop would.
        await new Promise(resolve => setImmediate(resolve));
    }
    const retained = memory();
    service?.dispose();
    process.stdout.write(JSON.stringify({baseline, results, retained}));
}

if (require.main === module) replay();
module.exports = {analyze, memory, observe, reuse};
