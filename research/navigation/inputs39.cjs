"use strict";

// Disposable, trusted POSIX fixtures only. Keep the compiler outside the project.
const fs = require("node:fs");
const path = require("node:path").posix;
const assert = require("node:assert/strict");
const [compiler, root] = process.argv.slice(2);
const previous = JSON.parse(fs.readFileSync(0, "utf8"));
const limit = 2048;
let names = 0, bytes = 0;

function observe(op, relative) {
    let name = root, stat = fs.lstatSync(root);
    for (const part of relative ? relative.split("/") : []) {
        if (!part || part === "." || part === "..") throw Error("Invalid path");
        if (!stat?.isDirectory()) {
            stat = undefined;
            break;
        }
        name += "/" + part;
        stat = fs.lstatSync(name, {throwIfNoEntry: false});
        if (stat?.isSymbolicLink()) throw Error("Linked input");
    }
    if (op === "file") return !!stat?.isFile();
    if (op === "dir") return !!stat?.isDirectory();
    if (op === "read") {
        if (!stat?.isFile()) return null;
        if ((bytes += stat.size) > 8 * 1024 * 1024) throw Error("Byte limit");
        return new TextDecoder("utf8", {fatal: true, ignoreBOM: true}).decode(fs.readFileSync(name));
    }
    assert.equal(op, "list");
    const files = [], directories = [];
    if (stat?.isDirectory()) {
        const dir = fs.opendirSync(name);
        try {
            for (let item; (item = dir.readSync());) {
                if (++names > limit) throw Error("Listing limit");
                if (!item.isDirectory() && !item.isFile()) throw Error("Unsupported entry");
                (item.isDirectory() ? directories : files).push(item.name);
            }
        } finally {
            dir.closeSync();
        }
    }
    return {files: files.sort(), directories: directories.sort()};
}

if (previous) {
    const changed = previous.filter(([op, name, value]) =>
        JSON.stringify(observe(op, name)) !== JSON.stringify(value));
    process.stdout.write(JSON.stringify(changed.map(([op, name]) => [op, name])));
    return;
}

const ts = require(compiler);
assert.equal(ts.version, "6.0.3");
const lib = path.dirname(ts.getDefaultLibFilePath({}));
const standard = name => path.dirname(name) === lib && /^lib[.\w-]*\.d\.ts$/.test(path.basename(name));
const trace = new Map();

function compile(replay) {
    function lookup(op, name) {
        const relative = path.relative(root, name);
        if (relative === ".." || relative.startsWith("../")) {
            if (op === "list") return {files: [], directories: []};
            return op === "read" ? null : false;
        }
        const key = op + ":" + relative;
        if (!trace.has(key)) {
            if (replay) throw Error("Unrecorded lookup " + key);
            if (trace.size >= limit) throw Error("Probe limit");
            trace.set(key, [op, relative, observe(op, relative)]);
        }
        return trace.get(key)[2];
    }
    const entries = name => lookup("list", name);
    const host = {
        getCurrentDirectory: () => root,
        useCaseSensitiveFileNames: true,
        fileExists: name => standard(name) ? ts.sys.fileExists(name) : lookup("file", name),
        readFile: name => standard(name) ? ts.sys.readFile(name) :
            lookup("read", name)?.replace(/^\uFEFF/, ""),
        directoryExists: name => name === lib || lookup("dir", name),
        getDirectories: name => entries(name).directories,
        readDirectory: (name, extensions, excludes, includes, depth) =>
            ts.matchFiles(name, extensions, excludes, includes, true, root, depth, entries, x => x),
        onUnRecoverableConfigFileDiagnostic: d => { throw Error(String(d.code)); },
    };
    const config = ts.getParsedCommandLineOfConfigFile(root + "/tsconfig.json", {noEmit: true}, host);
    const program = ts.createProgram({
        rootNames: config.fileNames,
        options: config.options,
        host: {
            ...host,
            useCaseSensitiveFileNames: () => true,
            getCanonicalFileName: name => name,
            getDefaultLibFileName: options => lib + "/" + ts.getDefaultLibFileName(options),
            getNewLine: () => "\n",
            getSourceFile(name, options) {
                const text = host.readFile(name);
                if (text !== undefined) return ts.createSourceFile(name, text, options, true);
            },
            writeFile() { throw Error("Unexpected emit"); },
        },
    });
    const diagnostics = [...config.errors, ...ts.getPreEmitDiagnostics(program)]
        .filter(d => d.category === ts.DiagnosticCategory.Error)
        .map(d => [d.code, d.file?.fileName, d.start, d.length, ts.flattenDiagnosticMessageText(d.messageText, "\n")]);
    const selected = program.getSourceFiles().map(f => f.fileName).filter(n => !standard(n))
        .map(n => path.relative(root, n)).sort();
    // The fixture is fixed. Ask the checker for the declaration reached by entry's return.
    const client = program.getSourceFile(root + "/src/client.ts");
    const entry = client.statements[1];
    const call = entry.body.statements[0].expression;
    const target = program.getTypeChecker().getResolvedSignature(call).getDeclaration();
    assert.equal(target.getSourceFile(), client);
    return {selected, diagnostics, route: [entry.name.getStart(), call.getStart(), target.name.getStart()]};
}

const live = compile(false);
assert.deepEqual(compile(true), live);
const traceRows = [...trace.values()];
// The existing adapter requires a package boundary even if TypeScript stopped earlier.
if (!trace.has("read:package.json")) {
    if (trace.size >= limit) throw Error("Probe limit");
    traceRows.push(["read", "package.json", observe("read", "package.json")]);
}
process.stdout.write(JSON.stringify({...live, trace: traceRows, probes: trace.size, names, bytes}));
