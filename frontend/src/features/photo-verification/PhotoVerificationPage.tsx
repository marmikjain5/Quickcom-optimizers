import React, { useEffect, useState } from "react";
import {
  Camera,
  CheckCircle2,
  ClipboardCheck,
  ImagePlus,
  ScanBarcode,
  ShieldCheck,
  Upload,
  AlertTriangle,
} from "lucide-react";

type Product = { name: string; barcode: string; sku: string; category: string };

const PRODUCTS: Product[] = [
  { name: "Classic salted chips · 52 g", barcode: "8901030895124", sku: "SNK-CHP-052", category: "Snacks" },
  { name: "Full cream milk · 1 L", barcode: "8901063011458", sku: "DAI-MIL-001", category: "Dairy" },
  { name: "Aashirvaad atta · 5 kg", barcode: "8901207035112", sku: "GRO-ATT-005", category: "Staples" },
];

export const PhotoVerificationPage: React.FC = () => {
  const [selected, setSelected] = useState<Product>(PRODUCTS[0]);
  const [photo, setPhoto] = useState<string | null>(null);
  const [fileName, setFileName] = useState("No photo attached");
  const [complaint, setComplaint] = useState(false);
  const [damageType, setDamageType] = useState("Crushed packaging");
  const [decision, setDecision] = useState<"pending" | "verified" | "review">("pending");
  const [events, setEvents] = useState<string[]>([
    "Order packed · barcode scanned",
    "Awaiting pre-dispatch photo",
  ]);

  useEffect(() => {
    return () => {
      if (photo?.startsWith("blob:")) URL.revokeObjectURL(photo);
    };
  }, [photo]);

  const attachPhoto = (file?: File) => {
    if (!file) return;
    if (photo?.startsWith("blob:")) URL.revokeObjectURL(photo);
    setPhoto(URL.createObjectURL(file));
    setFileName(file.name);
    setDecision("pending");
    setEvents([
      "Order packed · barcode scanned",
      `Photo linked · ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`,
      "Ready for dispatch",
    ]);
  };

  const verifyComplaint = () => {
    const nextDecision = complaint && photo ? "verified" : "review";
    setDecision(nextDecision);
    setEvents((prev) => [
      ...prev,
      nextDecision === "verified"
        ? `Complaint checked against dispatch photo (${damageType}) · refund eligible`
        : "Manual review requested · photo evidence incomplete",
    ]);
  };

  return (
    <div className="space-y-6">
      <section className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs">
        <div className="flex items-start gap-4">
          <div className="w-11 h-11 rounded-2xl bg-[#FC3708] text-white flex items-center justify-center shrink-0">
            <Camera className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#FC3708]">
              Feature 03 · Pre-Delivery Product Evidence
            </div>
            <h1 className="text-2xl font-bold text-slate-900 mt-0.5">
              Photograph every item before dispatch
            </h1>
            <p className="text-sm text-slate-600 mt-1">
              Link the original pack-out photo to its barcode so customer damage complaints can be
              verified quickly against dispatch evidence.
            </p>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-5 bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-4">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Order Item
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-0.5">Select a packed product</h2>
          </div>

          <select
            value={selected.barcode}
            onChange={(e) => {
              const next = PRODUCTS.find((p) => p.barcode === e.target.value) ?? PRODUCTS[0];
              setSelected(next);
              setPhoto(null);
              setFileName("No photo attached");
              setDecision("pending");
              setEvents(["Order packed · barcode scanned", "Awaiting pre-dispatch photo"]);
            }}
            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-amber-500"
          >
            {PRODUCTS.map((p) => (
              <option key={p.barcode} value={p.barcode}>
                {p.name}
              </option>
            ))}
          </select>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Barcode Link
            </div>
            <div className="mt-1 flex items-center gap-2 text-base font-bold text-slate-900 font-mono">
              <ScanBarcode className="w-5 h-5 text-[#FC3708]" />
              {selected.barcode}
            </div>
            <div className="text-xs text-slate-500 mt-1">
              SKU {selected.sku} · {selected.category}
            </div>
          </div>

          <label className="flex h-44 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 text-center hover:border-amber-500 transition-colors overflow-hidden">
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
              <div className="px-4">
                <ImagePlus className="w-7 h-7 mx-auto mb-2 text-[#FC3708]" />
                <div className="text-sm font-semibold text-slate-800">
                  Upload or take pack-out photo
                </div>
                <div className="text-xs text-slate-500 mt-1">
                  JPG, PNG · linked locally for this verification workflow
                </div>
              </div>
            )}
          </label>

          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Upload className="w-3.5 h-3.5" />
            <span className="truncate">{fileName}</span>
          </div>
        </section>

        <section className="lg:col-span-7 bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Complaint Verification
              </div>
              <h2 className="text-base font-bold text-slate-900 mt-0.5">
                Compare claim with original dispatch photo
              </h2>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${
                photo
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-slate-100 text-slate-600 border-slate-200"
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              {photo ? "Evidence Linked" : "Photo Pending"}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
              <label className="flex items-center gap-2.5 text-sm font-medium text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={complaint}
                  onChange={(e) => setComplaint(e.target.checked)}
                  className="w-4 h-4 accent-amber-600"
                />
                Customer reported damage
              </label>

              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Damage category
                </label>
                <select
                  value={damageType}
                  onChange={(e) => setDamageType(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option>Crushed packaging</option>
                  <option>Seal broken / leaked</option>
                  <option>Wrong item packed</option>
                  <option>Expired / spoiled</option>
                </select>
              </div>

              <button
                type="button"
                onClick={verifyComplaint}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-full bg-[#222026] text-white text-sm font-semibold hover:bg-[#FC3708] transition-colors"
              >
                <ClipboardCheck className="w-4 h-4" />
                Verify Against Dispatch Photo
              </button>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 flex flex-col justify-center">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                Resolution Status
              </div>
              {decision === "pending" && (
                <div className="text-sm text-slate-600">
                  Attach a pack-out photo, toggle damage claim, and click{" "}
                  <strong>Verify Against Dispatch Photo</strong>.
                </div>
              )}
              {decision === "verified" && (
                <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-emerald-800 space-y-1">
                  <div className="flex items-center gap-1.5 font-semibold text-sm">
                    <CheckCircle2 className="w-4 h-4" /> Refund Approved
                  </div>
                  <p className="text-xs">
                    Barcode <strong>{selected.barcode}</strong> matches original dispatch photo.
                    Claim ({damageType}) verified for instant refund.
                  </p>
                </div>
              )}
              {decision === "review" && (
                <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-amber-800 space-y-1">
                  <div className="flex items-center gap-1.5 font-semibold text-sm">
                    <AlertTriangle className="w-4 h-4" /> Manual Review Required
                  </div>
                  <p className="text-xs">
                    Either no dispatch photo is linked yet or no damage complaint is checked.
                  </p>
                </div>
              )}
            </div>
          </div>

          <div className="border-t border-slate-200 pt-4">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
              Audit Timeline
            </div>
            <ul className="space-y-1.5">
              {events.map((ev, i) => (
                <li
                  key={`${ev}-${i}`}
                  className="flex items-center gap-2 text-xs text-slate-700 bg-slate-50 rounded-lg px-3 py-2 border border-slate-200"
                >
                  <span className="w-2 h-2 rounded-full bg-[#FC3708] shrink-0" />
                  {ev}
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </div>
  );
};

export default PhotoVerificationPage;
