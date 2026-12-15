import { useMemo, useState } from 'react'
import sample from './data/sample.json'
import type { ArchiveData } from './types/recording'
import { filterRecordings } from './services/search'
const data = sample as ArchiveData

export default function App() {
  const [query, setQuery] = useState('')
  const [people, setPeople] = useState<string[]>([])
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const results = useMemo(() => filterRecordings(data.recordings, data.people, {
    text: query, allPersonIds: people, anyPersonIds: [], excludedPersonIds: [],
    instrument: '', genre: '', recordingFrom: from ? Number(from) : null, recordingTo: to ? Number(to) : null,
  }), [query, people, from, to])
  const toggle = (id: string) => setPeople(old => old.includes(id) ? old.filter(x => x !== id) : [...old, id])
  return <main className="shell">
    <header className="hero"><p className="eyebrow">A HISTORICAL MUSIC REFERENCE</p><h1>Jazz Recording Archive</h1>
      <p className="subtitle">Explore jazz recordings, musicians, compositions and release history.</p></header>
    <section className="panel">
      <label htmlFor="query">Search recordings</label>
      <input id="query" value={query} onChange={e => setQuery(e.target.value)} placeholder="Song, musician, composer, album..." />
      <div className="filters"><div><label>Recording year from</label><input value={from} onChange={e => setFrom(e.target.value)} placeholder="e.g. 1930" /></div>
      <div><label>Recording year to</label><input value={to} onChange={e => setTo(e.target.value)} placeholder="e.g. 1965" /></div></div>
      <div className="people-filter"><label>Musicians (AND — every selected person must appear)</label>
        <div className="chips">{data.people.map(p => <button key={p.id} className={people.includes(p.id) ? 'chip selected' : 'chip'} onClick={() => toggle(p.id)}>{p.name}</button>)}</div>
        <p className="hint">The pilot sample is empty. Person search controls will populate when people are imported.</p></div>
    </section>
    <section className="results"><div className="results-heading"><h2>Recordings</h2><span>{results.length} results</span></div>
      {results.length === 0 ? <div className="empty">No curated recordings loaded yet. The import pipeline will populate this archive.</div> :
        results.map(r => <article className="record" key={r.id}><div><h3>{r.title}</h3>
          <p>{r.credits.map(c => data.people.find(p => p.id === c.personId)?.name).filter(Boolean).join(' · ')}</p>
          <small>Recorded: {r.recordingDate.display ?? 'Unknown'} · Earliest release: {r.earliestReleaseDate.display ?? 'Unknown'}</small></div>
          <span className="spotify">Spotify integration: later phase</span></article>)}
    </section><footer>Metadata-first pilot · Spotify matching not yet enabled</footer>
  </main>
}
