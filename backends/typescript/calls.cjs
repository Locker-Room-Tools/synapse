"use strict";

const {readFileSync, readSync, writeFileSync} = require("node:fs");
const path = require("node:path").posix;

function createProject(ts, root, entriesByPath, read) {
    // Resolve the whole compilation against one immutable capture, including negative lookups.
    const files = new Map();
    const directories = new Map();
    function directory(name) {
        if (!directories.has(name)) {
            directories.set(name, {files: [], directories: []});
            if (name !== root) directory(path.dirname(name)).directories.push(path.basename(name));
        }
        return directories.get(name);
    }
    for (const [file, isDirectory] of entriesByPath) {
        const name = ts.getNormalizedAbsolutePath(file, root);
        if (name !== root + "/" + file || file.includes("\\")) throw Error("Invalid input path");
        if (isDirectory) {
            directory(name);
            continue;
        }
        files.set(name, file);
        directory(path.dirname(name)).files.push(path.basename(name));
    }

    const dependency = name => name.slice(root.length + 1).split("/").includes("node_modules");
    if ([...files.keys()].some(dependency) && !files.has(root + "/package.json")) {
        throw Error("Missing root package boundary");
    }

    const lib = path.dirname(ts.getDefaultLibFilePath({}).replaceAll("\\", "/"));
    const standard = name => path.dirname(name) === lib && /^lib[.\w-]*\.d\.ts$/.test(path.basename(name));
    const entries = name => directories.get(name) ?? {files: [], directories: []};
    const host = {
        getCurrentDirectory: () => root,
        useCaseSensitiveFileNames: true,
        fileExists: name => files.has(name) || (standard(name) && ts.sys.fileExists(name)),
        readFile(name) {
            if (standard(name)) return ts.sys.readFile(name);
            if (files.has(name)) return read(files.get(name)).replace(/^\uFEFF/, "");
        },
        directoryExists: name => directories.has(name) || name === lib,
        getDirectories: name => entries(name).directories,
        readDirectory: (name, extensions, excludes, includes, depth) =>
            ts.matchFiles(name, extensions, excludes, includes, true, root, depth, entries, x => x),
        onUnRecoverableConfigFileDiagnostic: d => { throw Error(String(d.code)); },
    };
    const configs = ["tsconfig.json", "jsconfig.json"].filter(name => files.has(root + "/" + name));
    if (configs.length !== 1) throw Error("Expected one root configuration");
    const config = ts.getParsedCommandLineOfConfigFile(root + "/" + configs[0], {noEmit: true}, host);
    const opts = config.options;
    const includes = opts.configFile.configFileSpecs.validatedIncludeSpecs ?? [];
    const paths = Object.values(opts.paths ?? {}).flat();
    function local(name, base = root) {
        const absolute = ts.getNormalizedAbsolutePath(name, base);
        return absolute === root || absolute.startsWith(root + "/");
    }
    const localJs = [...files.keys()].some(name => name.endsWith(".js") && !dependency(name));
    if (config.errors.length || config.projectReferences?.length || opts.noCheck ||
        ((configs[0] === "jsconfig.json" || localJs || opts.allowJs) && !(opts.allowJs && opts.checkJs)) ||
        opts.types?.length || opts.typeRoots || opts.plugins?.length ||
        !config.fileNames.every(name => files.has(name)) || !includes.every(name => local(name)) ||
        ![opts.baseUrl, opts.rootDir, ...(opts.rootDirs ?? [])].every(name => !name || local(name)) ||
        !paths.every(name => local(name, opts.baseUrl ?? opts.pathsBasePath))) {
        throw Error("Unsupported or invalid project");
    }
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
    return {ts, root, files, dependency, standard, program};
}

