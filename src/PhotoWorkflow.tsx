import { useEffect, useState } from 'react';
import {
  Camera,
  Check,
  ClipboardCheck,
  ImagePlus,
  ScanBarcode,
  ShieldCheck,
  Upload,
} from 'lucide-react';

type Product = { name: string; barcode: string; sku: string; category: string };
const products: Product[] = [
  { name: 'Classic salted chips · 52 g', barcode: '8901030895124', sku: 'SNK-CHP-052', category: 'Snacks' },
  { name: 'Full cream milk · 1 L', barcode: '8901063011458', sku: 'DAI-MIL-001', category: 'Dairy' },
  { name: 'Aashirvaad atta · 5 kg', barcode: '8901207035112', sku: 'GRO-ATT-005', category: 'Staples' },
];

export default function PhotoWorkflow() {
  const [selected, setSelected] = useState(products[0]);
  const [photo, setPhoto] = useState<string | null>(null);
  const [fileName, setFileName] = useState('No photo attached');
  const [complaint, setComplaint] = useState(false);
  const [damageType, setDamageType] = useState('Crushed packaging');
  const [decision, setDecision] = useState<'pending' | 'verified' | 'review'>('pending');
  const [events, setEvents] = useState(['Order packed · barcode scanned', 'Awaiting pre-dispatch photo']);

  useEffect(() => () => {
    if (photo?.startsWith('blob:')) URL.revokeObjectURL(photo);
  }, [photo]);

  const attachPhoto = (file?: File) => {
    if (!file) return;
    if (photo?.startsWith('blob:')) URL.revokeObjectURL(photo);
    setPhoto(URL.createObjectURL(file));
    setFileName(file.name);
    setDecision('pending');
    setEvents([
      'Order packed · barcode scanned',
      `Photo linked · ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`,
      'Ready for dispatch',
    ]);
  };

  const verifyComplaint = () => {
    setDecision(complaint && photo ? 'verified' : 'review');
    setEvents((previous) => [
      ...previous,
      complaint && photo
        ? 'Complaint checked against dispatch photo · refund eligible'
        : 'Manual review requested · photo evidence incomplete',
    ]);
  };

  return (
    <div className="space-y-6 text-[#1A1A1A]">
      <header className="bg-white rounded-2xl border border-slate-200 p-5 sm:p-6 shadow-xs flex flex-col sm:flex-row sm:items-center gap-4">
        <div className="w-11 h-11 rounded-xl bg-[#F8CB46] text-[#1A1A1A] flex items-center justify-center shrink-0 shadow-xs">
          <Camera size={22} />
        </div>
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
            Feature 03 · Product Evidence &amp; Photo Verification
          </p>
          <h1 className="text-2xl font-extrabold text-[#1A1A1A] tracking-tight mt-0.5">
            Photograph every item before dispatch
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Link the original pack-out photo to a barcode so damage complaints can be resolved from evidence.
          </p>
        </div>
      </header>

      <div className="grid gap-5 xl:grid-cols-[0.85fr_1.15fr]">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
              Order Item
            </div>
            <h2 className="mt-0.5 text-base font-bold text-[#1A1A1A]">Select a packed product</h2>
          </div>

          <select
            value={selected.barcode}
            onChange={(e) => {
              const next = products.find((product) => product.barcode === e.target.value) ?? products[0];
              setSelected(next);
              setPhoto(null);
              setFileName('No photo attached');
              setDecision('pending');
              setEvents(['Order packed · barcode scanned', 'Awaiting pre-dispatch photo']);
            }}
            className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2.5 text-sm font-medium text-[#1A1A1A] outline-none focus:border-[#6D28D9] focus:bg-white"
          >
            <option value={products[0].barcode}>Chips · 52 g</option>
            <option value={products[1].barcode}>Full cream milk · 1 L</option>
            <option value={products[2].barcode}>Atta · 5 kg</option>
          </select>

          <div className="rounded-xl border border-[#DDD6FE] bg-[#F3E8FF]/60 p-3.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[#6D28D9]">
              Barcode Link
            </div>
            <div className="mt-1 flex items-center gap-2 text-base font-bold text-[#1A1A1A]">
              <ScanBarcode size={18} className="text-[#6D28D9]" />
              {selected.barcode}
            </div>
            <div className="mt-1 text-xs text-slate-600">
              SKU {selected.sku} · {selected.category}
            </div>
          </div>

          <label className="flex h-36 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 text-center hover:border-[#F8CB46] hover:bg-[#FEF9C3]/30 transition-colors overflow-hidden">
            <input
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(e) => attachPhoto(e.target.files?.[0])}
            />
            {photo ? (
              <img
                src={photo}
                alt="Pre-dispatch product evidence"
                className="h-full w-full object-cover"
              />
            ) : (
              <>
                <ImagePlus size={26} className="mb-2 text-[#6D28D9]" />
                <span className="text-sm font-semibold text-[#1A1A1A]">
                  Upload or take pack-out photo
                </span>
                <span className="mt-1 text-xs text-slate-500">
                  JPG, PNG · stored locally for this simulation
                </span>
              </>
            )}
          </label>

          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Upload size={14} className="text-[#6D28D9]" />
            <span>{fileName}</span>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
                Complaint Resolution
              </div>
              <h2 className="mt-0.5 text-base font-bold text-[#1A1A1A]">
                Compare complaint against evidence
              </h2>
            </div>
            <span
              className={`rounded-full px-3 py-1 text-xs font-bold border ${
                decision === 'verified'
                  ? 'bg-[#F3E8FF] text-[#6D28D9] border-[#DDD6FE]'
                  : decision === 'review'
                  ? 'bg-[#FEF9C3] text-[#854D0E] border-[#FDE047]'
                  : 'bg-slate-100 text-slate-600 border-slate-200'
              }`}
            >
              {decision === 'verified'
                ? 'REFUND ELIGIBLE'
                : decision === 'review'
                ? 'MANUAL REVIEW'
                : 'AWAITING CHECK'}
            </span>
          </div>

          <label className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-sm font-medium text-[#1A1A1A] cursor-pointer">
            <input
              type="checkbox"
              checked={complaint}
              onChange={(e) => {
                setComplaint(e.target.checked);
                setDecision('pending');
              }}
              className="h-4 w-4 accent-[#6D28D9]"
            />
            Customer reported product damage
          </label>

          {complaint && (
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                Damage Type
                <select
                  value={damageType}
                  onChange={(e) => setDamageType(e.target.value)}
                  className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-[#1A1A1A] outline-none focus:border-[#6D28D9] focus:bg-white"
                >
                  <option>Crushed packaging</option>
                  <option>Leaking or torn pack</option>
                  <option>Missing item</option>
                  <option>Wrong item</option>
                </select>
              </label>
            </div>
          )}

          <div className="rounded-xl border border-[#DDD6FE] bg-[#F3E8FF]/45 p-4">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
              <ShieldCheck size={15} />
              Evidence Check
            </div>
            <div className="mt-3 space-y-2 text-sm text-slate-700">
              <div className="flex justify-between">
                <span>Barcode match</span>
                <b className="text-[#6D28D9]">Confirmed</b>
              </div>
              <div className="flex justify-between">
                <span>Pre-dispatch photo</span>
                <b className={photo ? 'text-[#6D28D9]' : 'text-amber-700'}>
                  {photo ? 'Attached' : 'Missing'}
                </b>
              </div>
              <div className="flex justify-between">
                <span>Complaint</span>
                <b className="text-[#1A1A1A]">{complaint ? damageType : 'None logged'}</b>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={verifyComplaint}
            className="inline-flex items-center gap-2 rounded-xl bg-[#F8CB46] hover:bg-[#EAB308] px-4 py-2.5 text-sm font-bold text-[#1A1A1A] shadow-xs transition-colors cursor-pointer"
          >
            Run evidence check
          </button>

          <div className="border-t border-slate-200 pt-4">
            <div className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500">
              Audit Trail
            </div>
            {events.map((event, index) => (
              <div key={`${event}-${index}`} className="mb-2 flex items-center gap-2 text-xs text-slate-700">
                <Check
                  size={14}
                  className={index === events.length - 1 ? 'text-[#6D28D9]' : 'text-slate-500'}
                />
                <span>{event}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
          <ClipboardCheck size={15} />
          Workflow Guarantees
        </div>
        <div className="mt-3 grid gap-4 sm:grid-cols-3">
          <div className="rounded-xl bg-slate-50 border border-slate-100 p-3.5">
            <b className="text-sm text-[#1A1A1A]">Chain of custody</b>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              Barcode, SKU, photo, picker and timestamp travel together in the dispatch record.
            </p>
          </div>
          <div className="rounded-xl bg-slate-50 border border-slate-100 p-3.5">
            <b className="text-sm text-[#1A1A1A]">Evidence-first refunds</b>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              A complaint with matching dispatch evidence can be auto-approved; missing evidence goes to review.
            </p>
          </div>
          <div className="rounded-xl bg-slate-50 border border-slate-100 p-3.5">
            <b className="text-sm text-[#1A1A1A]">Privacy-aware</b>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              This prototype stores the selected image only in browser memory and does not upload it.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
