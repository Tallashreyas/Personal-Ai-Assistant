// The assistant's face: a small sphere of moving ink. Blue and cyan when it answers from your
// documents, amber and orange for general knowledge. It swirls faster while the assistant works.
export default function Orb({ mode = 'rag', size = 32, active = false, still = false, className = '' }) {
  const classes = ['orb', mode === 'llm' ? 'orb-general' : 'orb-docs']
  if (active) classes.push('is-active')
  else if (still) classes.push('is-still')
  if (className) classes.push(className)
  return (
    <span className={classes.join(' ')} style={{ '--orb-size': `${size}px` }} aria-hidden="true">
      <span className="orb-swirl orb-swirl-1" />
      <span className="orb-swirl orb-swirl-2" />
      <span className="orb-swirl orb-swirl-3" />
    </span>
  )
}
