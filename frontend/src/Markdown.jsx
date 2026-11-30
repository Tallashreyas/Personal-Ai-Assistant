import { useMemo, useState } from 'react'
import { highlight } from './highlight.js'
import { CheckIcon, CopyIcon } from './icons.jsx'

// A small, safe Markdown renderer for the model's answers: it builds React elements (never raw
// HTML) and copes with half-written text while an answer is still streaming in.

const FENCE = /^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/
const RULE = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/
const LIST_ITEM = /^(\s*)([-*+•]|\d{1,3}[.)])\s+(.*)$/
const QUOTE = /^\s{0,3}>\s?(.*)$/
const TABLE_DIVIDER = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/

// `code`, **bold**, __bold__, *italic*, _italic_, [text](https://...) and bare https:// links.
const INLINE =
  /(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)|\*\*(?=\S)([\s\S]*?\S)\*\*|__(?=\S)([\s\S]*?\S)__|\*(?=[^\s*])([^*\n]*?[^\s*])\*|(?<![\w])_(?=[^\s_])([^_\n]*?[^\s_])_(?![\w])|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()]*[^\s<>().,;:!?'"])/g

function splitRow(line) {
  let row = line.trim()
  if (row.startsWith('|')) row = row.slice(1)
  if (row.endsWith('|')) row = row.slice(0, -1)
  return row.split('|').map((cell) => cell.trim())
}

// A header row followed by a divider row with the same number of cells (| --- | :-: |).
const isTableStart = (line, next) =>
  line.includes('|') && next !== undefined && TABLE_DIVIDER.test(next) && splitRow(next).length === splitRow(line).length

const startsBlock = (line, next) =>
  FENCE.test(line) || HEADING.test(line) || RULE.test(line) || LIST_ITEM.test(line) || QUOTE.test(line) ||
  isTableStart(line, next)

function cellAlign(divider) {
  const left = divider.startsWith(':')
  const right = divider.endsWith(':')
  return left && right ? 'center' : right ? 'right' : left ? 'left' : undefined
}

function nestList(items) {
  const root = { type: 'list', ordered: items[0].ordered, start: items[0].number, indent: items[0].indent, items: [] }
  const stack = [root]
  for (const item of items) {
    let level = stack[stack.length - 1]
    while (stack.length > 1 && item.indent < level.indent) {
      stack.pop()
      level = stack[stack.length - 1]
    }
    if (item.indent > level.indent && level.items.length) {
      const sublist = { type: 'list', ordered: item.ordered, start: item.number, indent: item.indent, items: [] }
      level.items[level.items.length - 1].children.push(sublist)
      stack.push(sublist)
      level = sublist
    }
    level.items.push({ text: item.text, children: [] })
  }
  return root
}

function parseList(lines, start) {
  const items = []
  let i = start
  let afterBlank = false
  while (i < lines.length) {
    const line = lines[i]
    const match = line.match(LIST_ITEM)
    if (match && !RULE.test(line)) {
      items.push({
        indent: match[1].replace(/\t/g, '    ').length,
        ordered: /\d/.test(match[2]),
        number: parseInt(match[2], 10) || 1,
        text: match[3],
      })
    } else if (!line.trim()) {
      const next = lines[i + 1]
      if (next === undefined || !(LIST_ITEM.test(next) || /^\s{2,}\S/.test(next))) break
    } else if (/^\s+\S/.test(line) || (!afterBlank && !startsBlock(line, lines[i + 1]))) {
      // Continuation of the item: indented, or a wrapped line straight after it.
      items[items.length - 1].text += `\n${line.trim()}`
    } else {
      break
    }
    afterBlank = !line.trim()
    i += 1
  }
  return { block: nestList(items), next: i }
}

function parseBlocks(text) {
  const lines = text.replace(/\r\n?/g, '\n').split('\n')
  const blocks = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    let match
    if (!line.trim()) {
      i += 1
    } else if ((match = line.match(FENCE))) {
      const closing = new RegExp(`^\\s{0,3}\\${match[1][0]}{${match[1].length},}\\s*$`)
      const body = []
      i += 1
      while (i < lines.length && !closing.test(lines[i])) body.push(lines[i++])
      i += 1 // closing fence (an unclosed fence runs to the end, e.g. while streaming)
      blocks.push({ type: 'code', lang: match[2], text: body.join('\n') })
    } else if ((match = line.match(HEADING))) {
      blocks.push({ type: 'heading', level: match[1].length, text: match[2] })
      i += 1
    } else if (RULE.test(line)) {
      blocks.push({ type: 'rule' })
      i += 1
    } else if (QUOTE.test(line)) {
      const body = []
      while (i < lines.length && QUOTE.test(lines[i])) body.push(lines[i++].match(QUOTE)[1])
      blocks.push({ type: 'quote', blocks: parseBlocks(body.join('\n')) })
    } else if (isTableStart(line, lines[i + 1])) {
      const header = splitRow(line)
      const align = splitRow(lines[i + 1]).map(cellAlign)
      i += 2
      const rows = []
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(splitRow(lines[i++]))
      blocks.push({ type: 'table', header, align, rows })
    } else if (LIST_ITEM.test(line)) {
      const { block, next } = parseList(lines, i)
      blocks.push(block)
      i = next
    } else {
      const body = [line]
      i += 1
      while (i < lines.length && lines[i].trim() && !startsBlock(lines[i], lines[i + 1])) body.push(lines[i++])
      blocks.push({ type: 'paragraph', text: body.join('\n') })
    }
  }
  return blocks
}

