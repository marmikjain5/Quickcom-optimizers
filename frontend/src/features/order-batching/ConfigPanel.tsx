import { Sliders } from 'lucide-react';
import type { BatchingConfig } from '../../types';

interface Props {
  config: BatchingConfig | null;
  onChange: (partial: Partial<BatchingConfig>) => void;
}

export function ConfigPanel({ config, onChange }: Props) {
  if (!config) return null;

  return (
    <div className="panel config-panel">
      <div className="panel-header">
        <h2 className="inline-title">
          <Sliders size={15} /> Batching Rules
        </h2>
      </div>
      <div className="config-grid">
        <label>
          <span>Spatial Radius: <strong>{config.maxRadiusMeters}m</strong></span>
          <input
            type="range"
            min={200}
            max={1500}
            step={50}
            value={config.maxRadiusMeters}
            onChange={(e) => onChange({ maxRadiusMeters: Number(e.target.value) })}
          />
        </label>
        <label>
          <span>Max Orders / Batch: <strong>{config.maxOrdersPerBatch}</strong></span>
          <input
            type="range"
            min={2}
            max={6}
            step={1}
            value={config.maxOrdersPerBatch}
            onChange={(e) => onChange({ maxOrdersPerBatch: Number(e.target.value) })}
          />
        </label>
        <label>
          <span>Max Weight: <strong>{config.maxWeightKg} kg</strong></span>
          <input
            type="range"
            min={5}
            max={20}
            step={1}
            value={config.maxWeightKg}
            onChange={(e) => onChange({ maxWeightKg: Number(e.target.value) })}
          />
        </label>
        <label>
          <span>Max Detour Ratio: <strong>{config.maxDetourRatio}×</strong></span>
          <input
            type="range"
            min={1.0}
            max={2.0}
            step={0.05}
            value={config.maxDetourRatio}
            onChange={(e) => onChange({ maxDetourRatio: Number(e.target.value) })}
          />
        </label>
      </div>
    </div>
  );
}
