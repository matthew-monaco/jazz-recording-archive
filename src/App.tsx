import { useMemo, useState } from 'react'
import archive from './data/archive.json'
import type { ArchiveData, Person, Recording } from './types/recording'
import { filterRecordings } from './services/search'

const data = archive as ArchiveData
function personLabel(p: Person): string {
  const birth = p.birthDate?.match(/^\d{4}/)?.[0]
  const death = p.deathDate?.match(/^\d{4}/)?.[0]
  if (birth && death) return p.name + ' (' + birth + '–' + death + ')'
  if (birth) return p.name + ' (' + birth + '-)'
  if (death) return p.name + ' (–' + death + ')'
  return p.name
}
function creditsFor(r: Recording, people: Person[]) {
  const byId = new Map(people.map(p => [p.id, p]))
  const grouped = new Map<string, { person: Person; roles: Set<string>; instruments: Set<string>; candidate: boolean }>()
  for (const c of r.credits) {
    const p = byId.get(c.personId)
    if (!p) continue
    const item = grouped.get(c.personId) ?? { person: p, roles: new Set<string>(), instruments: new Set<string>(), candidate: false }
    item.roles.add(c.role.replace(/_/g, ' '))
    c.instruments.forEach(x => item.instruments.add(x))
    if (c.status === 'candidate') item.candidate = true
    grouped.set(c.personId, item)
  }
  return [...grouped.values()].map(x => ({ name: personLabel(x.person), roles: [...x.roles].join(', '), instruments: [...x.instruments].join(', '), candidate: x.candidate }))
}