function inspect({ts, root, files, dependency, standard, program}, info = false) {
    program.forEachResolvedModule(({resolvedModule}) => {
        const name = resolvedModule?.resolvedFileName;
        if (!files.has(name)) throw Error("Uncaptured module");
        if (dependency(name) && !program.getSourceFile(name)?.isDeclarationFile) {
            throw Error("Expected package declarations");
        }
    });
    for (const file of program.getSourceFiles()) {
        if (standard(file.fileName)) continue;
        if (file.fileName.endsWith(".js") && file.checkJsDirective?.enabled === false) {
            throw Error("Unchecked JavaScript file");
        }
        if (dependency(file.fileName) && !file.isDeclarationFile) throw Error("Package implementation");
        if (file.typeReferenceDirectives.length || file.referencedFiles.some(ref =>
            !files.has(ts.resolveTripleslashReference(ref.fileName, file.fileName)))) {
            throw Error("Uncaptured reference");
        }
    }
    if (program.getOptionsDiagnostics().some(d => d.category === ts.DiagnosticCategory.Error)) {
        throw Error("Invalid compiler options");
    }
    if (info) return "synapse-typescript/2";
    const errors = ts.getPreEmitDiagnostics(program).filter(d => d.category === ts.DiagnosticCategory.Error);
    if (errors.length) throw Error("Unchecked project " + errors.map(d => d.code));

    const checker = program.getTypeChecker();
    function span(node) {
        const source = node.getSourceFile();
        return {file: source.fileName.slice(root.length + 1), start: node.getStart(source),
                end: node.end, text: node.getText(source)};
    }
    function direct(call, name) {
        const owner = ts.findAncestor(call.parent, n => ts.isFunctionLike(n) || ts.isClassLike(n));
        if (!owner || !ts.isFunctionDeclaration(owner) || !owner.name || !owner.body ||
            !ts.isSourceFile(owner.parent) || call.pos < owner.body.pos) return;
        const selected = checker.getResolvedSignature(call)?.getDeclaration();
        if (!selected) return;
        let symbol = checker.getSymbolAtLocation(name);
        if (symbol?.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
        if (ts.isPropertyAccessExpression(call.expression)) {
            const receiver = call.expression.expression;
            if (!ts.isIdentifier(receiver)) return;
            if (ts.isMethodDeclaration(selected)) {
                const cls = selected.parent;
                const type = checker.getTypeAtLocation(receiver);
                if (!ts.isClassDeclaration(cls) || !cls.name || !ts.isSourceFile(cls.parent) ||
                    !type.isClass() || type.symbol !== checker.getSymbolAtLocation(cls.name) ||
                    !selected.body || !ts.isIdentifier(selected.name) ||
                    symbol?.declarations?.length !== 1 || symbol.declarations[0] !== selected) return;
                // Older readers see only the site. A declaration cannot prove dispatch.
                return {declaration: {owner: span(owner.name), target: span(selected.name)}};
            }
            if (!checker.getSymbolAtLocation(receiver)?.declarations?.some(ts.isNamespaceImport)) return;
        }
        if (ts.isArrowFunction(selected)) {
            const binding = selected.parent;
            if (!ts.isVariableDeclaration(binding) || binding.initializer !== selected ||
                !ts.isIdentifier(binding.name) || symbol?.valueDeclaration !== binding ||
                !ts.isVariableDeclarationList(binding.parent) || !(binding.parent.flags & ts.NodeFlags.Const) ||
                !ts.isVariableStatement(binding.parent.parent) ||
                !ts.isSourceFile(binding.parent.parent.parent)) return;
            return {owner: span(owner.name), target: span(binding.name)};
        }
        if (!ts.isFunctionDeclaration(selected) || !symbol?.declarations?.includes(selected)) return;
        const bodies = symbol.declarations.filter(d => ts.isFunctionDeclaration(d) && d.body);
        const [target] = bodies;
        if (bodies.length !== 1 || !target.name || !ts.isSourceFile(target.parent) ||
            target.getSourceFile().isDeclarationFile) return;
        return {owner: span(owner.name), target: span(target.name)};
    }

    const calls = [];
    function visit(node) {
        if (ts.isCallExpression(node)) {
            const name = ts.isPropertyAccessExpression(node.expression) ? node.expression.name : node.expression;
            if (ts.isIdentifier(name)) calls.push({site: span(name), ...direct(node, name)});
        }
        ts.forEachChild(node, visit);
    }
    const programFiles = [];
    for (const file of program.getSourceFiles()) {
        if (standard(file.fileName)) continue;
        const name = files.get(file.fileName);
        if (!name) throw Error("Uncaptured program file");
        programFiles.push(name);
        if (!file.isDeclarationFile) visit(file);
    }
    return {version: ts.version, calls, programFiles: programFiles.sort()};
}

module.exports = {createProject, inspect};

// The parent supplies one JSON line per request. Never open project paths here.
function receive() {
    const parts = [];
    for (;;) {
        const buf = Buffer.allocUnsafe(65536);
        const n = readSync(0, buf, 0, buf.length, null);
        if (!n) throw Error("Missing input");
        parts.push(buf.subarray(0, n));
        if (buf[n - 1] === 10) return JSON.parse(Buffer.concat(parts).toString("utf8"));
    }
}

function discover(ts) {
    const {root, version, tree} = receive();
    if (ts.version !== version) throw Error("Unexpected TypeScript version");
    const cache = new Map();
    function read(name) {
        if (!cache.has(name)) {
            writeFileSync(1, JSON.stringify({read: name}) + "\n");
            cache.set(name, receive());
        }
        return cache.get(name);
    }
    if (tree["package.json"] === false) read("package.json");
    let result;
    try {
        result = inspect(createProject(ts, root, Object.entries(tree), read));
    } catch (error) {
        writeFileSync(1, JSON.stringify({error: error.message}) + "\n");
        return;
    }
    const payload = Buffer.from(JSON.stringify(result));
    writeFileSync(1, JSON.stringify({size: payload.length}) + "\n");
    writeFileSync(1, payload);
}

if (require.main === module) {
    const ts = require(process.argv[2]);
    if (process.argv[3] === "--discover-info") {
        process.stdout.write("synapse-typescript/discover/1 " + ts.version);
        return;
    }
    if (process.argv[3] === "--discover") {
        discover(ts);
        return;
    }
    const {version, sources, root} = JSON.parse(readFileSync(0, "utf8"));
    if (ts.version !== version) throw Error("Unexpected TypeScript version");
    const names = Object.keys(sources).map(name => {
        if (typeof sources[name] !== "string") throw Error("Invalid input text");
        return [name, false];
    });
    const project = createProject(ts, root, names, name => sources[name]);
    const info = process.argv[3] === "--info";
    const result = inspect(project, info);
    process.stdout.write(info ? result : JSON.stringify(result));
}
