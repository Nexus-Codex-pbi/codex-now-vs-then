// Desk round 12 unit cases for src/textInk.ts hueKeptInk (owner ruling 2026-11-24, "keep green as a lighter shade").
// Transpiles production source in memory. FAIL exits 1, any other error exits 2. Usage: node tests/desk12-unit.cjs
const fs = require("fs"), path = require("path"), vm = require("vm"), ts = require("typescript");
const SRC = path.resolve(__dirname, "../src");
function load(file) {
    const code = ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText;
    const module = { exports: {} };
    const req = spec => spec.startsWith(".") ? load(path.resolve(path.dirname(file), spec) + ".ts") :
        spec === "powerbi-visuals-utils-colorutils" ? { hexToRGBString: () => "" } : require(spec);
    vm.runInContext(code, vm.createContext({ module, exports: module.exports, require: req, Math, Number, String, parseInt, RegExp }));
    return module.exports;
}
let ink, cr;
try {
    ink = load(path.join(SRC, "textInk.ts"));
    cr = load(path.join(SRC, "shared/colorHelpers.ts")).contrastRatio;
} catch (e) { console.log(`ERROR load: ${e.message}`); process.exit(2); }
const hsl = hex => {
    const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    const h = d === 0 ? 0 : mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [h * 60, (mx + mn) / 2];
};
const DARK = "#0d0d24", LIGHT = "#ffffff", cases = [];
const add = (name, fn) => cases.push([name, fn]);
add("green-on-dark-keeps-hue-lighter", () => {
    const c = ink.hueKeptInk("#2e7d32", "#f2f2f7", DARK);
    console.log(`    #2e7d32 on ${DARK} -> ${c} ${cr(c, DARK).toFixed(2)}:1, hue ${hsl("#2e7d32")[0].toFixed(1)} -> ${hsl(c)[0].toFixed(1)}`);
    return c !== "#2e7d32" && c !== "#f2f2f7" && cr(c, DARK) >= 4.5 && Math.abs(hsl(c)[0] - hsl("#2e7d32")[0]) < 2 && hsl(c)[1] > hsl("#2e7d32")[1];
});
add("red-on-dark-keeps-hue-lighter", () => {
    const c = ink.hueKeptInk("#c62828", "#f2f2f7", DARK);
    console.log(`    #c62828 on ${DARK} -> ${c} ${cr(c, DARK).toFixed(2)}:1`);
    return cr(c, DARK) >= 4.5 && Math.abs(hsl(c)[0] - hsl("#c62828")[0]) < 2 && hsl(c)[1] > hsl("#c62828")[1];
});
add("orange-that-reads-stays", () => ink.hueKeptInk("#e8a33d", "#f2f2f7", DARK) === "#e8a33d");
add("orange-on-light-darkens-hue-kept", () => {
    const c = ink.hueKeptInk("#e8a33d", "#242433", LIGHT);
    console.log(`    #e8a33d on ${LIGHT} -> ${c} ${cr(c, LIGHT).toFixed(2)}:1`);
    return cr(c, LIGHT) >= 4.5 && Math.abs(hsl(c)[0] - hsl("#e8a33d")[0]) < 2 && hsl(c)[1] < hsl("#e8a33d")[1];
});
add("near-neutral-navy-flips-to-forced-ink", () => ink.hueKeptInk("#101018", "#f2f2f7", DARK) === "#f2f2f7");
add("near-neutral-white-flips-to-forced-ink", () => ink.hueKeptInk("#f5f5f5", "#242433", LIGHT) === "#242433");
let failed = 0;
for (const [name, fn] of cases) {
    let ok;
    try { ok = fn(); } catch (e) { console.log(`ERROR ${name}: ${e.message}`); process.exit(2); }
    console.log(`${ok ? "PASS" : "FAIL"} ${name}`);
    if (!ok) failed++;
}
console.log(`DESK12-UNIT ${cases.length - failed}/${cases.length} checks passed; 0 harness errors`);
process.exit(failed ? 1 : 0);
