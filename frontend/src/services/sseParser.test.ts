import { describe, expect, it } from 'vitest'
import { createSseParser } from './sseParser.ts'

describe('SSE parser', () => {
  it('handles arbitrary chunk boundaries', () => {
    const parser = createSseParser()
    expect(parser.feed('id: 1-0\nda')).toEqual([])
    expect(parser.feed('ta: {"event":"progress"}\n\n')).toEqual([
      { id: '1-0', event: 'message', data: '{"event":"progress"}' },
    ])
  })

  it('ignores heartbeat comments and joins multi-line data', () => {
    const parser = createSseParser()
    expect(parser.feed(': heartbeat\n\nevent: progress\ndata: first\ndata: second\n\n')).toEqual([
      { id: null, event: 'progress', data: 'first\nsecond' },
    ])
  })

  it('carries the Last-Event-ID across events and updates it when a new id arrives', () => {
    const parser = createSseParser()
    const events = parser.feed('id: 10-2\ndata: one\n\ndata: two\n\nid: 11-0\ndata: three\n\n')
    expect(events.map((event) => event.id)).toEqual(['10-2', '10-2', '11-0'])
    expect(parser.lastEventId).toBe('11-0')
  })

  it('flushes a final event when the last chunk has no blank line', () => {
    const parser = createSseParser()
    parser.feed('data: done')
    expect(parser.finish()).toEqual([{ id: null, event: 'message', data: 'done' }])
  })
})
