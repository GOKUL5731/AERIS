// Only the selected File enters this module. It has no network or storage dependencies.
import { Unzip, UnzipInflate } from 'fflate'
import Papa from 'papaparse'
import Decimal from 'decimal.js'
import {parseRanking,rankRows} from './table-ranking.js'
Decimal.set({ precision: 60 })
const fail = (message) => {
  throw Error(message)
}
const key = (s) => s.trim().replace(/\s+/g, ' ').toLowerCase()
const text = (bytes) => new TextDecoder('utf-8', { fatal: true }).decode(bytes)
const maxRows = 10001,
  maxCells = 100000

function workbook(bytes, visibleOnly) {
  const parts = new Map()
  let remaining = 12 * 1024 ** 2,
    entries = 0
  const zip = new Unzip((file) => {
    if (++entries > 1024) fail('This workbook has too many parts.')
    if (
      !/^xl\/(?:workbook|styles|sharedStrings|worksheets\/sheet\d+)\.xml$|^xl\/_rels\/workbook\.xml\.rels$/.test(
        file.name,
      )
    )
      return
    if (file.originalSize > remaining) fail('Try a smaller workbook.')
    const chunks = []
    file.ondata = (error, chunk, final) => {
      if (error) fail('Cannot unpack this workbook.')
      remaining -= chunk.length
      if (remaining < 0) fail('Expanded workbook exceeds 12 MB.')
      chunks.push(chunk.slice())
      if (final) {
        const data = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0))
        let pos = 0
        for (const c of chunks) {
          data.set(c, pos)
          pos += c.length
        }
        if (parts.has(file.name)) fail('Repeated workbook part.')
        parts.set(file.name, data)
      }
    }
    file.start()
  })
  zip.register(UnzipInflate)
  for (let i = 0; i < bytes.length; i += 4096)
    zip.push(bytes.subarray(i, i + 4096), i + 4096 >= bytes.length)
  function xml(path) {
    if (!parts.has(path)) fail('Choose a standard Excel .xlsx workbook.')
    const source = text(parts.get(path))
    if (/<!DOCTYPE|<!ENTITY|<\?xml-stylesheet/i.test(source))
      fail('Unsupported XML in workbook.')
    const doc = new DOMParser().parseFromString(source, 'application/xml')
    if (doc.getElementsByTagName('parsererror').length)
      fail('Unreadable workbook XML.')
    return doc
  }
  const tags = (node, name) =>
    Array.from(node.getElementsByTagNameNS('*', name))
  const attr = (node, k) => node.getAttribute(k)
  const value = (node, tag) =>
    node.getElementsByTagNameNS('*', tag)[0]?.textContent ?? ''
  const book = xml('xl/workbook.xml')
  const rels = new Map(
    tags(xml('xl/_rels/workbook.xml.rels'), 'Relationship')
      .filter(
        (r) => !attr(r, 'TargetMode') || attr(r, 'TargetMode') === 'Internal',
      )
      .map((r) => [attr(r, 'Id'), attr(r, 'Target')]),
  )
  const sheets = tags(book, 'sheet').filter(
    (s) => !attr(s, 'state') || attr(s, 'state') === 'visible',
  )
  if (!sheets.length || sheets.length > 12)
    fail('Choose a workbook with 1 to 12 visible sheets.')
  if (
    new Set(sheets.map((s) => key(attr(s, 'name') || ''))).size !==
    sheets.length
  )
    fail('Choose a workbook with unique sheet names.')
  const strings = parts.has('xl/sharedStrings.xml')
    ? tags(xml('xl/sharedStrings.xml'), 'si').map((s) =>
        tags(s, 't')
          .map((t) => t.textContent)
          .join(''),
      )
    : []
  const dateStyles = new Set()
  if (parts.has('xl/styles.xml')) {
    const styles = xml('xl/styles.xml')
    const formats = new Map(
      tags(styles, 'numFmt').map((s) => [
        Number(attr(s, 'numFmtId')),
        attr(s, 'formatCode') || '',
      ]),
    )
    const stylesRoot = tags(styles, 'cellXfs')[0]
    if (stylesRoot)
      tags(stylesRoot, 'xf').forEach((s, i) => {
        const n = Number(attr(s, 'numFmtId'))
        if (
          (n >= 14 && n <= 17) ||
          n === 22 ||
          /[dy]/i.test(
            (formats.get(n) || '').replace(/"[^"]*"|\\.|\[[^\]]*\]/g, ''),
          )
        )
          dateStyles.add(i)
      })
  }
  const is1904 = /^(1|true)$/i.test(
    tags(book, 'workbookPr')[0]?.getAttribute('date1904'),
  )
  let cells = 0
  return sheets.map((s) => {
    const id =
      s.getAttributeNS(
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
        'id',
      ) || attr(s, 'r:id')
    const target = rels.get(id) || ''
    const doc = xml(target.startsWith('/') ? target.slice(1) : 'xl/' + target)
    const hidden = new Set()
    if (visibleOnly) for (const col of tags(doc, 'col')) {
      if (!/^(1|true)$/i.test(attr(col,'hidden'))) continue
      const first = Number(attr(col,'min')), last = Number(attr(col,'max'))
      if (!Number.isInteger(first) || first<1 || !Number.isInteger(last) || last<first)
        fail('Unsupported hidden column range.')
      for(let n=first;n<=Math.min(64,last);n++) hidden.add(n-1)
    }
    const rows = []
    let unavailable = 0
    for (const row of tags(doc, 'row')) {
      if (visibleOnly && /^(1|true)$/i.test(attr(row,'hidden'))) continue
      if (rows.length >= maxRows) fail('Limit each sheet to 10,000 data rows.')
      const fields = []
      for (const cell of tags(row, 'c')) {
        const col = attr(cell, 'r')?.match(/^[A-Z]+/)?.[0]
        const i = col
          ? [...col].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1
          : fields.length
        if (i >= 64 || i < 0 || ++cells > maxCells)
          fail('Use at most 64 columns and 100,000 cells.')
        let v = value(cell, 'v')
        const type = attr(cell, 't')
        if (type === 'e' || (!v && tags(cell, 'f').length)) {
          unavailable++
          v = ''
        } else if (type === 's')
          v = strings[Number(v)] ?? fail('Unknown shared string.')
        else if (type === 'inlineStr')
          v = tags(cell, 't')
            .map((t) => t.textContent)
            .join('')
        else if (type === 'b') v = v === '1' ? 'TRUE' : 'FALSE'
        else if (
          (!type || type === 'n') &&
          v &&
          dateStyles.has(Number(attr(cell, 's')))
        ) {
          const days = Math.floor(Number(v))
          if (days >= 0 && days < 2957000)
            v = new Date(
              (days - (is1904 ? 24107 : days < 60 ? 25568 : 25569)) * 86400000,
            )
              .toISOString()
              .slice(0, 10)
        }
        fields[i] = v
      }
      rows.push(hidden.size ? Array.from(fields).filter((_,i)=>!hidden.has(i)) : fields)
    }
    return { name: attr(s, 'name'), rows, unavailable }
  })
}

