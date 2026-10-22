const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');
const source = fs.readFileSync('src/runtime/capability_router.ts', 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}});
const sandbox = {exports: {}};
vm.runInNewContext(compiled.outputText, sandbox);
const classify = sandbox.exports.classifyCommand;
for (const text of ['What is an image?', 'Explain Chrome extensions', 'Write about Python', 'How do I open Gmail?', 'Teach me video editing']) {
  assert.equal(classify(text).requires_edge, false, text);
}
for (const text of ['Open Chrome', 'Minimize all windows', 'Open Notepad and write about Python', 'Describe my screen']) {
  assert.equal(classify(text).requires_edge, true, text);
}
assert.equal(classify('Generate an image of a mountain').intent, 'cloud.media_generation');
console.log('10 routing cases passed');
