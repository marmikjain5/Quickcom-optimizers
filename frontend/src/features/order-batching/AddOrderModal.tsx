import { useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import type { DeliveryOption } from '../../types';

const SOCIETY_PRESETS = [
  { name: 'Prestige Lakeside Habitat', lat: 12.9483, lng: 77.7525 },
  { name: 'Sobha Dream Acres', lat: 12.9313, lng: 77.7376 },
  { name: 'My Home Avatar', lat: 12.9430, lng: 77.7340 },
  { name: 'Custom / Independent House', lat: 12.9367, lng: 77.7524 },
];

interface Props {
  darkStoreId: string;
  onClose: () => void;
  onSubmit: (payload: {
    customerName: string;
    darkStoreId: string;
    address: {
      raw: string;
      society?: string;
      block?: string;
      floor?: string;
      flat?: string;
      lat: number;
      lng: number;
    };
    items: { sku: string; name: string; qty: number; weightKg: number }[];
    deliveryOption: DeliveryOption;
  }) => Promise<void>;
}

export function AddOrderModal({ darkStoreId, onClose, onSubmit }: Props) {
  const [customerName, setCustomerName] = useState('Rahul Verma');
  const [presetIdx, setPresetIdx] = useState(0);
  const [block, setBlock] = useState('C');
  const [floor, setFloor] = useState('4');
  const [flat, setFlat] = useState('402');
  const [itemName, setItemName] = useState('Fresh Milk 1L');
  const [weightKg, setWeightKg] = useState(1.2);
  const [deliveryOption, setDeliveryOption] = useState<DeliveryOption>('STANDARD');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const preset = SOCIETY_PRESETS[presetIdx];
      const jitter = () => (Math.random() - 0.5) * 0.0006;
      const isCustom = presetIdx === 3;
      const raw = isCustom
        ? `House ${flat}, Near Balagere Main Road`
        : `Flat ${flat}, Block ${block}, Floor ${floor}, ${preset.name}`;

      await onSubmit({
        customerName,
        darkStoreId,
        address: {
          raw,
          society: isCustom ? undefined : preset.name,
          block: isCustom ? undefined : block,
          floor: isCustom ? undefined : floor,
          flat,
          lat: preset.lat + jitter(),
          lng: preset.lng + jitter(),
        },
        items: [{ sku: 'LIVE-01', name: itemName, qty: 1, weightKg }],
        deliveryOption,
      });
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Add Live Order</h3>
          <button className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-form">
          <label>
            Customer Name
            <input
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              required
            />
          </label>

          <label>
            Society / Area
            <select value={presetIdx} onChange={(e) => setPresetIdx(Number(e.target.value))}>
              {SOCIETY_PRESETS.map((p, i) => (
                <option key={p.name} value={i}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>

          <div className="form-row">
            <label>
              Block
              <input value={block} onChange={(e) => setBlock(e.target.value)} />
            </label>
            <label>
              Floor
              <input value={floor} onChange={(e) => setFloor(e.target.value)} />
            </label>
            <label>
              Flat / House
              <input value={flat} onChange={(e) => setFlat(e.target.value)} required />
            </label>
          </div>

          <div className="form-row">
            <label>
              Item Name
              <input value={itemName} onChange={(e) => setItemName(e.target.value)} required />
            </label>
            <label>
              Weight (kg)
              <input
                type="number"
                step="0.1"
                min="0.1"
                value={weightKg}
                onChange={(e) => setWeightKg(Number(e.target.value))}
                required
              />
            </label>
          </div>

          <label>
            Delivery Option
            <select
              value={deliveryOption}
              onChange={(e) => setDeliveryOption(e.target.value as DeliveryOption)}
            >
              <option value="STANDARD">Standard (Eligible for batching)</option>
              <option value="GATE_PICKUP">Gate Pickup (Merges at society gate)</option>
              <option value="PRIORITY">Priority Express (Bypasses batching)</option>
            </select>
          </label>

          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Adding...' : 'Add Order'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
