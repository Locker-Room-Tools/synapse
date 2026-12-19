"use strict";

// One outstanding request at a time. Project bytes come exclusively from the parent.
const fs = require("node:fs");
const {createProject, inspect} = require("../../backends/typescript/calls.cjs");
const ts = require(process.argv[2]);
const send = value => fs.writeFileSync(1, JSON.stringify(value) + "\n");

function receive() {
    const parts = [];
    for (;;) {
        const buf = Buffer.allocUnsafe(65536);
        const size = fs.readSync(0, buf, 0, buf.length, null);
        if (!size) throw Error("Missing input");
        parts.push(buf.subarray(0, size));
        if (buf[size - 1] === 10) return JSON.parse(Buffer.concat(parts).toString("utf8"));
    }
}

const {root, version, tree} = receive();
if (ts.version !== version) throw Error("Unexpected TypeScript version");
const cache = new Map();
function read(name) {
    if (!cache.has(name)) {
        send({read: name});
        cache.set(name, receive());
    }
    return cache.get(name);
}

if (tree["package.json"] === false) read("package.json");
function analyze(names, lookup) {
    const project = createProject(ts, root, names, lookup);
    const {program, standard} = project;
    const selected = program.getSourceFiles().map(f => f.fileName).filter(name => !standard(name))
        .map(name => name.slice(root.length + 1)).sort();
    const diagnostics = ts.getPreEmitDiagnostics(program)
        .filter(d => d.category === ts.DiagnosticCategory.Error).map(d => d.code);
    let result;
    try {
        result = inspect(project);
    } catch (error) {
        result = {error: error.message};
    }
    return {selected, diagnostics, result};
}

const names = Object.entries(tree);
const live = analyze(names, read);
let missing = false;
function cached(name) {
    if (!cache.has(name)) {
        missing = true;
        throw Error("Uncaptured read");
    }
    return cache.get(name);
}
const assert = require("node:assert/strict");
assert.deepEqual(analyze(names, cached), live);
// The current adapter replays just the captured files. Require parity before using it.
if (!live.result.error) {
    assert.deepEqual(analyze([...cache.keys()].map(name => [name, false]), cached), live);
}
assert.ok(!missing);
send(live);
