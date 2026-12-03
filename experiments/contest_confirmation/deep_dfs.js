'use strict';

const fs = require('node:fs');
const tokens = fs.readFileSync(0, 'utf8').trim().split(/\s+/).map(Number);
const n = tokens[0];
const neighbors = Array.from({length: n + 1}, () => []);
for (let i = 1; i < tokens.length; i += 2) {
    const u = tokens[i], v = tokens[i + 1];
    neighbors[u].push(v);
    neighbors[v].push(u);
}

const parent = new Int32Array(n + 1);
const depth = new Int32Array(n + 1);
const order = [];
const stack = [1];
let maxDepth = 0;
while (stack.length) {
    const v = stack.pop();
    order.push(v);
    maxDepth = Math.max(maxDepth, depth[v]);
    for (const u of neighbors[v]) {
        if (u === parent[v]) continue;
        parent[u] = v;
        depth[u] = depth[v] + 1;
        stack.push(u);
    }
}

const size = new Int32Array(n + 1).fill(1);
const mod = 1_000_000_007;
let total = 0;
for (let i = order.length - 1; i >= 0; --i) {
    const v = order[i];
    total = (total + size[v] * v) % mod;
    if (v !== 1) size[parent[v]] += size[v];
}
console.log(maxDepth + ' ' + total);
