import React, { useRef, useState } from "react";
import { coverFor } from "./prefs.js";
import { rupees } from "./ui.jsx";

const Heart = ({ on }) => (
  <svg viewBox="0 0 24 24" className={`w-7 h-7 ${on ? "fill-red-500 stroke-red-500 animate-pop" : "fill-none stroke-neutral-900"}`} strokeWidth="2" strokeLinejoin="round">
    <path d="M12 21s-7.5-4.6-9.6-9.2C1 8.4 3 5 6.4 5c2 0 3.5 1.1 4.3 2.4h.6C12.1 6.1 13.6 5 15.6 5 19 5 21 8.4 19.6 11.8 19.5 11.9 12 21 12 21z" />
  </svg>
);
const Bookmark = ({ on }) => (
  <svg viewBox="0 0 24 24" className={`w-7 h-7 ${on ? "fill-neutral-900" : "fill-none"} stroke-neutral-900`} strokeWidth="2" strokeLinejoin="round"><path d="M6 3h12v18l-6-4.5L6 21z" /></svg>
);
const Chat = () => (
  <svg viewBox="0 0 24 24" className="w-7 h-7 fill-none stroke-neutral-900" strokeWidth="2" strokeLinejoin="round"><path d="M21 12a8.5 8.5 0 0 1-12.3 7.6L3 21l1.4-5.4A8.5 8.5 0 1 1 21 12z" /></svg>
);
const Send = () => (
  <svg viewBox="0 0 24 24" className="w-7 h-7 fill-none stroke-neutral-900" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"><path d="M22 3 9.5 14.5M22 3l-7 18-5.5-6.5L3 9z" /></svg>
);

export default function PujaCard({ puja, onBook, onAsk, liked, saved, onLike, onSave, contact }) {
  const [open, setOpen] = useState(false);
  const [burst, setBurst] = useState(0);
  const lastTap = useRef(0);
  const full = puja.packages.find((p) => p.includes_materials);
  const basic = puja.packages[0];
  const [grad, emoji] = coverFor(puja.slug);

  // Double-tap the picture to like, like Instagram.
  const tap = () => {
    const now = Date.now();
    if (now - lastTap.current < 350) { if (!liked) onLike(puja.slug); setBurst(now); }
    lastTap.current = now;
  };
  const share = () => {
    const text = `${puja.name}: ${rupees(basic.price)}${full ? `, full package ${rupees(full.price)}` : ""}. Book Pandit Ji: ${location.origin}`;
    if (navigator.share) navigator.share({ title: puja.name, text }).catch(() => {});
    else window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener");
  };

  return (
    <article className="bg-white border border-neutral-200 rounded-2xl overflow-hidden shadow-sm" data-testid={`puja-${puja.slug}`}>
      <header className="flex items-center gap-3 px-4 py-3">
        <div className="p-[2px] rounded-full bg-ig"><div className="w-9 h-9 rounded-full bg-white flex items-center justify-center text-lg border-2 border-white">🪔</div></div>
        <div className="leading-tight">
          <div className="text-sm font-semibold">{contact?.name || "Pandit Ji"}</div>
          <div className="text-xs text-neutral-500 capitalize">{puja.category} · {puja.duration_label || `${puja.duration_min} min`}</div>
        </div>
        <div className="ml-auto text-right">
          <div className="text-lg font-extrabold bg-ig bg-clip-text text-transparent">{rupees(basic.price)}</div>
          <div className="text-[11px] text-neutral-500">onwards</div>
        </div>
      </header>

      <div onClick={tap} className={`relative aspect-[4/3] bg-gradient-to-br ${grad} flex flex-col items-center justify-center text-white select-none`}>
        <div className="text-7xl drop-shadow">{emoji}</div>
        <h3 className="mt-3 px-6 text-center text-2xl font-extrabold drop-shadow">{puja.name}</h3>
        {full && <span className="absolute top-3 left-3 rounded-full bg-white/90 text-neutral-900 text-xs font-semibold px-3 py-1">Full samagri package available</span>}
        {burst > 0 && <div key={burst} className="absolute inset-0 flex items-center justify-center pointer-events-none animate-heart text-8xl">❤️</div>}
      </div>

      <div className="px-4 pt-3 flex items-center gap-4">
        <button type="button" onClick={() => onLike(puja.slug)} aria-label={liked ? "Remove from favourites" : "Add to favourites"} aria-pressed={liked}><Heart on={liked} /></button>
        <button type="button" onClick={() => onAsk(puja)} aria-label="Enquire about this puja"><Chat /></button>
        <button type="button" onClick={share} aria-label="Share"><Send /></button>
        <button type="button" onClick={() => onSave(puja.slug)} aria-label={saved ? "Unsave" : "Save"} aria-pressed={saved} className="ml-auto"><Bookmark on={saved} /></button>
      </div>

      <div className="px-4 pb-4 pt-2 text-sm">
        <p><b>{puja.name}</b> <span className="text-neutral-700">{puja.description}</span></p>
        {full && <p className="mt-1 text-neutral-500">Full package with all samagri: <b className="text-neutral-900">{rupees(full.price)}</b></p>}
        <button type="button" onClick={() => setOpen(!open)} className="mt-1 text-neutral-500">{open ? "Hide materials" : `View ${puja.materials.length} materials`}</button>
        {open && <ul className="mt-2 flex flex-wrap gap-2 animate-rise">{puja.materials.map((m) => <li key={m} className="text-xs rounded-full bg-neutral-100 px-3 py-1">{m}</li>)}</ul>}
        <div className="mt-3 grid grid-cols-2 gap-3">
          <button type="button" onClick={() => onBook(puja)} className="rounded-xl bg-ig text-white font-semibold py-2.5 hover:brightness-110 active:scale-[.98] transition">Book now</button>
          <button type="button" onClick={() => onAsk(puja)} className="rounded-xl border border-neutral-300 font-semibold py-2.5 hover:bg-neutral-100 active:scale-[.98] transition">Enquire</button>
        </div>
      </div>
    </article>
  );
}
