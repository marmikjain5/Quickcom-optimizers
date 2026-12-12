import type { DomainEventMap } from '../domain/types.js';

type EventHandler<K extends keyof DomainEventMap> = (payload: DomainEventMap[K]) => void;

/**
 * Lightweight typed in-process event bus.
 * Allows Proposals 2-6 to react to order & batch lifecycle events
 * without coupling directly to Feature 1 internals.
 */
export class DomainEventBus {
  private listeners = new Map<keyof DomainEventMap, Set<EventHandler<any>>>();

  on<K extends keyof DomainEventMap>(event: K, handler: EventHandler<K>): () => void {
    const existing = this.listeners.get(event) ?? new Set();
    existing.add(handler);
    this.listeners.set(event, existing);
    return () => {
      existing.delete(handler);
    };
  }

  emit<K extends keyof DomainEventMap>(event: K, payload: DomainEventMap[K]): void {
    const handlers = this.listeners.get(event);
    if (!handlers) return;
    for (const handler of handlers) {
      handler(payload);
    }
  }
}
