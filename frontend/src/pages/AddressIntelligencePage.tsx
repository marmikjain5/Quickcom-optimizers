import React, { useState } from "react";
import { MapPinned, ScanLine } from "lucide-react";

type Parsed = { society: string; block: string; floor: string; flat: string; landmark: string };
const empty: Parsed = {
  society: "Not detected",
  block: "Not detected",
  floor: "Not detected",
  flat: "Not detected",
  landmark: "Not detected",
};

function parse(text: string): Parsed {
  const value = (pattern: RegExp) =>
    text.match(pattern)?.[1]?.trim().replace(/[,.]$/, "") || "Not detected";
  const societyMatch = value(/(?:society|apartment|residency)\s*[:\-]?\s*([^,|]+)/i);
  return {
    society:
      societyMatch !== "Not detected"
        ? societyMatch
        : text.split(",")[0]?.trim() || "Not detected",
    block: value(/(?:block|tower|wing)\s*[:\-]?\s*([\w-]+)/i),
    floor: value(/(?:floor|flr)\s*[:\-]?\s*([\w-]+(?:st|nd|rd|th)?)/i),
    flat: value(/(?:flat|apt|unit)\s*(?:no\.?|number)?\s*[:\-]?\s*([\w-]+)/i),
    landmark: value(/(?:near|landmark|opposite|behind)\s*[:\-]?\s*([^,|]+)/i),
  };
}

export const AddressIntelligencePage: React.FC = () => {
  const [raw, setRaw] = useState(
    "Prestige Lakeside Habitat, Block B, 3rd Floor, Flat 302, near clubhouse, Bengaluru"
  );
  const [parsed, setParsed] = useState<Parsed>(empty);

  return (
    <div className="space-y-6 text-[#1A1A1A]">
      <header className="bg-white rounded-2xl border border-slate-200 p-5 sm:p-6 shadow-xs flex flex-col sm:flex-row sm:items-center gap-4">
        <div className="w-11 h-11 rounded-xl bg-[#F8CB46] text-[#1A1A1A] flex items-center justify-center shrink-0 shadow-xs">
          <MapPinned size={22} />
        </div>
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
            Feature 05 · Address Intelligence
          </p>
          <h1 className="text-2xl font-extrabold text-[#1A1A1A] tracking-tight mt-0.5">
            Rider-ready address parser
          </h1>
          <p className="mt-0.5 text-sm text-slate-600">
            Structure delivery instructions into society, block, floor, flat and landmark.
          </p>
        </div>
      </header>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-xs space-y-5">
        <label className="block text-sm font-semibold text-[#1A1A1A]">
          Full delivery address
          <textarea
            value={raw}
            onChange={(e) => setRaw(e.target.value)}
            className="mt-2 min-h-28 w-full rounded-xl border border-slate-300 bg-slate-50 p-3.5 text-sm text-[#1A1A1A] outline-none focus:border-[#6D28D9] focus:bg-white"
          />
        </label>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => setParsed(parse(raw))}
            className="inline-flex items-center gap-2 rounded-xl bg-[#F8CB46] hover:bg-[#EAB308] px-4 py-2.5 text-sm font-bold text-[#1A1A1A] shadow-xs transition-colors cursor-pointer"
          >
            <ScanLine size={16} />
            Parse address
          </button>
          <button
            type="button"
            onClick={() => setParsed(empty)}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-[#F3E8FF] hover:border-[#DDD6FE] hover:text-[#6D28D9] transition-colors cursor-pointer"
          >
            Clear output
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {(Object.keys(parsed) as (keyof Parsed)[]).map((key) => {
            const detected = parsed[key] !== "Not detected";
            return (
              <div
                key={key}
                className={`rounded-xl border p-3.5 ${
                  detected
                    ? "bg-[#F3E8FF]/55 border-[#DDD6FE]"
                    : "bg-slate-50 border-slate-200"
                }`}
              >
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#6D28D9]">
                  {key}
                </div>
                <div className="mt-1 text-sm font-bold text-[#1A1A1A]">{parsed[key]}</div>
              </div>
            );
          })}
        </div>

        <p className="text-xs text-slate-500">
          Current parser uses local pattern matching. The local GPU language-model integration has
          not been added yet.
        </p>
      </section>
    </div>
  );
};
