const LABELS = { pdf: 'PDF', pptx: 'PPT', docx: 'DOC', md: 'MD', txt: 'TXT' }

/** A small coloured tag with the file type, so PDFs, slides and notes are easy to tell apart. */
export default function TypeBadge({ type }) {
  const known = type in LABELS
  return (
    <span className={`type-badge type-${known ? type : 'file'}`} aria-hidden="true">
      {LABELS[type] ?? 'FILE'}
    </span>
  )
}