function parse(bytes, ext, visibleOnly) {
  if (ext === 'xlsx') return workbook(bytes, visibleOnly)
  if (ext === 'json') {
    const records = JSON.parse(text(bytes))
    if (
      !Array.isArray(records) ||
      !records.length ||
      records.length >= maxRows ||
      records.some((r) => !r || typeof r !== 'object' || Array.isArray(r))
    )
      fail('Choose a JSON list of up to 10,000 flat records.')
    const headers = [...new Set(records.flatMap(Object.keys))]
    if (headers.length > 64 || headers.length * records.length > maxCells)
      fail('Too many cells for this phone.')
    const rows = records.map((r) =>
      headers.map((h) => {
        const item = Object.hasOwn(r, h) ? r[h] : null
        if (item != null && typeof item === 'object')
          fail('Nested JSON values are not supported.')
        if (
          typeof item === 'number' &&
          (!Number.isFinite(item) ||
            (Number.isInteger(item) && !Number.isSafeInteger(item)))
        )
          fail('Use text for large numbers.')
        return String(item ?? '')
      }),
    )
    return [{ name: 'Records', rows: [headers, ...rows] }]
  }
  if (!['csv', 'tsv'].includes(ext)) fail('Select XLSX, CSV, TSV or JSON.')
  const rows = []
  let cells = 0
  Papa.parse(text(bytes), {
    delimiter: ext === 'tsv' ? '\t' : ',',
    skipEmptyLines: 'greedy',
    step({ data, errors }) {
      if (errors.length) fail('Check the quotes in this file.')
      if (
        rows.length >= maxRows ||
        data.length > 64 ||
        (cells += data.length) > maxCells
      )
        fail('Use up to 10,000 rows, 64 columns and 100,000 cells.')
      rows.push(data)
    },
  })
  return [{ name: 'Data', rows }]
}

