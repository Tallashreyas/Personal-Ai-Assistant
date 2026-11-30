// A small syntax highlighter for code in answers: comments, strings, numbers, keywords and
// function names in the languages a student meets most. It returns plain tokens (rendered as
// React text, never HTML) and copes with half-written code while an answer streams in.

const WORDS = {
  python:
    'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return self True try while with yield',
  js: 'async await break case catch class const continue debugger default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while yield interface type enum implements private public protected readonly',
  c: 'auto bool break case catch char class const constexpr continue default define delete do double else enum explicit extern false float for friend goto if include inline int long namespace new nullptr operator private protected public return short signed sizeof static struct switch template this throw true try typedef typename union unsigned using virtual void volatile while fn let mut impl pub use match loop func package var go defer chan map range',
  java: 'abstract boolean break byte case catch char class continue default do double else enum extends false final finally float for if implements import instanceof int interface long new null package private protected public return short static super switch synchronized this throw throws true try void volatile while var record',
  sql: 'add all alter and as asc avg between by case check column count create database default delete desc distinct drop else end exists foreign from full group having in index inner insert into is join key left like limit max min not null on or order outer primary references right select set sum table then union unique update values view when where with',
  shell: 'if then else elif fi for while do done case esac function return in echo export local cd set unset source exit pip python py git npm npx node cat ls mkdir rm cp mv',
  json: 'true false null',
}

const LANGUAGES = {
  python: ['python', 'py', 'python3', 'ipython', 'jupyter'],
  js: ['js', 'javascript', 'jsx', 'ts', 'typescript', 'tsx', 'node', 'mjs', 'cjs'],
  c: ['c', 'h', 'cpp', 'c++', 'cc', 'hpp', 'cxx', 'cs', 'csharp', 'c#', 'go', 'golang', 'rust', 'rs', 'kotlin', 'kt', 'swift', 'arduino'],
  java: ['java'],
  sql: ['sql', 'mysql', 'postgres', 'postgresql', 'sqlite', 'plsql', 'tsql'],
  shell: ['bash', 'sh', 'shell', 'zsh', 'console', 'terminal', 'powershell', 'ps1', 'ps', 'cmd', 'bat', 'batch'],
  json: ['json', 'jsonc'],
}

const FAMILY = Object.fromEntries(Object.entries(LANGUAGES).flatMap(([family, names]) => names.map((n) => [n, family])))

const COMMENTS = {
  python: String.raw`#.*`,
  shell: String.raw`#.*|(?<=^|\n)[ \t]*(?:rem|REM|::)(?:\s.*)?(?=\n|$)`,
  sql: String.raw`--.*|\/\*[\s\S]*?(?:\*\/|$)`,
  js: String.raw`\/\/.*|\/\*[\s\S]*?(?:\*\/|$)`,
  c: String.raw`\/\/.*|\/\*[\s\S]*?(?:\*\/|$)`,
  java: String.raw`\/\/.*|\/\*[\s\S]*?(?:\*\/|$)`,
  json: String.raw`\/\/.*`,
}

const STRINGS = {
  python: String.raw`[rbfuRBFU]{0,2}(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?)`,
  js: String.raw`\x60(?:[^\x60\\]|\\[\s\S])*\x60?|"(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?`,
  default: String.raw`"(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?`,
}

const NUMBER = String.raw`\b(?:0[xX][\da-fA-F_]+|0[bB][01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[a-zA-Z]{0,2}\b`

const CALL = /\s*\(/y // a name followed by "(" is a function call or definition
const cache = new Map()

function tokenizer(family) {
  if (!cache.has(family)) {
    const parts = [
      `(?<com>${COMMENTS[family]})`,
      `(?<str>${STRINGS[family] ?? STRINGS.default})`,
      family === 'python' || family === 'java' ? String.raw`(?<deco>@[\w.]+)` : null,
      `(?<num>${NUMBER})`,
      String.raw`(?<word>[A-Za-z_$][\w$]*)`,
    ].filter(Boolean)
    cache.set(family, {
      pattern: new RegExp(parts.join('|'), 'g'),
      words: new Set(WORDS[family].split(' ').map((w) => (family === 'sql' ? w.toLowerCase() : w))),
    })
  }
  return cache.get(family)
}

export const languageFamily = (lang) => FAMILY[String(lang || '').toLowerCase()] ?? null

/** [{type, text}] where type is one of com, str, num, kw, fn, deco, or null for plain text. */
export function highlight(code, lang) {
  const family = languageFamily(lang)
  if (!family || code.length > 40000) return [{ type: null, text: code }]
  const { pattern, words } = tokenizer(family)
  const tokens = []
  let last = 0
  const push = (type, text) => {
    if (!text) return
    const previous = tokens[tokens.length - 1]
    if (previous && previous.type === type) previous.text += text
    else tokens.push({ type, text })
  }
  for (const match of code.matchAll(pattern)) {
    if (!match[0]) continue
    push(null, code.slice(last, match.index))
    const g = match.groups
    let type = null
    if (g.com !== undefined) type = 'com'
    else if (g.str !== undefined) type = 'str'
    else if (g.deco !== undefined) type = 'deco'
    else if (g.num !== undefined) type = 'num'
    else if (words.has(family === 'sql' ? g.word.toLowerCase() : g.word)) type = 'kw'
    last = match.index + match[0].length
    if (type === null && g.word !== undefined && family !== 'json') {
      CALL.lastIndex = last
      if (CALL.test(code)) type = 'fn'
    }
    push(type, match[0])
  }
  push(null, code.slice(last))
  return tokens
}