function inline(text, key) {
  const out = []
  let last = 0
  let n = 0
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const k = `${key}.${n++}`
    if (m[1]) out.push(<code key={k}>{m[2]}</code>)
    else if (m[3] !== undefined || m[4] !== undefined) out.push(<strong key={k}>{inline(m[3] ?? m[4], k)}</strong>)
    else if (m[5] !== undefined || m[6] !== undefined) out.push(<em key={k}>{inline(m[5] ?? m[6], k)}</em>)
    else if (m[7] !== undefined) {
      out.push(<a key={k} href={m[8]} target="_blank" rel="noreferrer noopener">{inline(m[7], k)}</a>)
    } else {
      out.push(<a key={k} href={m[9]} target="_blank" rel="noreferrer noopener">{m[9]}</a>)
    }
    last = m.index + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function lines(text, key) {
  return text.split('\n').flatMap((line, i) => (i ? [<br key={`${key}br${i}`} />] : []).concat(inline(line, `${key}l${i}`)))
}

function CodeBlock({ lang, text }) {
  const [copied, setCopied] = useState(false)
  const tokens = useMemo(() => highlight(text, lang), [text, lang])
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // Clipboard access can be blocked; the code can still be selected by hand.
    }
  }
  return (
    <div className="md-code">
      <div className="md-code-bar">
        <span className="md-code-lang">{lang || 'code'}</span>
        <button type="button" onClick={copy} aria-label={copied ? 'Copied' : 'Copy code'}>
          {copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre>
        <code>
          {tokens.map((token, i) => (token.type ? <span key={i} className={`tok-${token.type}`}>{token.text}</span> : token.text))}
        </code>
      </pre>
    </div>
  )
}

function List({ list, id }) {
  const Tag = list.ordered ? 'ol' : 'ul'
  return (
    <Tag start={list.ordered && list.start !== 1 ? list.start : undefined}>
      {list.items.map((item, j) => (
        <li key={j}>
          {lines(item.text, `${id}.${j}`)}
          {item.children.map((child, k) => <List key={k} list={child} id={`${id}.${j}.${k}`} />)}
        </li>
      ))}
    </Tag>
  )
}

function Block({ block, id }) {
  switch (block.type) {
    case 'heading': {
      const Tag = block.level <= 2 ? 'h3' : 'h4'
      return <Tag>{inline(block.text, id)}</Tag>
    }
    case 'rule':
      return <hr />
    case 'quote':
      return <blockquote>{block.blocks.map((b, j) => <Block key={j} block={b} id={`${id}.${j}`} />)}</blockquote>
    case 'code':
      return <CodeBlock lang={block.lang} text={block.text} />
    case 'list':
      return <List list={block} id={id} />
    case 'table':
      return (
        <div className="md-table">
          <table>
            <thead>
              <tr>
                {block.header.map((cell, j) => (
                  <th key={j} style={{ textAlign: block.align[j] }}>{inline(cell, `${id}.h${j}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r}>
                  {block.header.map((_, j) => (
                    <td key={j} style={{ textAlign: block.align[j] }}>{inline(row[j] ?? '', `${id}.${r}.${j}`)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    default:
      return <p>{lines(block.text, id)}</p>
  }
}

export default function Markdown({ text }) {
  const blocks = useMemo(() => parseBlocks(text || ''), [text])
  return (
    <div className="markdown">
      {blocks.map((block, i) => <Block key={i} block={block} id={`b${i}`} />)}
    </div>
  )
}
