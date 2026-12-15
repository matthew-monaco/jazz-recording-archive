import { useEffect, useMemo, useRef, useState } from 'react'
import archive from './data/archive.json'
import type { ArchiveData, Person, Recording, SpotifyCandidate } from './types/recording'
import { filterRecordings } from './services/search'

const data = archive as ArchiveData
function personLabel(p: Person): string {
  const birth = p.birthDate?.match(/^\d{4}/)?.[0]
  const death = p.deathDate?.match(/^\d{4}/)?.[0]
  if (birth && death) return p.name + ' (' + birth + '-' + death + ')'
  if (birth) return p.name + ' (' + birth + '-)'
  if (death) return p.name + ' (–' + death + ')'
  return p.name
}
type CreditView = { person: Person; roles: string[]; instruments: string[]; candidate: boolean }
function creditsFor(r: Recording, people: Person[]): CreditView[] {
  const byId = new Map(people.map(p => [p.id, p]))
  const grouped = new Map<string, { person: Person; roles: Set<string>; instruments: Set<string>; candidate: boolean }>()
  for (const c of r.credits) {
    const p = byId.get(c.personId)
    if (!p) continue
    const item = grouped.get(c.personId) ?? { person: p, roles: new Set<string>(), instruments: new Set<string>(), candidate: false }
    item.roles.add(c.role.toLocaleLowerCase().replace(/_/g, ' '))
    c.instruments.forEach(x => item.instruments.add(x))
    if (c.status === 'candidate') item.candidate = true
    grouped.set(c.personId, item)
  }
  return [...grouped.values()].map(x => ({ person: x.person, roles: [...x.roles], instruments: [...x.instruments], candidate: x.candidate }))
}
function dateLabel(date?: Recording['recordingDate']): string {
  if (!date || date.status === 'unknown' || !date.display) return 'Unknown'
  return date.display + (date.status === 'estimated' ? ' (estimated)' : date.status === 'documented' ? ' (documented)' : '')
}
function personCreditLabel(c: CreditView): string {
  const instrument = c.instruments.join(', ')
  return personLabel(c.person) + (instrument ? ', ' + instrument : '')
}
function spotifyCandidates(r: Recording): SpotifyCandidate[] {
  if (r.spotify?.candidateMatches?.length) return [...r.spotify.candidateMatches].sort((a, b) => a.confidenceRank - b.confidenceRank)
  return (r.spotify?.candidateTrackIds || []).map((trackId, index) => ({ trackId, confidenceRank: index + 1 }))
}

