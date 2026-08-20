import { vi } from 'vitest'

Object.defineProperty(navigator, 'clipboard', {
  configurable: true,
  value: { writeText: vi.fn().mockResolvedValue(undefined) },
})

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

Object.defineProperty(globalThis, 'ResizeObserver', { value: ResizeObserverStub })

class EventSourceStub {
  onerror: (() => void) | null = null
  addEventListener(): void {}
  close(): void {}
}

Object.defineProperty(globalThis, 'EventSource', { value: EventSourceStub })