export default function App() {
  const [songTitle, setSongTitle] = useState('')
  const [composerQuery, setComposerQuery] = useState('')
  const [lyricistQuery, setLyricistQuery] = useState('')
  const [performerQuery, setPerformerQuery] = useState('')
  const [selectedPersonId, setSelectedPersonId] = useState('')
  const [andPeople, setAndPeople] = useState<string[]>([])
  const [orPeople, setOrPeople] = useState<string[]>([])
  const [notPeople, setNotPeople] = useState<string[]>([])
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [instrument, setInstrument] = useState('')
  const [expanded, setExpanded] = useState<string[]>([])
  const [spotifyExpanded, setSpotifyExpanded] = useState<string[]>([])
  const peopleById = useMemo(() => new Map(data.people.map(p => [p.id, p])), [])
  const suggestions = useMemo(() => {
    const q = performerQuery.trim().toLocaleLowerCase()
    const performerIds = new Set(data.recordings.flatMap(r => r.credits.filter(c => ['artist_credit','instrument','vocal','performer','recording'].includes(c.role.toLocaleLowerCase())).map(c => c.personId)))
    return q ? data.people.filter(p => performerIds.has(p.id) && [p.name, ...p.aliases].some(n => n.toLocaleLowerCase().includes(q))).sort((a,b) => a.name.localeCompare(b.name)).slice(0,12) : []
  }, [performerQuery])
  const instruments = useMemo(() => [...new Set(data.recordings.flatMap(r => r.credits.flatMap(c => c.instruments)))].sort(), [])
  const results = useMemo(() => filterRecordings(data.recordings, data.people, {
    songTitle, composer: composerQuery, lyricist: lyricistQuery, performer: performerQuery, allPersonIds: andPeople, anyPersonIds: orPeople, excludedPersonIds: notPeople,
    instrument, genre: '', recordingFrom: from ? Number(from) : null, recordingTo: to ? Number(to) : null,
  }), [songTitle,composerQuery,lyricistQuery,performerQuery,andPeople,orPeople,notPeople,instrument,from,to])
  const addPerson = (group: 'and'|'or'|'not') => {
    if (!selectedPersonId) return
    const setter = group === 'and' ? setAndPeople : group === 'or' ? setOrPeople : setNotPeople
    setter(old => old.includes(selectedPersonId) ? old : [...old, selectedPersonId])
    setPerformerQuery(''); setSelectedPersonId('')
  }
  const removePerson = (group: 'and'|'or'|'not', id: string) => {
    const setter = group === 'and' ? setAndPeople : group === 'or' ? setOrPeople : setNotPeople
    setter(old => old.filter(x => x !== id))
  }
  const personGroup = (title: string, ids: string[], group: 'and'|'or'|'not') => <div className="person-group">
    <strong>{title}</strong><div className="chips">{ids.length ? ids.map(id => <button className="chip selected" key={id} onClick={() => removePerson(group,id)}>{peopleById.get(id) ? personLabel(peopleById.get(id)!) : id} ×</button>) : <span className="muted">None selected</span>}</div>
  </div>
  const toggleExpanded = (id: string) => setExpanded(old => old.includes(id) ? old.filter(x => x !== id) : [...old,id])

  return <main className="shell">
    <header className="hero"><p className="eyebrow">A HISTORICAL MUSIC REFERENCE</p><h1>Jazz Recording Archive</h1>
      <p className="subtitle">Explore recordings, musicians, compositions and release history.</p>
      <div className="dataset-note"><strong>Working dataset:</strong> {data.recordings.length} pilot recordings · {data.people.length} linked people · MusicBrainz · unreviewed</div>
    </header>
    <section className="panel">
      <div className="filters">
        <div><label htmlFor="song-title">Song title</label><input id="song-title" value={songTitle} onChange={e => setSongTitle(e.target.value)} placeholder="Search by recording title..." /></div>
        <div><label htmlFor="composer-search">Composer</label><input id="composer-search" value={composerQuery} onChange={e => setComposerQuery(e.target.value)} placeholder="Composer name or work..." /></div>
        <div><label htmlFor="lyricist-search">Lyricist</label><input id="lyricist-search" value={lyricistQuery} onChange={e => setLyricistQuery(e.target.value)} placeholder="Lyricist name or work..." /></div>
      </div>
      <div className="filter-section">
        <label htmlFor="performer-search">Performer</label>
        <input id="performer-search" value={performerQuery} onChange={e => {setPerformerQuery(e.target.value);setSelectedPersonId('')}} placeholder="Find a performer by name or alias..." />
        {suggestions.length > 0 && <div className="suggestions">{suggestions.map(p => <button key={p.id} className={selectedPersonId===p.id?'suggestion active':'suggestion'} onClick={() => setSelectedPersonId(p.id)}>
          <span>{personLabel(p)}</span><small>{p.disambiguation || p.aliases.slice(0,2).join(' · ')}</small></button>)}</div>}
        {selectedPersonId && <div className="add-person"><span>Apply {personLabel(peopleById.get(selectedPersonId)!)} as:</span><button onClick={() => addPerson('and')}>AND</button><button onClick={() => addPerson('or')}>OR</button><button onClick={() => addPerson('not')}>NOT</button></div>}
        <div className="boolean-groups">
          {personGroup('AND — every selected person must appear',andPeople,'and')}
          {personGroup('OR — at least one selected person must appear',orPeople,'or')}
          {personGroup('NOT — exclude recordings with these people',notPeople,'not')}
        </div>
      </div>
      <div className="filters">
        <div><label htmlFor="from">Recording year from</label><input id="from" inputMode="numeric" value={from} onChange={e=>setFrom(e.target.value)} placeholder="e.g. 1930" /></div>
        <div><label htmlFor="to">Recording year to</label><input id="to" inputMode="numeric" value={to} onChange={e=>setTo(e.target.value)} placeholder="e.g. 1965" /></div>
        <div><label htmlFor="instrument">Instrument</label><select id="instrument" value={instrument} onChange={e=>setInstrument(e.target.value)}><option value="">All instruments</option>{instruments.map(x=><option key={x} value={x}>{x}</option>)}</select></div>
      </div>
      {(from || to) && <p className="hint">Year filters use verified recording dates only. This pilot has no confirmed recording dates, so year-filtered searches may return no results.</p>}
    </section>
    <section className="results"><div className="results-heading"><h2>Recordings</h2><span>{results.length} of {data.recordings.length}</span></div>
      {!results.length ? <div className="empty">No recordings match these filters. Try removing a person or date constraint.</div> : results.map(r => {
        const credits=creditsFor(r,data.people), open=expanded.includes(r.id)
        return <article className="record" key={r.id}><div className="record-main">
          <div className="record-title-line"><h3>{r.title}</h3>{r.titleReviewFlags?.length ? <span className="review-flag">Title review</span> : null}</div>
          <p className="credit-line">{credits.slice(0,5).map(c=>c.name).join(' · ') || 'No linked person credits in this source record'}</p>
          <small>Recording date: {r.recordingDate.display || 'Not established'} · Earliest historical release: {r.earliestReleaseDate.display || 'Not established'}</small>
          <button className="details-toggle" onClick={()=>toggleExpanded(r.id)}>{open?'Hide details':'Details & source metadata'}</button>
          {open && <div className="record-details">
            <p><strong>People and candidate credits</strong></p><ul>{credits.map((c,i)=><li key={r.id+i}>{c.name} — {c.roles}{c.instruments?' ('+c.instruments+')':''}{c.candidate?' · candidate / unreviewed':''}</li>)}</ul>
            {r.works.length>0 && <p><strong>Linked works:</strong> {r.works.map(w=>w.title).join('; ')}</p>}
            {r.releases.length>0 && <><p><strong>Known release entries:</strong></p><ul>{r.releases.slice(0,8).map(rel=><li key={rel.releaseId}>{rel.title}{rel.date?' ('+rel.date+')':''}{rel.country?' · '+rel.country:''}{rel.releaseGroupFirstReleaseDate?' · group date candidate '+rel.releaseGroupFirstReleaseDate:''}</li>)}</ul></>}
            {r.earliestReleaseCandidates.length>0 && <p><strong>Release-group date candidates:</strong> {r.earliestReleaseCandidates.map(x=>(x.releaseGroupTitle||'Release group')+': '+x.date).join('; ')}. These are source-reported candidates, not verified earliest issues.</p>}
            {r.recordingDateCandidates.length>0 && <p><strong>Unverified date clues:</strong> {r.recordingDateCandidates.map(x=>x.value).join(', ')}</p>}
            <p className="source-line">Source: MusicBrainz · <a href={'https://musicbrainz.org/recording/'+r.id} target="_blank" rel="noreferrer">Open recording entry</a> · status: {r.reviewStatus}</p>
          </div>}
        </div><div className="spotify">
          {(r.spotify?.status === 'matched' && r.spotify.trackId) ? <>
            <button className="spotify-play" onClick={() => setSpotifyExpanded(old => old.includes(r.id) ? old.filter(x => x !== r.id) : [...old, r.id])}>{spotifyExpanded.includes(r.id) ? 'Hide Spotify player' : '▶ Play on Spotify'}</button>
            {spotifyExpanded.includes(r.id) && <iframe className="spotify-player" title={'Spotify player for ' + r.title} src={'https://open.spotify.com/embed/track/' + encodeURIComponent(r.spotify.trackId)} width="300" height="152" allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy" />}
          </> : (r.spotify?.status === 'not_found' || r.spotify?.status === 'not_found_on_spotify') ? <span className="spotify-missing">Not found on Spotify</span> : (r.spotify?.status === 'ambiguous') ? <span className="spotify-error">Multiple Spotify matches — review needed</span> : (r.spotify?.status === 'lookup_error') ? <span className="spotify-error">Spotify lookup unavailable</span> : <span>Spotify not checked</span>}
        </div></article>
      })}
    </section>
    <footer>Metadata-first research archive · candidate credits and dates require review</footer>
  </main>
}
