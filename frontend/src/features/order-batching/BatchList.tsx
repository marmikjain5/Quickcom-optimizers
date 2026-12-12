import { Clock, ShieldCheck, Truck, Zap } from 'lucide-react';
import type { Batch, Order, Rider } from '../../types';

interface Props {
  batches: Batch[];
  ordersById: Map<string, Order>;
  riders: Rider[];
  selectedBatchId: string | null;
  onSelectBatch: (id: string) => void;
  onAssignRider: (batchId: string, riderId?: string) => void;
  onAdvanceStatus: (batchId: string, status: Batch['status']) => void;
}

const STRATEGY_LABELS: Record<Batch['strategy'], string> = {
  SAME_SOCIETY: 'Same Society',
  SPATIAL_CLUSTER: 'Spatial Cluster',
  EXPRESS_SOLO: 'Express Solo',
  HYBRID: 'Hybrid',
};

export function BatchList({
  batches,
  ordersById,
  riders,
  selectedBatchId,
  onSelectBatch,
  onAssignRider,
  onAdvanceStatus,
}: Props) {
  if (batches.length === 0) {
    return (
      <div className="panel empty-panel">
        <Truck size={28} />
        <h3>No batches formed yet</h3>
        <p>
          Click <strong>Run Auto-Batch</strong> above to combine nearby pending orders into optimized
          rider trips.
        </p>
      </div>
    );
  }

  return (
    <div className="batch-list">
      {batches.map((batch) => {
        const isSelected = batch.id === selectedBatchId;
        const assignedRider = riders.find((r) => r.id === batch.assignedRiderId);
        const savedKm = (batch.distanceSavedMeters / 1000).toFixed(2);
        const batchedKm = (batch.batchedDistanceMeters / 1000).toFixed(2);
        const baselineKm = (batch.individualDistanceMeters / 1000).toFixed(2);

        return (
          <div
            key={batch.id}
            className={`batch-card ${isSelected ? 'selected' : ''} strategy-${batch.strategy.toLowerCase()}`}
            onClick={() => onSelectBatch(batch.id)}
          >
            <div className="batch-card-header">
              <div className="batch-title-row">
                <span className="batch-id">{batch.id}</span>
                <span className={`pill strategy-pill-${batch.strategy.toLowerCase()}`}>
                  {batch.strategy === 'EXPRESS_SOLO' && <Zap size={11} />}
                  {STRATEGY_LABELS[batch.strategy]}
                </span>
                <span className={`pill status-pill status-${batch.status.toLowerCase()}`}>
                  {batch.status}
                </span>
              </div>
              <div className="batch-stats">
                <span>
                  <Clock size={12} /> {batch.estimatedDurationMin} min
                </span>
                <span>{batch.totalWeightKg} kg</span>
                <span className="saved-text">
                  {batch.distanceSavedMeters > 0
                    ? `Saves ${savedKm} km (${baselineKm} → ${batchedKm})`
                    : `${batchedKm} km solo`}
                </span>
              </div>
            </div>

            <ol className="stops-list">
              {batch.stops.map((stop) => {
                const isGate = stop.type === 'SOCIETY_GATE';
                return (
                  <li key={stop.sequence} className={`stop-item ${isGate ? 'gate-stop' : ''}`}>
                    <span className="stop-num">{stop.sequence}</span>
                    <div className="stop-body">
                      <div className="stop-label">
                        {isGate && <ShieldCheck size={13} className="gate-icon" />}
                        {stop.label}
                      </div>
                      <div className="stop-orders">
                        {stop.orderIds.map((oid) => {
                          const order = ordersById.get(oid);
                          return (
                            <span key={oid} className="order-chip">
                              {oid}
                              {order?.gatePickupCode ? ` (code ${order.gatePickupCode})` : ''}
                            </span>
                          );
                        })}
                        <span className="stop-eta">ETA ~{stop.estimatedArrivalMin}m</span>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>

            <div className="batch-actions" onClick={(e) => e.stopPropagation()}>
              {assignedRider ? (
                <div className="assigned-info">
                  Rider: <strong>{assignedRider.name}</strong> ({assignedRider.vehicleType})
                </div>
              ) : (
                <button
                  className="btn btn-sm btn-primary"
                  onClick={() => onAssignRider(batch.id)}
                >
                  Auto-Assign Rider
                </button>
              )}

              {batch.status === 'ASSIGNED' && (
                <button
                  className="btn btn-sm btn-secondary"
                  onClick={() => onAdvanceStatus(batch.id, 'IN_TRANSIT')}
                >
                  Dispatch Trip
                </button>
              )}
              {batch.status === 'IN_TRANSIT' && (
                <button
                  className="btn btn-sm btn-success"
                  onClick={() => onAdvanceStatus(batch.id, 'COMPLETED')}
                >
                  Mark Delivered
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
