const fs = require("node:fs");

if (fs.readFileSync(0, "utf8").startsWith("e")) {
    throw new Error("intentional verdict fixture");
}

const arena = Buffer.alloc(192 * 1024 * 1024, 7);
setTimeout(() => {
    if (arena[arena.length - 1] !== 7) {
        throw new Error("allocation did not remain resident");
    }
}, 250);
