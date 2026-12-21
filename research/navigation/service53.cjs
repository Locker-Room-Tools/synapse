"use strict";

const assert = require("node:assert/strict");
const readline = require("node:readline");
const {analyze, memory} = require("./service52.cjs");
const root = process.argv[4];
assert.ok(["fresh", "invalidate"].includes(process.argv[3]));

// Test-only faults come from the driver, never from project files.
const lines = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
lines.on("line", line => {
    const {workspace, generation, sources, action} = JSON.parse(line);
    if (workspace !== root) {
        console.log(JSON.stringify({generation, rejected: true}));
        return;
    }
    if (action === "crash") process.exit(17);
    if (action === "block") {
        console.log(JSON.stringify({generation, blocked: true}));
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0);
    }
    if (action === "memory") {
        console.log(JSON.stringify({generation, ...memory()}));
        return;
    }
    const start = performance.now();
    const evidence = analyze(root, sources, generation);
    console.log(JSON.stringify({generation, ms: performance.now() - start, evidence}));
});
