import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { INITIAL_PLANNING_PROGRESS } from '../../../types/chat.ts'
import { ChatMessages } from '../components/ChatMessages.tsx'
import { PlanningStageProgress } from './PlanningStageProgress.tsx'

describe('PlanningStageProgress', () => {
  it('shows a horizontal timeline with one spinner and distinct result states', () => {
    const html = renderToStaticMarkup(createElement(PlanningStageProgress, {
      progress: { ...INITIAL_PLANNING_PROGRESS, intent: 'completed', research: 'degraded', planning: 'started' },
    }))

    expect(html).toContain('grid-cols-5')
    const stages = ['Intent', 'Research', 'Planning', 'Validation', 'Response']
    const positions = stages.map((label) => html.indexOf(`>${label}</span>`))
    expect(positions.every((position) => position >= 0)).toBe(true)
    expect(positions).toEqual([...positions].sort((left, right) => left - right))
    expect(html.match(/aria-current="step"/g)).toHaveLength(1)
    expect(html.match(/motion-safe:animate-spin/g)).toHaveLength(1)
    expect(html).toContain('Route data limited')
    expect(html).toContain('Some route details are unavailable.')
    expect(html).toContain('2/5 finished')
    expect(html).toContain('Building your trip options…')
  })

  it('stops spinning once the stages are finished', () => {
    const html = renderToStaticMarkup(createElement(PlanningStageProgress, {
      progress: { intent: 'completed', research: 'completed', planning: 'completed', validation: 'completed', response: 'completed' },
    }))
    expect(html).toContain('5/5 finished')
    expect(html).not.toContain('Route data limited')
    expect(html).not.toContain('animate-spin')
    expect(html).not.toContain('aria-current')
  })

  it('labels a planning provider timeout as limited live data', () => {
    const html = renderToStaticMarkup(createElement(PlanningStageProgress, {
      progress: { ...INITIAL_PLANNING_PROGRESS, intent: 'completed', research: 'completed', planning: 'degraded' },
    }))
    expect(html).toContain('Live data limited')
    expect(html).not.toContain('Route data limited')
    expect(html).toContain('3/5 finished')
  })

  it('uses the stepper in place of the standard reply loader when supplied', () => {
    const html = renderToStaticMarkup(createElement(ChatMessages, {
      messages: [{ id: 'prompt', role: 'user', content: 'Plan a trip' }],
      isSending: true,
      error: null,
      loadingIndicator: createElement(PlanningStageProgress, { progress: INITIAL_PLANNING_PROGRESS }),
    }))

    expect(html.indexOf('Plan a trip')).toBeLessThan(html.indexOf('Planning progress'))
    expect(html).toContain('motion-safe:animate-spin')
    expect(html).not.toContain('Preparing your reply…')
  })
})
