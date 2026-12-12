import React from "react";
import { btnOutline, btnPrimary, rupees } from "./ui.jsx";

export default function PujaCard({ puja, onBook, onAsk }) {
  const full = puja.packages.find((p) => p.includes_materials);
  const basic = puja.packages[0];
  return (
    <div className="rounded-2xl shadow-md bg-white border border-amber-100 hover:shadow-lg transition p-5 flex flex-col" data-testid={`puja-${puja.slug}`}>
      <div className="flex items-start justify-between gap-4">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-amber-700 font-semibold">{puja.category}</span>
          <h3 className="text-lg font-semibold text-slate-800">{puja.name}</h3>
          <p className="text-sm text-slate-600 mt-1">{puja.description}</p>
        </div>
        <div className="text-right shrink-0">
          <div className="text-xl font-bold text-amber-700">{rupees(basic.price)}</div>
          <div className="text-xs text-slate-500">Duration: {puja.duration_label || `${puja.duration_min} min`}</div>
        </div>
      </div>
      {full && (
        <div className="mt-3 text-xs rounded-lg bg-amber-50 border border-amber-100 text-amber-900 px-3 py-2">
          Full package with all samagri: <b>{rupees(full.price)}</b>
        </div>
      )}
      <div className="mt-4">
        <div className="text-sm font-medium text-slate-700 mb-1">Materials:</div>
        <ul className="text-sm text-slate-600 list-disc pl-5 space-y-1">
          {puja.materials.map((m) => <li key={m}>{m}</li>)}
        </ul>
      </div>
      <div className="mt-5 grid grid-cols-2 gap-3 mt-auto pt-5">
        <button type="button" onClick={() => onBook(puja)} className={btnPrimary}>Book now</button>
        <button type="button" onClick={() => onAsk(puja)} className={btnOutline}>Enquire</button>
      </div>
    </div>
  );
}