type SpotifyPlaybackState = { isPaused: boolean }
type SpotifyEmbedController = {
  play: () => void
  pause: () => void
  seek: (position: number) => void
  destroy: () => void
  addListener: (event: string, listener: (event: { data: SpotifyPlaybackState }) => void) => void
}
type SpotifyIframeApi = {
  createController: (element: HTMLElement, options: { uri: string; width: number; height: number }, callback: (controller: SpotifyEmbedController) => void) => void
}
declare global {
  interface Window {
    onSpotifyIframeApiReady?: (api: SpotifyIframeApi) => void
    __spotifyIframeApi?: SpotifyIframeApi
  }
}
let spotifyApiPromise: Promise<SpotifyIframeApi> | null = null
function getSpotifyIframeApi(): Promise<SpotifyIframeApi> {
  if (window.__spotifyIframeApi) return Promise.resolve(window.__spotifyIframeApi)
  if (spotifyApiPromise) return spotifyApiPromise
  spotifyApiPromise = new Promise((resolve, reject) => {
    const previous = window.onSpotifyIframeApiReady
    window.onSpotifyIframeApiReady = api => {
      window.__spotifyIframeApi = api
      previous?.(api)
      resolve(api)
    }
    let script = document.querySelector<HTMLScriptElement>('script[data-spotify-iframe-api]')
    if (!script) {
      script = document.createElement('script')
      script.src = 'https://open.spotify.com/embed/iframe-api/v1'
      script.async = true
      script.dataset.spotifyIframeApi = 'true'
      script.onerror = () => reject(new Error('Spotify player API could not be loaded'))
      document.body.appendChild(script)
    }
  })
  return spotifyApiPromise
}
function FixedSpotifyPlayer({ track, request, onPlaybackChange, onPrevious, onNext, canPrevious, canNext }: {
  track: { trackId: string; title: string } | null
  request: { id: number; action: 'play' | 'pause' }
  onPlaybackChange: (playing: boolean) => void
  onPrevious: () => void
  onNext: () => void
  canPrevious: boolean
  canNext: boolean
}) {
  const mount = useRef<HTMLDivElement>(null)
  const controller = useRef<SpotifyEmbedController | null>(null)
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    setReady(false); setFailed(false); onPlaybackChange(false)
    if (!track) return
    getSpotifyIframeApi().then(api => {
      if (!active || !mount.current) return
      api.createController(mount.current, { uri: 'spotify:track:' + track.trackId, width: 600, height: 152 }, instance => {
        if (!active) { instance.destroy(); return }
        controller.current = instance
        setReady(true)
        instance.addListener('playback_update', event => onPlaybackChange(!event.data.isPaused))
        instance.play()
      })
    }).catch(() => setFailed(true))
    return () => { active = false; controller.current?.destroy(); controller.current = null }
  }, [track?.trackId])
  useEffect(() => {
    if (!controller.current || !ready) return
    if (request.action === 'pause') controller.current.pause()
    else controller.current.play()
  }, [request.id, ready])
  return <aside className="fixed-spotify-player" aria-label="Spotify playback">
    <div className="fixed-spotify-heading">
      <div><strong>Now playing</strong><span>{track?.title || 'Choose a recording to begin'}</span></div>
      <div className="fixed-spotify-navigation">
        <button onClick={onPrevious} disabled={!canPrevious} aria-label="Previous recording">‹</button>
        <button onClick={onNext} disabled={!canNext} aria-label="Next recording">›</button>
      </div>
    </div>
    <div className="fixed-spotify-embed" ref={mount} />
    {!track && <span className="fixed-spotify-status">The player stays here while you browse.</span>}
    {track && !ready && !failed && <span className="fixed-spotify-status">Connecting to Spotify…</span>}
    {failed && <a className="spotify-open-link" href={'https://open.spotify.com/track/' + track?.trackId} target="_blank" rel="noreferrer">Open in Spotify</a>}
  </aside>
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
  const [activeSpotify, setActiveSpotify] = useState<{trackId:string;title:string}|null>(null)
  const [spotifyPlaying, setSpotifyPlaying] = useState(false)
  const [spotifyRequest, setSpotifyRequest] = useState<{id:number;action:'play'|'pause'}>({id:0,action:'play'})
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
  const playableResults = results.flatMap(r => {
    const candidates = spotifyCandidates(r)
    const trackId = r.spotify?.trackId || r.spotify?.suggestedTrackId || candidates[0]?.trackId
    return trackId ? [{ trackId, title: r.title }] : []
  })
  const activeTrackIndex = activeSpotify ? playableResults.findIndex(t => t.trackId === activeSpotify.trackId) : -1
  const selectSpotifyTrack = (track: {trackId:string;title:string}) => {
    if (activeSpotify?.trackId === track.trackId) {
      const action = spotifyPlaying ? 'pause' : 'play'
      setSpotifyRequest(old => ({id:old.id+1,action}))
    } else {
      setActiveSpotify(track)
      setSpotifyRequest(old => ({id:old.id+1,action:'play'}))
    }
  }
  const moveSpotifyTrack = (direction: -1 | 1) => {
    if (activeTrackIndex < 0) return
    const next = playableResults[activeTrackIndex + direction]
    if (next) {
      setActiveSpotify(next)
      setSpotifyRequest(old => ({id:old.id+1,action:'play'}))
    }
  }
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
        const credits = creditsFor(r, data.people)
        const performerRoles = ['artist credit','instrument','vocal','performer','performing','album artist']
        const performers = credits.filter(c => c.roles.some(role => performerRoles.includes(role)))
          .sort((a,b) => Number(b.roles.includes('artist credit') || b.roles.includes('album artist')) - Number(a.roles.includes('artist credit') || a.roles.includes('album artist')))
        const composers = credits.filter(c => c.roles.includes('composer'))
        const lyricists = credits.filter(c => c.roles.includes('lyricist'))
        const production = credits.filter(c => c.roles.some(role => ['producer','recording','recording engineer','engineer','mix','mastering'].some(x => role.includes(x))))
        const displayed = new Set([...performers, ...composers, ...lyricists, ...production])
        const otherCredits = credits.filter(c => !displayed.has(c))
        const candidates = spotifyCandidates(r)
        const open = expanded.includes(r.id)
        const releaseEntries = [...r.releases].filter(rel => rel.date).sort((x,y) => (x.date || '').localeCompare(y.date || ''))
        const earliestKnownRelease = releaseEntries[0]
        const inferredRecordingDate = r.recordingDate?.status === 'unknown' && earliestKnownRelease?.date
          ? { ...r.recordingDate, display: earliestKnownRelease.date.slice(0,4), precision: 'year' as const, status: 'estimated' as const, note: 'Estimated from the year of the earliest known release entry; this is not a verified recording/session date.' }
          : r.recordingDate
        return <article className="record" key={r.id}>
          <div className="record-main">
            <div className="record-title-line"><h3>{r.title}</h3><span className="recording-date">Recording date: {dateLabel(inferredRecordingDate)}</span>{r.titleReviewFlags?.length ? <span className="review-flag">Title review</span> : null}</div>
            <p className="record-primary"><strong>Performers:</strong> {performers.length ? performers.map(personCreditLabel).join(' · ') : 'Not established in the available credits'}</p>
            {composers.length > 0 && <p className="record-primary"><strong>Composer:</strong> {composers.map(c => personLabel(c.person)).join(' · ')}</p>}
            {lyricists.length > 0 && <p className="record-primary"><strong>Lyricist:</strong> {lyricists.map(c => personLabel(c.person)).join(' · ')}</p>}
            {r.works.length > 0 && <p className="record-primary"><strong>Date of composition:</strong> {r.works.map(w => dateLabel(w.compositionDate)).join(' · ')}</p>}
            <button className="details-toggle" onClick={()=>toggleExpanded(r.id)}>{open?'Hide details':'Other metadata & sources'}</button>
            {open && <div className="record-details">
              {r.works.length>0 && <><p><strong>Linked compositions:</strong></p><ul>{r.works.map(w=><li key={w.id}>{w.title}{w.firstReleaseDate?' · MusicBrainz first-release date '+w.firstReleaseDate+' (not a composition date)':''}</li>)}</ul></>}
              <p><strong>Recording date evidence:</strong> {r.recordingDate.note || dateLabel(r.recordingDate)}</p>
              <p><strong>Earliest historical release:</strong> {dateLabel(r.earliestReleaseDate)}</p>
              {r.releases.length>0 && <><p><strong>Earliest known release entry (not necessarily the historical first issue):</strong> {earliestKnownRelease ? <>{earliestKnownRelease.title}{earliestKnownRelease.date ? ' ('+earliestKnownRelease.date+')' : ''}{earliestKnownRelease.country ? ' · '+earliestKnownRelease.country : ''}</> : 'Unknown'}</p></>}
              {r.earliestReleaseCandidates.length>0 && <p><strong>Release-group date candidates:</strong> {r.earliestReleaseCandidates.map(x=>(x.releaseGroupTitle||'Release group')+': '+x.date).join('; ')}. These are source-reported candidates, not verified earliest issues.</p>}
              {r.recordingDateCandidates.length>0 && <p><strong>Unverified date clues:</strong> {r.recordingDateCandidates.map(x=>x.value).join(', ')}</p>}
              {otherCredits.length>0 && <><p><strong>Other credits:</strong></p><ul>{otherCredits.map(c=><li key={c.person.id}>{personLabel(c.person)} — {c.roles.join(', ')}{c.candidate?' · unreviewed candidate':''}</li>)}</ul></>}
              {production.length>0 && <><p><strong>Production credits (less prominent):</strong></p><ul>{production.map(c=><li key={c.person.id}>{personLabel(c.person)} — {c.roles.join(', ')}</li>)}</ul></>}
              {r.spotify?.status === 'not_found' && <p><strong>Spotify lookup:</strong> {r.spotify.note || 'No Spotify track ID was returned by MetaBrainz. This does not prove that no suitable track exists on Spotify.'}</p>}
              {candidates.length>1 && <><p><strong>Spotify candidates — candidate 1 selected for playback</strong></p><ol className="spotify-candidate-list">{candidates.map(c=><li key={c.trackId}><a href={'https://open.spotify.com/track/'+c.trackId} target="_blank" rel="noreferrer">Candidate {c.confidenceRank}{c.confidenceRank===1?' · selected':''} · Open in Spotify</a></li>)}</ol><p className="hint">{r.spotify?.rankingMethod || 'MetaBrainz returns candidates in matching-confidence order; numeric scores are not exposed by the service.'}</p></>}
              <p className="source-line">Sources: {r.sources.map(s=>s.source).filter((v,i,a)=>a.indexOf(v)===i).join(' · ')} · <a href={'https://musicbrainz.org/recording/'+r.id} target="_blank" rel="noreferrer">Open MusicBrainz recording</a> · status: {r.reviewStatus}</p>
            </div>}
          </div>
          <div className="spotify">
            {((r.spotify?.status === 'matched' && r.spotify.trackId) || (r.spotify?.status === 'ambiguous' && (r.spotify.suggestedTrackId || candidates[0]?.trackId))) ? <button className="spotify-play" onClick={() => selectSpotifyTrack({trackId: r.spotify?.trackId || r.spotify?.suggestedTrackId || candidates[0].trackId, title: r.title})}>{activeSpotify?.trackId === (r.spotify?.trackId || r.spotify?.suggestedTrackId || candidates[0]?.trackId) && spotifyPlaying ? 'Ⅱ Pause' : '▶ Play'}</button> :
              (r.spotify?.status === 'not_found' || r.spotify?.status === 'not_found_on_spotify') ? <span className="spotify-missing">No ID in MetaBrainz mapping</span> :
              (r.spotify?.status === 'ambiguous') ? <span className="spotify-error">Best-ranked Spotify candidate selected</span> :
              (r.spotify?.status === 'lookup_error') ? <span className="spotify-error">Spotify lookup unavailable</span> : <span>Spotify not checked</span>}
          </div>
        </article>
      })}
    </section>
    <footer>Metadata-first research archive · candidate credits and dates require review</footer>
    <FixedSpotifyPlayer track={activeSpotify} request={spotifyRequest} onPlaybackChange={setSpotifyPlaying} onPrevious={() => moveSpotifyTrack(-1)} onNext={() => moveSpotifyTrack(1)} canPrevious={activeTrackIndex > 0} canNext={activeTrackIndex >= 0 && activeTrackIndex < playableResults.length - 1} />
  </main>
}
