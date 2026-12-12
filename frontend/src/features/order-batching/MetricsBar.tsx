import { Bike, Layers, MapPin, Package, Route, ShieldCheck } from 'lucide-react';
import type { BatchingMetrics } from '../../types';

interface Props {
  metrics: BatchingMetrics | null;
}

export function MetricsBar({ metrics }: Props) {
  const m = metrics;
  const cards = [
    {
      label: 'Orders',
      value: m ? `${m.totalOrders}` : '—',
      sub: m ? `${m.pendingOrders} pending · ${m.batchedOrders} batched` : 'Loading...',
      icon: Package,
      accent: 'blue',
    },
    {
      label: 'Riders Saved',
      value: m ? `${m.ridersSaved}` : '—',
      sub:
        m && m.ridersRequiredBaseline > 0
          ? `${m.ridersRequiredBaseline} → ${m.ridersRequiredBatched} trips`
          : 'Run auto-batch to calculate',
      icon: Bike,
      accent: 'emerald',
    },
    {
      label: 'Distance Saved',
      value: m ? `${m.distanceSavedKm.toFixed(2)} km` : '—',
      sub:
        m && m.totalIndividualDistanceKm > 0
          ? `${m.distanceSavedPercent}% reduction vs solo`
          : 'Baseline vs optimized',
      icon: Route,
      accent: 'violet',
    },
    {
      label: 'Active Batches',
      value: m ? `${m.totalBatches}` : '—',
      sub: m ? `${m.combinedBatches} combined · ${m.expressSoloBatches} express` : '—',
      icon: Layers,
      accent: 'amber',
    },
    {
      label: 'Avg Orders / Trip',
      value: m ? `${m.avgOrdersPerBatch.toFixed(2)}` : '—',
      sub: 'Higher = better density',
      icon: MapPin,
      accent: 'cyan',
    },
    {
      label: 'Gate Stops Merged',
      value: m ? `${m.consolidatedGateStops}` : '—',
      sub: 'Proposal 6 ready hook',
      icon: ShieldCheck,
      accent: 'rose',
    },
  ];

  return (
    <section className="metrics-grid">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div key={card.label} className={`metric-card accent-${card.accent}`}>
            <div className="metric-top">
              <span className="metric-label">{card.label}</span>
              <span className="metric-icon">
                <Icon size={16} />
              </span>
            </div>
            <div className="metric-value">{card.value}</div>
            <div className="metric-sub">{card.sub}</div>
          </div>
        );
      })}
    </section>
  );
}
