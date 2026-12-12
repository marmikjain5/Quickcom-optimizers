import type { Batch, DarkStore, Order, Rider } from '../domain/types.js';
import type {
  BatchRepository,
  DarkStoreRepository,
  OrderFilter,
  OrderRepository,
  RiderRepository,
} from './interfaces.js';

export class InMemoryOrderRepository implements OrderRepository {
  private items = new Map<string, Order>();

  findAll(filter?: OrderFilter): Order[] {
    let result = Array.from(this.items.values());
    if (filter?.status) {
      result = result.filter((o) => o.status === filter.status);
    }
    if (filter?.darkStoreId) {
      result = result.filter((o) => o.darkStoreId === filter.darkStoreId);
    }
    return result.sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  }

  findById(id: string): Order | undefined {
    return this.items.get(id);
  }

  findByIds(ids: string[]): Order[] {
    return ids.map((id) => this.items.get(id)).filter((o): o is Order => Boolean(o));
  }

  save(order: Order): Order {
    this.items.set(order.id, { ...order });
    return order;
  }

  saveMany(orders: Order[]): Order[] {
    for (const order of orders) {
      this.items.set(order.id, { ...order });
    }
    return orders;
  }

  clear(): void {
    this.items.clear();
  }
}

export class InMemoryBatchRepository implements BatchRepository {
  private items = new Map<string, Batch>();

  findAll(darkStoreId?: string): Batch[] {
    let result = Array.from(this.items.values());
    if (darkStoreId) {
      result = result.filter((b) => b.darkStoreId === darkStoreId);
    }
    return result.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  }

  findById(id: string): Batch | undefined {
    return this.items.get(id);
  }

  save(batch: Batch): Batch {
    this.items.set(batch.id, { ...batch });
    return batch;
  }

  delete(id: string): boolean {
    return this.items.delete(id);
  }

  clear(): void {
    this.items.clear();
  }
}

export class InMemoryRiderRepository implements RiderRepository {
  private items = new Map<string, Rider>();

  findAll(darkStoreId?: string): Rider[] {
    let result = Array.from(this.items.values());
    if (darkStoreId) {
      result = result.filter((r) => r.darkStoreId === darkStoreId);
    }
    return result;
  }

  findById(id: string): Rider | undefined {
    return this.items.get(id);
  }

  save(rider: Rider): Rider {
    this.items.set(rider.id, { ...rider });
    return rider;
  }

  clear(): void {
    this.items.clear();
  }
}

export class InMemoryDarkStoreRepository implements DarkStoreRepository {
  private items = new Map<string, DarkStore>();

  findAll(): DarkStore[] {
    return Array.from(this.items.values());
  }

  findById(id: string): DarkStore | undefined {
    return this.items.get(id);
  }

  save(store: DarkStore): DarkStore {
    this.items.set(store.id, { ...store });
    return store;
  }

  clear(): void {
    this.items.clear();
  }
}
