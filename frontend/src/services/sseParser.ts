export interface ParsedSseEvent {
  id: string | null
  event: string
  data: string
}

export interface SseParser {
  feed(chunk: string): ParsedSseEvent[]
  finish(): ParsedSseEvent[]
  readonly lastEventId: string | null
}

export function createSseParser(): SseParser {
  let buffer = ''
  let data: string[] = []
  let eventName = ''
  let lastEventId: string | null = null

  function dispatch(): ParsedSseEvent[] {
    if (data.length === 0) {
      eventName = ''
      return []
    }
    const event = { id: lastEventId, event: eventName || 'message', data: data.join('\n') }
    data = []
    eventName = ''
    return [event]
  }

  function processLine(rawLine: string): ParsedSseEvent[] {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine
    if (line === '') return dispatch()
    if (line.startsWith(':')) return []

    const separator = line.indexOf(':')
    const field = separator === -1 ? line : line.slice(0, separator)
    let value = separator === -1 ? '' : line.slice(separator + 1)
    if (value.startsWith(' ')) value = value.slice(1)

    if (field === 'data') data.push(value)
    if (field === 'event') eventName = value
    if (field === 'id' && !value.includes('\0')) lastEventId = value || null
    return []
  }

  return {
    feed(chunk: string) {
      buffer += chunk
      const events: ParsedSseEvent[] = []
      let newline = buffer.indexOf('\n')
      while (newline !== -1) {
        events.push(...processLine(buffer.slice(0, newline)))
        buffer = buffer.slice(newline + 1)
        newline = buffer.indexOf('\n')
      }
      return events
    },
    finish() {
      const events: ParsedSseEvent[] = []
      if (buffer) events.push(...processLine(buffer))
      buffer = ''
      events.push(...dispatch())
      return events
    },
    get lastEventId() {
      return lastEventId
    },
  }
}
