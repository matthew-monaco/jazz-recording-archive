export type DatePrecision = 'day' | 'month' | 'year' | 'decade' | 'range' | 'unknown'
export type DateStatus = 'documented' | 'estimated' | 'unknown'
export type Confidence = 'high' | 'medium' | 'low' | 'unknown'

export interface HistoricalDate {
  display: string | null
  start: string | null
  end: string | null
  precision: DatePrecision
  status: DateStatus
  confidence: Confidence
  sourceIds: string[]
  note?: string
}
export interface Person {
  id: string
  name: string
  sortName?: string
  aliases: string[]
  birthDate?: HistoricalDate
  deathDate?: HistoricalDate
  nationality?: string[]
  identifiers: { musicbrainz?: string; discogs?: string; wikidata?: string }
}
export interface RecordingCredit {
  personId: string
  role: 'performer' | 'composer' | 'lyricist' | 'conductor' | 'arranger' | 'other'
  instruments: string[]
  creditedAs?: string
  note?: string
}
export interface ReleaseReference {
  releaseId: string
  title: string
  date?: HistoricalDate
  country?: string
  label?: string
  catalogueNumber?: string
  format?: string[]
  isEarliestKnown: boolean
}
export interface Recording {
  id: string
  title: string
  disambiguation?: string
  durationMs?: number
  recordingDate: HistoricalDate
  earliestReleaseDate: HistoricalDate
  credits: RecordingCredit[]
  works: { id: string; title: string }[]
  genres: string[]
  styles: string[]
  releases: ReleaseReference[]
  identifiers: { musicbrainz?: string; discogsTrack?: string }
  sources: { source: string; sourceId: string; url?: string; note?: string }[]
  reviewStatus: 'unreviewed' | 'needs_review' | 'curated'
  spotify?: { status: 'not_checked' | 'matched' | 'ambiguous' | 'not_found'; trackId?: string }
}
export interface ArchiveData {
  schemaVersion: number
  generatedAt: string
  recordings: Recording[]
  people: Person[]
}
