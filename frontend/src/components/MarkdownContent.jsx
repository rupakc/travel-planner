// Shared lightweight Markdown renderer used by the Chat page and the Trip
// co-pilot drawer, so assistant answers render identically (headings, lists,
// tables, bold/italic/code/links) instead of showing raw markdown syntax.

export function MarkdownContent({ text }) {
  if (!text) return null
  // Ensure headings are always separated from following content by a blank line,
  // otherwise the block regex captures only the heading and silently drops the rest.
  const normalized = text.replace(/^(#{1,6} [^\n]+)\n(?!\n)/gm, '$1\n\n')
  const rawBlocks = normalized.split(/\n\n+/)
  return (
    <div className="space-y-2 prose-sm">
      {rawBlocks.map((block, i) => {
        const h3Match = block.match(/^### (.+)/)
        if (h3Match) return <h4 key={i} className="font-semibold text-slate-800 text-sm mt-1"><InlineMarkdown text={h3Match[1]} /></h4>
        const h2Match = block.match(/^## (.+)/)
        if (h2Match) return <h3 key={i} className="font-bold text-slate-800 text-base mt-2"><InlineMarkdown text={h2Match[1]} /></h3>
        const h1Match = block.match(/^# (.+)/)
        if (h1Match) return <h2 key={i} className="font-bold text-slate-800 text-lg mt-2"><InlineMarkdown text={h1Match[1]} /></h2>
        if (/^---+$/.test(block.trim())) return <hr key={i} className="border-gray-200 my-2" />
        const lines = block.split('\n')
        const tableLines = lines.filter(l => l.trim().startsWith('|'))
        if (tableLines.length >= 2) return <MarkdownTable key={i} lines={tableLines} />
        if (lines.every(l => /^[\s]*[-*] /.test(l) || l.trim() === '')) {
          return <ul key={i} className="list-disc list-inside space-y-1">{lines.filter(l => l.trim()).map((l, j) => <li key={j}><InlineMarkdown text={l.replace(/^[\s]*[-*] /, '')} /></li>)}</ul>
        }
        if (lines.every(l => /^[\s]*\d+[.)]\s/.test(l) || l.trim() === '')) {
          return <ol key={i} className="list-decimal list-inside space-y-1">{lines.filter(l => l.trim()).map((l, j) => <li key={j}><InlineMarkdown text={l.replace(/^[\s]*\d+[.)]\s/, '')} /></li>)}</ol>
        }
        return <p key={i} className="whitespace-pre-wrap"><InlineMarkdown text={block} /></p>
      })}
    </div>
  )
}

export function MarkdownTable({ lines }) {
  const parseRow = (line) => line.split('|').slice(1, -1).map(cell => cell.trim())
  const isSeparator = (line) => /^\|[\s-:|]+\|$/.test(line.trim())
  const headers = parseRow(lines[0])
  const dataLines = lines.filter((l, idx) => idx > 0 && !isSeparator(l))
  return (
    <div className="overflow-x-auto my-2">
      <table className="min-w-full text-xs border-collapse">
        <thead><tr className="bg-teal-50 border-b border-teal-200">{headers.map((h, i) => <th key={i} className="px-3 py-1.5 text-left font-semibold text-teal-800"><InlineMarkdown text={h} /></th>)}</tr></thead>
        <tbody>{dataLines.map((line, ri) => <tr key={ri} className={ri % 2 === 0 ? 'bg-white' : 'bg-gray-50'}>{parseRow(line).map((cell, ci) => <td key={ci} className="px-3 py-1.5 border-b border-gray-100"><InlineMarkdown text={cell} /></td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

export function InlineMarkdown({ text }) {
  const parts = text.split(/(\*\*.*?\*\*|`[^`]+`|\*[^*]+\*|\[([^\]]+)\]\(([^)]+)\))/g)
  const elements = []
  for (let i = 0; i < parts.length; i++) {
    const part = parts[i]
    if (!part) continue
    const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
    if (linkMatch) { elements.push(<a data-tid="chat.message-link" key={i} href={linkMatch[2]} target="_blank" rel="noopener noreferrer" className="text-teal-600 hover:text-teal-800 underline underline-offset-2">{linkMatch[1]}</a>); i += 2; continue }
    if (part.startsWith('**') && part.endsWith('**')) elements.push(<strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>)
    else if (part.startsWith('`') && part.endsWith('`')) elements.push(<code key={i} className="bg-gray-100 text-teal-700 px-1 py-0.5 rounded text-xs">{part.slice(1, -1)}</code>)
    else if (part.startsWith('*') && part.endsWith('*') && !part.startsWith('**')) elements.push(<em key={i}>{part.slice(1, -1)}</em>)
    else elements.push(<span key={i}>{part}</span>)
  }
  return <>{elements}</>
}

export default MarkdownContent
