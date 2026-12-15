import type { Recording, Person } from '../types/recording'
export interface SearchFilters {
  songTitle: string; composer: string; lyricist: string; performer: string
  allPersonIds: string[]; anyPersonIds: string[]; excludedPersonIds: string[]
  instrument: string; genre: string; recordingFrom: number | null; recordingTo: number | null
}
function yearOf(value: string | null | undefined): number | null {
  if (!value) return null
  const match = value.match(/\d{4}/)
  return match ? Number(match[0]) : null
}
export function filterRecordings(recordings: Recording[], people: Person[], f: SearchFilters): Recording[] {
  const peopleById = new Map(people.map(p => [p.id, p]))
  const titleQuery = f.songTitle.trim().toLocaleLowerCase()
  const composerQuery = f.composer.trim().toLocaleLowerCase()
  const lyricistQuery = f.lyricist.trim().toLocaleLowerCase()
  const performerQuery = f.performer.trim().toLocaleLowerCase()
  return recordings.filter(r => {
    const credited = new Set(r.credits.map(c => c.personId))
    if (!f.allPersonIds.every(id => credited.has(id))) return false
    if (f.anyPersonIds.length && !f.anyPersonIds.some(id => credited.has(id))) return false
    if (f.excludedPersonIds.some(id => credited.has(id))) return false
    if (f.instrument && !r.credits.some(c => c.instruments.some(i => i.toLocaleLowerCase() === f.instrument.toLocaleLowerCase()))) return false
    if (performerQuery) {
      const performerRoles = ['artist_credit', 'instrument', 'vocal', 'performer', 'recording']
      const performerMatch = r.credits.some(c => {
        if (!performerRoles.includes(c.role.toLocaleLowerCase())) return false
        const p = peopleById.get(c.personId)
        return [p?.name, ...(p?.aliases ?? []), c.creditedAs]
          .filter(Boolean).some(value => value!.toLocaleLowerCase().includes(performerQuery))
      })
      if (!performerMatch) return false
    }
    if (f.genre && ![...r.genres, ...r.styles].some(g => g.toLocaleLowerCase() === f.genre.toLocaleLowerCase())) return false
    const year = yearOf(r.recordingDate.start)
    if (f.recordingFrom !== null && (year === null || year < f.recordingFrom)) return false
    if (f.recordingTo !== null && (year === null || year > f.recordingTo)) return false
    if (titleQuery && !r.title.toLocaleLowerCase().includes(titleQuery)) return false
    const roleText = (role: string) => role.toLocaleLowerCase().replace(/_/g, ' ')
    const creditMatches = (query: string, roles: string[]) => {
      if (!query) return true
      return r.credits.some(c => {
        if (!roles.some(role => roleText(c.role).includes(role))) return false
        const p = peopleById.get(c.personId)
        const text = [p?.name, ...(p?.aliases ?? []), c.creditedAs, c.workTitle].filter(Boolean).join(' ').toLocaleLowerCase()
        return text.includes(query)
      }) || r.works.some(w => w.title.toLocaleLowerCase().includes(query) && r.credits.some(c => roles.some(role => roleText(c.role).includes(role)) && c.workTitle?.toLocaleLowerCase() === w.title.toLocaleLowerCase()))
    }
    if (!creditMatches(composerQuery, ['composer'])) return false
    if (!creditMatches(lyricistQuery, ['lyricist'])) return false
    return true
  })
}
