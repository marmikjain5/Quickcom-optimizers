import React, { useEffect, useState } from "react";
import { CheckCircle2, MapPin, ScanLine, AlertCircle, LoaderCircle } from "lucide-react";

type AddressFields = {
  society: string;
  block: string;
  floor: string;
  flat: string;
  landmark: string;
  tower?: string;
  locality?: string;
  city?: string;
  pincode?: string;
  confidence: number;
  needs_confirmation?: boolean;
};

const EVIDENCE = {
  wrongPinRate: 0.25,
  landmarkRate: 0.8,
  structuredRate: 0.3,
  gpsWithin50m: 0.5,
  unlocatableRate: 0.28,
  assistRecoveryAssumption: 0.6,
};

function parseAddress(raw: string): AddressFields {
  const t = raw.replace(/\s+/g, " ").trim();
  const get = (re: RegExp, fallback = "Not detected") =>
    t.match(re)?.[1]?.trim().replace(/[,.]$/, "") || fallback;

  const values = {
    society: get(
      /(?:society|apartment|residency|residences?)\s*[:\-]?\s*([^,|]+)/i,
      get(/^([^,|]+?)(?:,|\s+(?:block|tower|floor|flat)\b)/i)
    ),
    block: get(/(?:block|tower|wing)\s*[:\-]?\s*([A-Za-z0-9-]+)/i),
    floor: get(/(?:floor|flr)\s*[:\-]?\s*([A-Za-z0-9-]+(?:st|nd|rd|th)?)/i),
    flat: get(/(?:flat|apt|unit)\s*(?:no\.?|number)?\s*[:\-]?\s*([A-Za-z0-9-]+)/i),
    landmark: get(/(?:near|landmark|opposite|behind)\s*[:\-]?\s*([^,|]+)/i),
  };

  const detected = Object.values(values).filter((v) => v !== "Not detected").length;
  return { ...values, confidence: Math.round((detected / 5) * 100) };
}

const ITEMS: [keyof Omit<AddressFields, "confidence">, string][] = [
  ["society", "Society"],
  ["block", "Block"],
  ["floor", "Floor"],
  ["flat", "Flat"],
  ["landmark", "Landmark"],
];

