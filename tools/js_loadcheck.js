// Usage: node tools/js_loadcheck.js addons/*/static/src/js/*.js
// Runs each Odoo JS module's top level with stub imports: catches load-time errors (white screen).
const fs = require("fs"), vm = require("vm");
let failed = 0;
for (const file of process.argv.slice(2)) {
    let src = fs.readFileSync(file, "utf8");
    const names = new Set();
    src = src.replace(/^import\s*\{([^}]*)\}\s*from\s*["'][^"']+["'];?/gm, (_, list) => {
        list.split(",").map((n) => n.trim().split(/\s+as\s+/).pop()).filter(Boolean).forEach((n) => names.add(n));
        return "";
    });
    src = src.replace(/^import\s+(\w+)\s+from\s*["'][^"']+["'];?/gm, (_, n) => { names.add(n); return ""; });
    src = src.replace(/^export\s+(default\s+)?/gm, "");
    const stub = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : stub), apply: () => stub, construct: () => stub });
    const ctx = { console, window: {}, navigator: {}, document: {}, setTimeout, clearTimeout };
    for (const n of names) ctx[n] = n === "Component" ? class {} : stub;
    try {
        vm.runInNewContext(src, ctx, { filename: file });
        console.log("ok  ", file);
    } catch (e) {
        failed++;
        console.log("FAIL", file, "->", e.message);
    }
}
process.exit(failed ? 1 : 0);
