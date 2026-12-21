"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const ts = require(process.argv[2]);
const {observe, reuse, memory} = require("./service52.cjs");
const root = process.argv[4];
assert.equal(process.argv[3], "invalidate");

// The parent waits for a reply before sending another line.
function receive() {
    const parts = [];
    for (;;) {
        const buf = Buffer.allocUnsafe(65536);
        const n = fs.readSync(0, buf, 0, buf.length, null);
        if (!n) throw Error("Input closed");
        parts.push(buf.subarray(0, n));
        if (buf[n - 1] === 10) return JSON.parse(Buffer.concat(parts).toString("utf8"));
    }
}

function step() {
    const {workspace, generation, sources: tree, action} = receive();
    assert.equal(workspace, root);
    const send = data => fs.writeFileSync(1, JSON.stringify({generation, ...data}) + "\n");
    if (action === "memory") {
        send(memory());
    } else {
        assert.ok(["fresh", "stamps", "renew", "reset"].includes(action));
        const entries = Object.entries(tree).map(([name, version]) => [name, version === ""]);
        const cache = new Map();
        function read(name) {
            if (!cache.has(name)) {
                send({read: name});
                cache.set(name, receive());
            }
            return cache.get(name);
        }
        if (tree["package.json"]) read("package.json");
        function version(name) {
            if (!name.startsWith(root + "/")) return "lib";
            return action === "renew" ? generation : tree[name.slice(root.length + 1)] ?? "missing";
        }
        const start = performance.now();
        const evidence = observe(root, entries, read, args => action === "fresh" ?
            ts.createProgram(args) : reuse(args, generation, version, true, action === "reset"));
        send({evidence, ms: performance.now() - start});
    }
    setImmediate(step);
}

step();
