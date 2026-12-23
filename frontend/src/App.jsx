import React, { useCallback, useEffect, useRef, useState } from "react";
import { API, auth, get, mine } from "./api.js";
import AuthModal from "./AuthModal.jsx";
import BookingForm from "./BookingForm.jsx";
import BookingView from "./BookingView.jsx";
import EnquiryForm from "./EnquiryForm.jsx";
import Admin from "./Admin.jsx";
import PanditHome from "./PanditHome.jsx";
import PujaCard from "./PujaCard.jsx";
import { FESTIVAL_EMOJI, useSet } from "./prefs.js";
import { ErrorBox, fmtWhen, rupees, Section, StatusBadge, Toast } from "./ui.jsx";

// Used only until the server answers, so the page never shows empty contact details.
const FALLBACK_CONTACT = { name: "Pandit Ji", phone: "", whatsapp: "", address: "", email: "" };

export default function App() {
  const [meta, setMeta] = useState(null);
  const [pujas, setPujas] = useState([]);
  const [festivals, setFestivals] = useState([]);
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState(auth.user());
  const [showAuth, setShowAuth] = useState(false);
  const [preset, setPreset] = useState(null);
  const [enqPreset, setEnqPreset] = useState(null);
  const [orderId, setOrderId] = useState(null);
  const [myBookings, setMyBookings] = useState([]);
  const [toast, setToast] = useState(null);
  const toastTimer = useRef();
  const [view, setView] = useState("site");
  const [liked, toggleLike] = useSet("liked");
  const [saved, toggleSave] = useSet("saved");
  const [onlySaved, setOnlySaved] = useState(false);

  const notify = useCallback((text, kind = "ok") => {
    setToast({ text, kind });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 5000);
  }, []);

  const scrollTo = (id) => setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);

  // Static info once.
  const loadBase = useCallback(async () => {
    setLoadErr("");
    try {
      const [m, f] = await Promise.all([get("/meta"), get("/festivals")]);
      setMeta(m); setFestivals(f.results);
    } catch (e) { setLoadErr(e.message); }
  }, []);
  useEffect(() => { loadBase(); }, [loadBase]);

  // Pujas, re-fetched when searching or filtering (the server does the searching).
  useEffect(() => {
    let live = true;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const qs = new URLSearchParams({ ...(query.trim() ? { q: query.trim() } : {}), ...(category ? { category } : {}) });
        const r = await get(`/pujas?${qs}`);
        if (live) { setPujas(r.results); setLoadErr(""); }
      } catch (e) { if (live) setLoadErr(e.message); }
      finally { if (live) setLoading(false); }
    }, query ? 300 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [query, category]);

  // Full list for the form selects (not affected by the search box).
  const [allPujas, setAllPujas] = useState([]);
  useEffect(() => { get("/pujas").then((r) => setAllPujas(r.results)).catch(() => {}); }, []);

  const refreshMine = useCallback(async () => {
    const local = mine.all();
    const rows = [];
    if (auth.access) {
      try { rows.push(...(await get("/me/bookings")).results); } catch { /* not logged in any more */ }
    }
    for (const { orderId: id } of local) {
      if (rows.some((r) => r.order_id === id)) continue;
      try { rows.push(await get(`/bookings/${id}`, { guestOrder: id })); } catch { /* expired token */ }
    }
    setMyBookings(rows);
  }, []);
  useEffect(() => { refreshMine(); }, [refreshMine, user, orderId]);

  const goSite = (id) => { setView("site"); scrollTo(id); };
  const book = (p) => { setPreset({ slug: p.slug, n: Date.now() }); scrollTo("booking"); };
  const ask = (p) => { setEnqPreset({ slug: p.slug, n: Date.now() }); scrollTo("enquiry"); };
  const festivalChip = (f) => { setPreset({ festival: f, n: Date.now() }); scrollTo("booking"); notify(`${f} selected. Now choose your puja, date and time.`); };
  const openBooking = (id) => { setOrderId(id); scrollTo("status"); };
  const logout = async () => {
    try { await fetch(`${API}/api/v1/auth/logout`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: auth.refresh }) }); } catch { /* ignore */ }
    auth.clear(); setUser(null); setMyBookings([]); setView("site"); notify("Logged out.");
  };

  const c = meta?.pandit ?? FALLBACK_CONTACT;
  const isAdmin = user?.role === "admin";
  const isPandit = user?.role === "pandit";
  const shown = onlySaved ? pujas.filter((p) => saved.includes(p.slug)) : pujas;
  const Tab = ({ onClick, label, icon, active }) => (
    <button type="button" onClick={onClick} className={`flex flex-col items-center gap-0.5 text-[11px] ${active ? "text-neutral-900 font-semibold" : "text-neutral-500"}`}><span className="text-xl leading-none">{icon}</span>{label}</button>
  );

  return (
    <div className="min-h-screen pb-24 md:pb-10" id="top">
      <header className="bg-white/90 backdrop-blur border-b border-neutral-200 sticky top-0 z-30">
        <div className="max-w-3xl mx-auto px-4 h-14 flex items-center justify-between gap-3">
          <button type="button" onClick={() => { setView("site"); window.scrollTo({ top: 0, behavior: "smooth" }); }} className="flex items-center gap-2">
            <span className="text-2xl">🪔</span>
            <span className="text-xl font-extrabold bg-ig bg-clip-text text-transparent">Pandit Ji Pooja</span>
          </button>
          <div className="flex items-center gap-3 text-sm">
            {isAdmin && <button type="button" onClick={() => setView(view === "admin" ? "site" : "admin")} className="rounded-full bg-neutral-900 text-white px-3 py-1 text-xs font-semibold" data-testid="admin-btn">{view === "admin" ? "Website" : "Dashboard"}</button>}
            {isPandit && <button type="button" onClick={() => setView(view === "pandit" ? "site" : "pandit")} className="rounded-full bg-neutral-900 text-white px-3 py-1 text-xs font-semibold" data-testid="pandit-btn">{view === "pandit" ? "Website" : "My jobs"}</button>}
            {user ? (
              <><span className="hidden sm:inline text-neutral-600">Hi, {user.name.split(" ")[0]}</span><button onClick={logout} className="font-semibold text-pink-600">Logout</button></>
            ) : (
              <button onClick={() => setShowAuth(true)} className="rounded-lg bg-ig text-white px-4 py-1.5 text-sm font-semibold" data-testid="login-btn">Login</button>
            )}
          </div>
        </div>
      </header>

      {view === "admin" && isAdmin ? <Admin notify={notify} /> : view === "pandit" && isPandit ? <PanditHome notify={notify} /> : (<>
      <section className="max-w-3xl mx-auto px-4 pt-4" aria-label="Festival advance booking">
        <div className="flex gap-4 overflow-x-auto no-scrollbar py-2" data-testid="stories">
          {festivals.length === 0 && Array.from({ length: 6 }).map((_, i) => <div key={i} className="shrink-0 w-[72px] h-[72px] rounded-full skeleton" />)}
          {festivals.map((f, i) => (
            <button key={f} type="button" onClick={() => festivalChip(f)} className="shrink-0 w-[76px] flex flex-col items-center gap-1 group" style={{ animationDelay: `${i * 40}ms` }}>
              <span className="p-[3px] rounded-full bg-ig group-active:scale-95 transition"><span className="flex w-[66px] h-[66px] items-center justify-center rounded-full bg-white border-[3px] border-white text-3xl">{FESTIVAL_EMOJI[f] || "🕉️"}</span></span>
              <span className="text-[11px] leading-tight text-center text-neutral-700 line-clamp-2">{f}</span>
            </button>
          ))}
        </div>
        <p className="text-xs text-neutral-500 mt-1">Tap a festival to book in advance. Festival dates need a {meta?.rules.festival_advance_percent ?? 50}% advance.</p>
      </section>

      <section className="max-w-3xl mx-auto px-4 mt-6">
        <div className="rounded-2xl bg-ig text-white p-6 shadow-sm">
          <h1 className="text-2xl md:text-3xl font-extrabold leading-tight">Book trusted puja &amp; rituals with {c.name}</h1>
          <p className="mt-2 text-white/90 text-sm md:text-base">Pick a free slot, choose Pandit Ji only or a full package with all samagri, pay the advance online and get confirmation on WhatsApp.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <a href="#booking" className="rounded-xl bg-white text-neutral-900 font-semibold px-5 py-2.5 active:scale-[.98] transition">Book now</a>
            <a href="#enquiry" className="rounded-xl border border-white/70 font-semibold px-5 py-2.5 active:scale-[.98] transition">Ask a question</a>
            {c.phone && <a href={`tel:${c.phone.replace(/\s/g, "")}`} className="rounded-xl border border-white/70 font-semibold px-5 py-2.5">Call {c.phone}</a>}
          </div>
        </div>
      </section>

      <Section id="pujas" title="Pujas &amp; rituals" subtitle="Transparent pricing. Heart the ones you like, then book.">
        <ErrorBox message={loadErr} onRetry={() => { loadBase(); setQuery((q) => q + ""); }} />
        <div className="flex flex-wrap items-center gap-2 my-4">
          <input type="search" placeholder="Search puja or material…" aria-label="Search pujas" value={query} onChange={(e) => setQuery(e.target.value)}
                 className="w-full rounded-xl border border-neutral-300 bg-neutral-100 px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-pink-500 focus:bg-white" data-testid="search" />
          <div className="flex gap-2 overflow-x-auto no-scrollbar">
            {[["", "All"], ["puja", "Pujas"], ["ritual", "Rituals"]].map(([k, label]) => (
              <button key={k} type="button" onClick={() => { setCategory(k); setOnlySaved(false); }}
                      className={`rounded-full px-4 py-1.5 text-sm font-semibold border whitespace-nowrap ${!onlySaved && category === k ? "bg-neutral-900 text-white border-neutral-900" : "bg-white border-neutral-300"}`}>{label}</button>
            ))}
            <button type="button" onClick={() => setOnlySaved(!onlySaved)} className={`rounded-full px-4 py-1.5 text-sm font-semibold border whitespace-nowrap ${onlySaved ? "bg-neutral-900 text-white border-neutral-900" : "bg-white border-neutral-300"}`}>🔖 Saved ({saved.length})</button>
          </div>
        </div>
        {loading && <div className="space-y-6">{[0, 1].map((i) => <div key={i} className="h-96 rounded-2xl skeleton" />)}</div>}
        {!loading && !loadErr && shown.length === 0 && <div className="text-neutral-600 text-sm">{onlySaved ? "Nothing saved yet. Tap the bookmark on a puja to keep it here." : <>Nothing matches “{query}”. Try another word, or <a href="#enquiry" className="underline text-pink-600">ask Pandit Ji</a>.</>}</div>}
        <div className="space-y-6">
          {!loading && shown.map((p) => <PujaCard key={p.slug} puja={p} onBook={book} onAsk={ask} contact={c}
            liked={liked.includes(p.slug)} saved={saved.includes(p.slug)} onLike={toggleLike} onSave={toggleSave} />)}
        </div>
      </Section>

      <Section id="booking" title="Book a Puja" subtitle="Choose a date, pick a free slot, and pay the advance to confirm.">
        {allPujas.length > 0 && meta ? (
          <BookingForm pujas={allPujas} festivals={festivals} meta={meta} preset={preset} loggedIn={!!user} notify={notify} onCreated={openBooking} />
        ) : <div className="text-neutral-500">{loadErr ? "The booking form needs the server. Please retry above." : "Loading…"}</div>}
      </Section>

      <Section id="status" title="My Bookings" subtitle="Track payment and confirmation. Bookings made on this device are listed here.">
        {myBookings.length > 0 && (
          <div className="grid gap-2 mb-5" data-testid="my-bookings">
            {myBookings.map((b) => (
              <button key={b.order_id} type="button" onClick={() => openBooking(b.order_id)}
                      className={`text-left rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2 hover:bg-neutral-50 ${orderId === b.order_id ? "border-pink-500 bg-pink-50" : "border-neutral-200 bg-white"}`}>
                <span><b>{b.order_id}</b> · {b.puja.name} · {fmtWhen(b.start_at)} · {rupees(b.pricing.total)}</span>
                <StatusBadge status={b.status} />
              </button>
            ))}
          </div>
        )}
        {orderId ? <BookingView key={orderId} orderId={orderId} meta={meta} notify={notify} onClose={() => setOrderId(null)} />
          : <p className="text-sm text-neutral-600">{myBookings.length ? "Select a booking above to see its payment and receipt." : "No bookings yet. After you reserve a slot it will appear here."}</p>}
      </Section>

      <Section id="enquiry" title="Enquiry" subtitle="Questions about a ritual, muhurat, custom requirements or group bookings? Ask Pandit Ji.">
        <EnquiryForm pujas={allPujas} preset={enqPreset} loggedIn={!!user} />
      </Section>

      <Section id="contact" title="Contact" subtitle="Reach out for muhurat and custom rituals">
        <div className="bg-white rounded-2xl border border-neutral-200 p-5 grid md:grid-cols-3 gap-6">
          <div>
            <div className="text-sm text-neutral-600">Pandit Ji</div>
            <div className="text-lg font-bold text-neutral-800">{c.name}</div>
            {c.phone && <div className="text-sm text-neutral-600">Phone: <a className="hover:underline" href={`tel:${c.phone.replace(/\s/g, "")}`}>{c.phone}</a></div>}
            {c.whatsapp && <div className="text-sm text-neutral-600">WhatsApp: <a className="hover:underline" href={`https://wa.me/${c.whatsapp}`} target="_blank" rel="noreferrer">wa.me/{c.whatsapp}</a></div>}
            {c.email && <div className="text-sm text-neutral-600">Email: <a className="hover:underline" href={`mailto:${c.email}`}>{c.email}</a></div>}
            {c.address && <div className="text-sm text-neutral-600">Address: {c.address}</div>}
          </div>
          <div className="md:col-span-2 rounded-2xl border border-neutral-200 p-4 text-sm text-neutral-700 bg-neutral-50">
            <div className="font-semibold text-neutral-900">WhatsApp notifications</div>
            <p className="mt-1">Once you book or send an enquiry, Pandit Ji is notified on WhatsApp and you receive a confirmation message on the number you entered. {meta?.payment.online ? "Online payments confirm your booking straight away." : "Advance payments are verified by us, usually within a few hours."}</p>
            {meta && <p className="mt-2">Free cancellation up to {meta.rules.cancel_cutoff_hours} hours before the puja. Bookings need at least {meta.rules.min_lead_hours} hours notice.</p>}
          </div>
        </div>
      </Section>

      </>)}

      <footer className="border-t border-neutral-200 py-8 mt-10">
        <div className="max-w-3xl mx-auto px-4 text-center text-sm text-neutral-500">
          <nav className="flex flex-wrap justify-center gap-x-4 gap-y-1 mb-2" aria-label="Policies">
            {[["about", "About us"], ["contact", "Contact us"], ["pricing", "Pricing"], ["terms", "Terms"], ["privacy", "Privacy"], ["refunds", "Cancellation & refunds"]]
              .map(([k, label]) => <a key={k} href={`/${k}.html`} className="hover:underline">{label}</a>)}
          </nav>
          © {new Date().getFullYear()} Puja &amp; Pandit Ji Services. All rights reserved.
        </div>
      </footer>

      <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-white border-t border-neutral-200 pb-[env(safe-area-inset-bottom)]" aria-label="Main">
        <div className="max-w-3xl mx-auto h-14 px-6 flex items-center justify-between">
          <Tab icon="🏠" label="Home" active={view === "site"} onClick={() => { setView("site"); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
          <Tab icon="🪔" label="Pujas" onClick={() => goSite("pujas")} />
          <button type="button" onClick={() => goSite("booking")} aria-label="Book a puja" className="-mt-6 w-14 h-14 rounded-full bg-ig text-white text-3xl shadow-lg flex items-center justify-center active:scale-95 transition">＋</button>
          <Tab icon="📋" label="Bookings" onClick={() => goSite("status")} />
          {user ? <Tab icon="👤" label="Logout" onClick={logout} /> : <Tab icon="👤" label="Login" onClick={() => setShowAuth(true)} />}
        </div>
      </nav>

      {showAuth && <AuthModal onClose={() => setShowAuth(false)} onDone={(u) => { setUser(u); setShowAuth(false); notify(`Welcome, ${u.name}.`); }} />}
      <Toast toast={toast} />
    </div>
  );
}
