import type { Batch, DarkStore, Order, OrderStatus, Rider } from '../domain/types.js';

export interface OrderFilter {
  status?: OrderStatus;
  darkStoreId?: string;
}

export interface OrderRepository {
  findAll(filter?: OrderFilter): Order[];
  findById(id: string): Order | undefined;
  findByIds(ids: string[]): Order[];
  save(order: Order): Order;
  saveMany(orders: Order[]): Order[];
  clear(): void;
}

export interface BatchRepository {
  findAll(darkStoreId?: string): Batch[];
  findById(id: string): Batch | undefined;
  save(batch: Batch): Batch;
  delete(id: string): boolean;
  clear(): void;
}

export interface RiderRepository {
  findAll(darkStoreId?: string): Rider[];
  findById(id: string): Rider | undefined;
  save(rider: Rider): Rider;
  clear(): void;
}

export interface DarkStoreRepository {
  findAll(): DarkStore[];
  findById(id: string): DarkStore | undefined;
  save(store: DarkStore): DarkStore;
  clear(): void;
}