export const AddressIntelligencePage: React.FC = () => {
  const [raw, setRaw] = useState(
    "Prestige Lakeside Habitat, Block B, 3rd Floor, Flat 302, near clubhouse, Varthur, Bengaluru"
  );
  const [fields, setFields] = useState<AddressFields>(() => parseAddress(raw));
  const [busy, setBusy] = useState(false);
  const [modelReady, setModelReady] = useState<boolean | null>(null);
  const [providerLabel, setProviderLabel] = useState("Checking parser status…");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/address-intelligence/status").then(r => r.json()).then(data => {
      setModelReady(Boolean(data.available));
      setProviderLabel(data.grok_configured
        ? `Grok · ${data.model} · Ollama fallback ${data.ollama_installed ? "ready" : "not running"}`
        : data.ollama_installed
          ? `Ollama fallback · ${data.model} · add XAI_API_KEY for Grok`
          : "Grok key missing · Ollama fallback unavailable");
    }).catch(() => { setModelReady(false); setProviderLabel("Parser status unavailable"); });
  }, []);

  const runModel = async () => {
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/address-intelligence/parse", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ address: raw }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Address parsing failed");
      setFields(data.fields);
      setModelReady(true);
      setProviderLabel(`Parsed with ${data.source === "grok" ? "Grok" : "Ollama fallback"} · ${data.model}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reach the address parsing providers");
      setModelReady(false);
    } finally { setBusy(false); }
  };
  const baselineRisk = EVIDENCE.wrongPinRate * EVIDENCE.unlocatableRate;
  const recovered = baselineRisk * EVIDENCE.assistRecoveryAssumption;

  return (
    <div className="space-y-6">
      <section className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs">
        <div className="flex items-start gap-4">
          <div className="w-11 h-11 rounded-2xl bg-[#222026] text-white flex items-center justify-center shrink-0">
            <ScanLine className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#FC3708]">
              Feature 05 · Rider Address Intelligence
            </div>
            <h1 className="text-2xl font-bold text-slate-900 mt-0.5">
              Turn long addresses into rider-ready instructions
            </h1>
            <p className="text-sm text-slate-600 mt-1">
              Automatically extract society, block, floor, flat, and landmark fields before dispatch
              so riders locate doors without repeated calls. Output maps directly into Feature 01&apos;s{" "}
              <code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">StructuredAddress</code>.
            </p>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-4">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Input / Customer Address
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-0.5">Paste a delivery address</h2>
            <div className={`mt-2 inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${modelReady ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800"}`}>
              {modelReady === null ? "Checking parser…" : providerLabel}
            </div>
          </div>

          <textarea
            value={raw}
            onChange={(e) => setRaw(e.target.value)}
            rows={4}
            className="w-full rounded-xl border border-slate-300 bg-slate-50 p-3 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-violet-500"
          />

          <button
            type="button"
            onClick={runModel}
            disabled={busy || raw.trim().length < 5}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#FC3708] text-white text-sm font-semibold hover:bg-[#E02F05] transition-colors"
          >
            {busy ? <LoaderCircle className="w-4 h-4 animate-spin" /> : <ScanLine className="w-4 h-4" />}
            {busy ? "Parsing address…" : "Parse address"}
          </button>
          {error && <p role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{error}</p>}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
            {[...ITEMS, ["city", "City"], ["pincode", "PIN code"] as const].map(([key, label]) => (
              <div key={key} className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  {label}
                </div>
                <div className="text-sm font-semibold text-slate-900 mt-0.5">{fields[key as keyof AddressFields] || "Not detected"}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-4">
          <div className="flex items-start justify-between">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Dispatch Payload
              </div>
              <h2 className="text-base font-bold text-slate-900 mt-0.5">Rider App View</h2>
            </div>
            <div className="text-right">
              <div
                className={`text-2xl font-bold ${
                  fields.confidence >= 80 ? "text-emerald-600" : "text-amber-600"
                }`}
              >
                {fields.confidence}%
              </div>
              <div className="text-xs text-slate-500">parse confidence</div>
            </div>
          </div>

          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-800">
              {fields.confidence >= 80 && !fields.needs_confirmation ? (
                <>
                  <CheckCircle2 className="w-4 h-4" /> Verified Delivery Location
                </>
              ) : (
                <>
                  <AlertCircle className="w-4 h-4 text-amber-600" />
                  <span className="text-amber-800">Needs Customer Confirmation</span>
                </>
              )}
            </div>
            <div className="space-y-2">
              {[...ITEMS, ["tower", "Tower"], ["locality", "Locality"], ["city", "City"], ["pincode", "PIN code"] as const].map(([key, label]) => (
                <div
                  key={key}
                  className="flex justify-between text-sm border-b border-emerald-200/70 pb-1.5 last:border-b-0 last:pb-0"
                >
                  <span className="text-emerald-800/80">{label}</span>
                  <span className="font-semibold text-slate-900">{fields[key as keyof AddressFields] || "Not detected"}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="flex items-start gap-2 rounded-xl border border-[#FFD1C2] bg-[#FFF1EC] p-3 text-xs text-[#222026]">
            <MapPin className="w-4 h-4 shrink-0 mt-0.5 text-[#FC3708]" />
            <span>
              Below 80% confidence flags the order for customer confirmation before dispatch.
              Parsed fields recover ~<strong>{(recovered * 100).toFixed(1)} pp</strong> of modeled
              address-failure risk (pilot assumption: 60% recovery).
            </span>
          </div>
        </section>
      </div>

      <section className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
          Public Evidence Used in Model
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xl font-bold text-slate-900">20–30%</div>
            <p className="text-xs text-slate-600 mt-1">
              of written Indian PIN codes were reported incorrect.
            </p>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xl font-bold text-slate-900">80%</div>
            <p className="text-xs text-slate-600 mt-1">
              of addresses rely on a landmark (~400 m avg distance to door).
            </p>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xl font-bold text-slate-900">30%</div>
            <p className="text-xs text-slate-600 mt-1">
              of addresses follow a structured street format.
            </p>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xl font-bold text-slate-900">50%</div>
            <p className="text-xs text-slate-600 mt-1">
              of sampled captured locations were within 50 m accuracy.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
};

export default AddressIntelligencePage;
