import type { Recording, Person } from '../types/recording'
export interface SearchFilters {
  text: string
  allPersonIds: string[]
  anyPersonIds: string[]
  excludedPersonIds: string[]
  instrument: string
  genre: string
  recordingFrom: number | null
  recordingTo: number | null
}
function yearOf(value: string | null | undefined): number | null {
  if (!value) return null
  const match = value.match(/\\d{4}/)
  return match ? Number(match[0]) : null
}
export function filterRecordings(recordings: Recording[], people: Person[], f: SearchFilters): Recording[] {
  const names = new Map(people.map(p => [p.id, p.name.toLocaleLowerCase()]))
  const q = f.text.trim().toLocaleLowerCase()
  return recordings.filter(r => {
    const credited = new Set(r.credits.map(c => c.personId))
    if (!f.allPersonIds.every(id => credited.has(id))) return false
    if (f.anyPersonIds.length && !f.anyPersonIds.some(id => credited.has(id))) return false
    if (f.excludedPersonIds.some(id => credited.has(id))) return false
    if (f.instrument && !r.credits.some(c => c.instruments.some(i => i.toLowerCase() === f.instrument.toLowerCase()))) return false
    if (f.genre && ![...r.genres, ...r.styles].some(g => g.toLowerCase() === f.genre.toLowerCase())) return false
    const year = yearOf(r.recordingDate.start)
    if (f.recordingFrom !== null && (year === null || year < f.recordingFrom)) return false
    if (f.recordingTo !== null && (year === null || year > f.recordingTo)) return false
    if (q) {
      const peopleText = r.credits.map(c => names.get(c.personId) ?? '').join(' ')
      const haystack = [r.title, r.disambiguation ?? '', peopleText, ...r.genres, ...r.styles,
        ...r.works.map(w => w.title), ...r.releases.map(x => x.title)].join(' ').toLowerCase()
      if (!haystack.includes(q)) return false
    }
    return true
  })
}
