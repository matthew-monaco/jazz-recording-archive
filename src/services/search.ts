import type { Recording, Person } from '../types/recording'
export interface SearchFilters {
  text: string; allPersonIds: string[]; anyPersonIds: string[]; excludedPersonIds: string[]
  instrument: string; genre: string; recordingFrom: number | null; recordingTo: number | null
}
function yearOf(value: string | null | undefined): number | null {
  if (!value) return null
  const match = value.match(/\d{4}/)
  return match ? Number(match[0]) : null
}
export function filterRecordings(recordings: Recording[], people: Person[], f: SearchFilters): Recording[] {
  const peopleById = new Map(people.map(p => [p.id, p]))
  const q = f.text.trim().toLocaleLowerCase()
  return recordings.filter(r => {
    const credited = new Set(r.credits.map(c => c.personId))
    if (!f.allPersonIds.every(id => credited.has(id))) return false
    if (f.anyPersonIds.length && !f.anyPersonIds.some(id => credited.has(id))) return false
    if (f.excludedPersonIds.some(id => credited.has(id))) return false
    if (f.instrument && !r.credits.some(c => c.instruments.some(i => i.toLocaleLowerCase() === f.instrument.toLocaleLowerCase()))) return false
    if (f.genre && ![...r.genres, ...r.styles].some(g => g.toLocaleLowerCase() === f.genre.toLocaleLowerCase())) return false
    const year = yearOf(r.recordingDate.start)
    if (f.recordingFrom !== null && (year === null || year < f.recordingFrom)) return false
    if (f.recordingTo !== null && (year === null || year > f.recordingTo)) return false
    if (q) {
      const peopleText = r.credits.map(c => {
        const p = peopleById.get(c.personId)
        return [p?.name, ...(p?.aliases ?? []), c.creditedAs, c.role, c.workTitle, ...c.instruments].filter(Boolean).join(' ')
      }).join(' ')
      const haystack = [r.title, r.disambiguation ?? '', peopleText, ...r.genres, ...r.styles, ...r.works.map(w => w.title), ...r.releases.map(x => x.title)].join(' ').toLocaleLowerCase()
      if (!haystack.includes(q)) return false
    }
    return true
  })
}
