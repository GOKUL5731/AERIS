// This file runs only inside QuickJS WASM. No Node objects are injected.
({modules, tests}) => {
  const records = [], discovered = []
  const own = (object, key) => Object.prototype.hasOwnProperty.call(object, key)
  const show = x => String(JSON.stringify(x)).slice(0, 120)
  function same(a, b) {
    if (Object.is(a, b)) return true
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object' ||
        Object.getPrototypeOf(a) !== Object.getPrototypeOf(b)) return false
    if (!(Array.isArray(a) || Object.getPrototypeOf(a) === Object.prototype))
      throw Error('Use plain objects and arrays for deep comparison')
    if (Array.isArray(a) && a.length !== b.length) return false
    return Object.keys(a).length === Object.keys(b).length &&
      Object.keys(a).every(k => own(b,k) && same(a[k], b[k]))
  }
  for (const file of tests) {
    const cache = Object.create(null), cases = [], group = []
    let calls, checks, failed, collecting = true
    function test(name, fn) {
      if (!collecting || typeof name !== 'string' || !name || name.length > 180 ||
          typeof fn !== 'function' || fn.length || fn.constructor.name !== 'Function')
        throw Error('Use named synchronous tests without fixtures')
      const id = file + '::' + [...group, name].join(' / ')
      if (discovered.includes(id) || discovered.length >= 100) throw Error('Duplicate or too many tests')
      discovered.push(id)
      cases.push({id, fn})
    }
    function describe(name, fn) {
      if (typeof name !== 'string' || fn.constructor.name !== 'Function') throw Error('Unsupported suite')
      group.push(name)
      try { if (fn()?.then) throw Error('Unsupported async suite') } finally { group.pop() }
    }
    function check(ok, msg) {
      checks++
      if (!ok) { failed = msg; throw Error(msg) }
    }
    const assert = x => check(Boolean(x), 'Expected a truthy value')
    assert.ok = assert.strict = assert
    assert.strictEqual = (a,b) => check(Object.is(a,b), 'Expected '+show(b)+', received '+show(a))
    assert.deepStrictEqual = (a,b) => check(same(a,b), 'Expected '+show(b)+', received '+show(a))
    assert.notStrictEqual = (a,b) => check(!Object.is(a,b), 'Unexpected '+show(a))
    const strict = Object.assign(x=>assert(x), assert, {equal:assert.strictEqual,deepEqual:assert.deepStrictEqual})
    strict.strict = assert.strict = strict
    const expect = x => ({
      toBe: y => assert.strictEqual(x,y),
      toEqual: y => assert.deepStrictEqual(x,y),
      toStrictEqual: y => assert.deepStrictEqual(x,y),
      toBeTruthy: () => assert(x),
      toBeFalsy: () => assert(!x)
    })
    Object.assign(test, {test, it:test, describe})
    function load(name) {
      if (own(cache,name)) return cache[name].exports
      if (!own(modules,name)) throw Error('Missing local module')
      const module = cache[name] = {exports:{}}
      function require(id) {
        if (id === 'node:assert/strict' || id === 'assert/strict') return strict
        if (id === 'node:assert' || id === 'assert') return assert
        if (id === 'node:test') return test
        if (id === 'vitest' || id === '@jest/globals') return {test, it:test, describe, expect}
        if (typeof id !== 'string' || !id.startsWith('.')) throw Error('Unsupported dependency: '+String(id))
        const parts = name.split('/').slice(0,-1)
        for (const part of id.split('/')) {
          if (part === '..') {
            if (!parts.length) throw Error('Outside project')
            parts.pop()
          } else if (part && part !== '.') parts.push(part)
        }
        const path = parts.join('/')
        const options = [path, path.replace(/\.js$/,'.ts')]
        for (const suffix of ['.js','.ts','.cjs','.mjs']) options.push(path+suffix, path+'/index'+suffix)
        const match = options.find(key=>own(modules,key))
        if (!match) throw Error('Missing local module '+id)
        return load(match)
      }
      const run = new Function('module','exports','require','__aerisVisit',modules[name])
      run(module,module.exports,require,index=>{
        if (calls && !calls.includes(index) && calls.length < 32) calls.push(index)
      })
      return module.exports
    }
    Object.assign(globalThis, {test, it:test, describe, expect})
    load(file)
    collecting = false
    if (!cases.length) throw Error('No supported tests in '+file)
    for (const {fn,id} of cases) {
      failed = null
      checks = 0
      calls = []
      try {
        const value = fn()
        if (value?.then) throw Error('Async tests are unsupported')
        if (failed) throw Error(failed)
        if (!checks) throw Error('No supported assertions ran')
        records.push({test:id,status:'pass'})
      } catch (e) {
        records.push({test:id,status:'fail',error:String(e).slice(0,250),calls})
      }
    }
  }
  return JSON.stringify({tests:records,discovered,ran:records.length})
}