function prepare({ name, rows, unavailable = 0 }) {
  const clean = rows.filter((r) => r.some((v) => v?.trim()))
  if (clean.length < 2) return
  const headers = Array.from(clean.shift(), (v) => v?.trim() || '')
  const keys = headers.map(key)
  if (keys.includes('') || new Set(keys).size !== keys.length)
    fail('Use unique, nonempty headings on ' + name + '.')
  if (clean.length * headers.length > maxCells)
    fail('Too many rows or columns on ' + name + '.')
  const data = clean.map((r) => {
    if (r.length > headers.length)
      fail('Extra cells without headings on ' + name + '.')
    return headers.map((_, i) => (r[i] || '').trim())
  })
  return { name, headers, keys, data, unavailable }
}

export async function readTables(file,visibleOnly=false) {
  if (file.size > 4 * 1024 ** 2) fail('Select a file up to 4 MB.')
  const bytes = new Uint8Array(await file.arrayBuffer())
  const tables = parse(bytes, file.name.split('.').pop().toLowerCase(),visibleOnly)
    .map(prepare)
    .filter(Boolean)
  if (!tables.length) fail('No visible tables with headers and data rows.')
  return tables
}

export async function openTable(file) {
  return session(await readTables(file))
}

function numeric(v) {
  if (
    v.length > 60 ||
    !/^[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d{1,3})?$/.test(v)
  )
    fail(
      'The calculation needs a numeric column. Mixed values are not treated as zero.',
    )
  return new Decimal(v)
}
function aggregate(op, items) {
  if (op === 'count') return new Decimal(items.length)
  if (op === 'missing') return new Decimal(items.filter((v) => !v).length)
  if (op === 'distinct') return new Decimal(new Set(items.filter(Boolean)).size)
  const values = items.filter(Boolean).map(numeric)
  if (!values.length) return null
  if (op === 'minimum' || op === 'maximum')
    return values.reduce((a, b) =>
      op === 'minimum' ? Decimal.min(a, b) : Decimal.max(a, b),
    )
  if (op === 'median') {
    values.sort((a, b) => a.cmp(b))
    const mid = values.length >> 1
    return values.length % 2
      ? values[mid]
      : values[mid].plus(values[mid - 1]).div(2)
  }
  const sum = values.reduce((a, b) => a.plus(b), new Decimal(0))
  return op === 'average' ? sum.div(values.length) : sum
}
function display(d) {
  if (!d) return 'No numeric values'
  if (d.abs().gte(1e15) || (!d.isZero() && d.abs().lt(0.000001)))
    return d.toSignificantDigits(12).toString()
  const [whole, fraction] = d.toDecimalPlaces(6).toFixed().split('.')
  return (
    whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') +
    (fraction ? '.' + fraction : '')
  )
}
function calculate(table, q) {
  const { name, keys, headers, data, unavailable } = table
  const col = (field) => {
    const i = keys.indexOf(field)
    if (i < 0)
      fail('Choose a column from ' + headers.join(', ').slice(0, 400) + '.')
    return i
  }
  const field = q.field ? col(q.field) : null
  const month = q.group === 'month' && !keys.includes('month')
  let group = q.group && !month ? col(q.group) : null
  if (month) {
    const dates = keys
      .map((_, i) => i)
      .filter(
        (i) =>
          data.some((r) => r[i]) &&
          data.every((r) => !r[i] || /^\d{4}-\d\d-\d\d(?:[ T].*)?$/.test(r[i])),
      )
    if (dates.length !== 1)
      fail('Use one date column in YYYY-MM-DD format to group by month.')
    group = dates[0]
  }
  const groups = new Map()
  const filter = q.condition ? col(q.condition[0]) : null
  let count = 0,
    missing = 0
  for (const row of data) {
    if (filter !== null) {
      const [, op, target] = q.condition,
        v = row[filter]
      if (['is', '=', 'equals'].includes(op)) {
        if (key(v) !== (target === 'blank' ? '' : target)) continue
      } else if (
        !v ||
        !(['above', '>'].includes(op)
          ? numeric(v).gt(numeric(target))
          : numeric(v).lt(numeric(target)))
      )
        continue
    }
    const category =
      group === null ? '' : month ? row[group].slice(0, 7) : row[group]
    const v = field === null ? '1' : row[field]
    if (!groups.has(category)) groups.set(category, [])
    groups.get(category).push(v)
    count++
    if (!v) missing++
  }
  if (!count) return { reply: 'No rows matched in ' + name + '.' }
  let results = [...groups].map(([label, items]) => [
    label,
    aggregate(q.op, items),
  ])
  if (q.rank) {
    const numbers = results.map((r) => r[1]).filter(Boolean)
    if (!numbers.length) fail('No numeric values matched.')
    const top = numbers.reduce((a, b) =>
      q.rank === 'highest' ? Decimal.max(a, b) : Decimal.min(a, b),
    )
    results = results.filter(([, n]) => n?.eq(top))
  }
  results.sort(([a], [b]) => a.localeCompare(b))
  const title =
    (q.rank ? q.rank + ' ' : '') +
    (q.op === 'count' ? 'row count' : q.op + ' · ' + headers[field]) +
    (q.group ? ' by ' + q.group : '')
  const lines = [name + ' · ' + title]
  const top = results.reduce(
    (peak, [, x]) => (x ? Decimal.max(peak, x.abs()) : peak),
    new Decimal(0),
  )
  const bars = []
  for (const [label, x] of results.slice(0, 20)) {
    const title = (label || '(blank)').slice(0, 80)
    if (q.group)
      bars.push({
        title,
        number: display(x),
        width: !x || top.isZero() ? 0 : x.abs().div(top).times(100).toNumber(),
        negative: x?.isNegative(),
      })
    else lines.push(display(x))
  }
  lines.push(count + ' matching rows · ' + missing + ' missing values')
  if (results.length > 20)
    lines.push('Showing the first 20 of ' + results.length + ' groups.')
  if (unavailable)
    lines.push(
      unavailable +
        ' unavailable Excel results on this sheet. Formulas were not run.',
    )
  return { reply: lines.join('\n'), bars }
}
function session(tables) {
  let previous, pending
  const names = tables.map((t) => t.name)
  const list = () => ({
    reply: 'Choose a sheet to see its columns.',
    choices: names,
  })
  const summary = (t) => ({
    reply:
      t.name +
      ' · ' +
      t.data.length +
      ' rows\n' +
      t.headers.join(', ').slice(0, 800) +
      (t.unavailable
        ? '\n' + t.unavailable + ' Excel results unavailable.'
        : ''),
  })
  return function ask(input) {
    let s = key(input)
      .replace(/[.?!]+$/, '')
      .replace(/^(?:hey )?(?:aeris|kai|mira)[, ]+/, '')
      .replace(/^(?:please |can you )/, '')
    let q, table
    const pick = s.match(
      /^(?:use sheet )?number (\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)$/,
    )
    if (pick || (pending && names.some((n) => key(n) === s))) {
      const label = pick ? pending?.names || names : names
      const idx = pick
        ? Number(pick[1]) ||
          'zero one two three four five six seven eight nine ten eleven twelve'
            .split(' ')
            .indexOf(pick[1])
        : 0
      table = tables.find((t) =>
        pick ? t.name === label[idx - 1] : key(t.name) === s,
      )
      if (!table) fail('Choose a sheet from the list.')
      q = pending?.q || { op: 'columns' }
    } else {
      pending = null
      if (/^(list|show) (?:the )?(sheets|worksheets|tables)$/.test(s)) {
        if (tables.length === 1) return summary(tables[0])
        pending = { names, q: { op: 'columns' } }
        return list()
      }
      const sheet = s.match(/ (?:on|in|from) (?:sheet|table) (.+)$/)
      if (sheet) {
        table = tables.find((t) => key(t.name) === sheet[1])
        if (!table) fail('Choose a sheet from ' + names.join(', ') + '.')
        s = s.slice(0, sheet.index)
      }
      q=parseRanking(s,previous)
      if(q){
        table=table||q.table
      }else{
        const where = s.match(/ where (.+?) (is|equals|=|above|below|>|<) (.+)$/)
        const condition = where?.slice(1)
        if (where) s = s.slice(0, where.index)
        if (previous && !previous.order) {
          const by = s.match(
            /^(?:break (?:that|it) down |group (?:it |that )?|now |what about )?by (.+)$/,
          )
          const rank = s.match(
            /^which (?:one )?(?:is|was) (?:the )?(highest|lowest)$/,
          )
          if (by) q = { ...previous, rank: null, group: by[1] }
          if (rank && previous.group) q = { ...previous, rank: rank[1] }
          if (
            /^(and|what about) (the )?(average|total)$/.test(s) &&
            previous.field
          )
            q = {
              ...previous,
              op: s.endsWith('total') ? 'sum' : 'average',
              rank: null,
            }
          if (condition && /^(now|and|same|what about)$/.test(s))
            q = { ...previous }
          if (q && !table) table = previous.table
        }
        s = s.replace(
          /^(?:show me |show |calculate |what is |what's |find )(?:the )?/,
          '',
        )
        const rank = s.match(
          /^which (.+?) (?:had|has) the (highest|lowest) (average |total )?(.+)$/,
        )
        if (rank)
          q = {
            group: rank[1],
            rank: rank[2],
            op: rank[3] === 'average ' ? 'average' : 'sum',
            field: rank[4],
          }
        const by = s.match(/ by (.+)$/)
        if (by) s = s.slice(0, by.index)
        if (/^(list )?columns$/.test(s)) q = { op: 'columns' }
        if (
          /^(count (rows|records)|how many (rows|records)( are there)?|row count)$/.test(
            s,
          )
        )
          q = { op: 'count', group: by?.[1] }
        const m = s.match(
          /^(total|sum|average|mean|median|min|max|minimum|maximum|count missing|count distinct)(?: of| for| in)? (.+)$/,
        )
        if (m)
          q = {
            op:
              {
                total: 'sum',
                mean: 'average',
                min: 'minimum',
                max: 'maximum',
                'count missing': 'missing',
                'count distinct': 'distinct',
              }[m[1]] || m[1],
            field: m[2],
            group: by?.[1],
          }
        if (!q)
          fail(
            'Try “Count rows”, “Total sales by region” or “Average sales where region is East”.',
          )
        if (condition) q.condition = condition
      }
    }
    if (!table) {
      const fields = [
        q.field,
        q.group === 'month' ? null : q.group,
        q.condition?.[0],
        ...(q.order||[]).map(([name])=>name),
        ...(q.filters||[]).map(([name])=>name),
      ].filter(Boolean)
      const matches = tables.filter((t) =>
        fields.every((field) => t.keys.includes(field)),
      )
      if (!matches.length)
        fail('No matching column. Choose List columns to see available fields.')
      if (matches.length > 1) {
        pending = { q, names: matches.map((t) => t.name) }
        return { reply: 'Which sheet should I use?', choices: pending.names }
      }
      table = matches[0]
    }
    pending = null
    if (q.op === 'columns') return summary(table)
    const result = q.order ? rankRows(table,q,numeric,key) : calculate(table, q)
    previous = { ...q, table }
    return result
  }
}
