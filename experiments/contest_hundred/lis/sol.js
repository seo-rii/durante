// Length of a strictly increasing subsequence.
const fs = require("node:fs");
const [n, ...values] = fs.readFileSync(0, "utf8").trim().split(/\s+/).map(Number);
const tails = [];
for (const value of values) {
    let lo = 0;
    let hi = tails.length;
    while (lo < hi) {
        const mid = (lo + hi) >>> 1;
        if (tails[mid] < value) lo = mid + 1;
        else hi = mid;
    }
    tails[lo] = value;
}
console.log(tails.length);
