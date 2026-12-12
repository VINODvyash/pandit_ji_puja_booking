import React, { useCallback, useEffect, useRef, useState } from "react";
import { API, auth, get, mine } from "./api.js";
import AuthModal from "./AuthModal.jsx";
import BookingForm from "./BookingForm.jsx";
import BookingView from "./BookingView.jsx";
import EnquiryForm from "./EnquiryForm.jsx";
import PujaCard from "./PujaCard.jsx";
import { btnOutline, btnPrimary, ErrorBox, fmtWhen, rupees, Section, StatusBadge, Toast } from "./ui.jsx";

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

  const book = (p) => { setPreset({ slug: p.slug, n: Date.now() }); scrollTo("booking"); };
  const ask = (p) => { setEnqPreset({ slug: p.slug, n: Date.now() }); scrollTo("enquiry"); };
  const festivalChip = (f) => { setPreset({ festival: f, n: Date.now() }); scrollTo("booking"); notify(`${f} selected. Now choose your puja, date and time.`); };
  const openBooking = (id) => { setOrderId(id); scrollTo("status"); };
  const logout = async () => {
    try { await fetch(`${API}/api/v1/auth/logout`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: auth.refresh }) }); } catch { /* ignore */ }
    auth.clear(); setUser(null); setMyBookings([]); notify("Logged out.");
  };

  const c = meta?.pandit ?? FALLBACK_CONTACT;
  const nav = [["pujas", "Pujas"], ["booking", "Booking"], ["status", "My bookings"], ["enquiry", "Enquiry"], ["contact", "Contact"]];

  return (
    <div className="min-h-screen bg-gradient-to-b from-amber-50 to-white">
      <header className="bg-white/80 backdrop-blur border-b border-amber-100 sticky top-0 z-30">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-amber-600 flex items-center justify-center text-white font-bold">🪔</div>
            <div>
              <div className="text-lg font-bold text-slate-800 leading-tight">Puja &amp; Pandit Ji Services</div>
              <div className="text-xs text-slate-500 hidden sm:block">Spiritual rituals • Trusted guidance</div>
            </div>
          </div>
          <nav className="hidden md:flex items-center gap-4 text-sm">
            {nav.map(([id, label]) => <a key={id} href={`#${id}`} className="text-slate-700 hover:text-amber-700">{label}</a>)}
          </nav>
          {user ? (
            <div className="flex items-center gap-2 text-sm"><span className="hidden sm:inline text-slate-600">Hi, {user.name.split(" ")[0]}</span><button onClick={logout} className="text-amber-700 underline">Logout</button></div>
          ) : (
            <button onClick={() => setShowAuth(true)} className="rounded-xl border border-amber-300 text-amber-700 px-4 py-1.5 text-sm hover:bg-amber-50" data-testid="login-btn">Login</button>
          )}
        </div>
      </header>

      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-10 md:py-14">
        <div className="grid md:grid-cols-2 gap-8 items-center">
          <div>
            <h1 className="text-3xl md:text-5xl font-extrabold leading-tight text-amber-800">Book Trusted Puja &amp; Rituals with {c.name}</h1>
            <p className="mt-3 text-slate-600">Authentic Vedic rituals for your home, office and auspicious occasions. Pick a free slot, choose a package with all samagri if you like, pay the advance by UPI, and get confirmation on WhatsApp.</p>
            <div className="mt-5 flex flex-wrap gap-3">
              <a href="#booking" className={btnPrimary}>Book Now</a>
              <a href="#enquiry" className={btnOutline}>Ask a Question</a>
              {c.phone && <a href={`tel:${c.phone.replace(/\s/g, "")}`} className={btnOutline}>Call {c.phone}</a>}
            </div>
          </div>
          <div className="bg-white rounded-3xl border border-amber-100 p-5 shadow-sm">
            <div className="text-sm font-medium text-slate-700 mb-2">Festival Advance Booking</div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {festivals.map((f) => (
                <button key={f} type="button" onClick={() => festivalChip(f)} className="cursor-pointer text-sm font-medium px-3 py-2 rounded-xl bg-amber-100 border border-amber-300 text-amber-900 shadow-sm hover:bg-amber-200 hover:border-amber-400 active:scale-95 transition">{f} <span aria-hidden="true">→</span></button>
              ))}
            </div>
            <p className="text-xs text-slate-500 mt-3">Click a festival to start a booking for it. Festival dates need a {meta?.rules.festival_advance_percent ?? 50}% advance.</p>
          </div>
        </div>
      </section>

      <Section id="pujas" title="Available Pujas &amp; Rituals" subtitle="Transparent pricing. Choose Pandit Ji only, or a full package with all samagri.">
        <ErrorBox message={loadErr} onRetry={() => { loadBase(); setQuery((q) => q + ""); }} />
        <div className="flex flex-wrap items-center gap-3 my-5">
          <input type="search" placeholder="Search puja or material…" aria-label="Search pujas" value={query} onChange={(e) => setQuery(e.target.value)}
                 className="w-full md:w-80 rounded-xl border border-amber-200 px-4 py-2 focus:outline-none focus:ring-2 focus:ring-amber-500" data-testid="search" />
          {[["", "All"], ["puja", "Pujas"], ["ritual", "Rituals"]].map(([k, label]) => (
            <button key={k} type="button" onClick={() => setCategory(k)}
                    className={`rounded-full px-4 py-1.5 text-sm border ${category === k ? "bg-amber-600 text-white border-amber-600" : "border-amber-300 text-amber-700 hover:bg-amber-50"}`}>{label}</button>
          ))}
        </div>
        {loading && <div className="text-slate-500">Loading…</div>}
        {!loading && !loadErr && pujas.length === 0 && <div className="text-slate-600">Nothing matches “{query}”. Try another word, or <a href="#enquiry" className="underline text-amber-700">ask Pandit Ji</a>.</div>}
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {pujas.map((p) => <PujaCard key={p.slug} puja={p} onBook={book} onAsk={ask} />)}
        </div>
      </Section>

      <Section id="booking" title="Book a Puja" subtitle="Choose a date, pick a free slot, and pay the advance to confirm.">
        {allPujas.length > 0 && meta ? (
          <BookingForm pujas={allPujas} festivals={festivals} meta={meta} preset={preset} loggedIn={!!user} notify={notify} onCreated={openBooking} />
        ) : <div className="text-slate-500">{loadErr ? "The booking form needs the server. Please retry above." : "Loading…"}</div>}
      </Section>

      <Section id="status" title="My Bookings" subtitle="Track payment and confirmation. Bookings made on this device are listed here.">
        {myBookings.length > 0 && (
          <div className="grid gap-2 mb-5" data-testid="my-bookings">
            {myBookings.map((b) => (
              <button key={b.order_id} type="button" onClick={() => openBooking(b.order_id)}
                      className={`text-left rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2 hover:bg-amber-50 ${orderId === b.order_id ? "border-amber-500 bg-amber-50" : "border-amber-200 bg-white"}`}>
                <span><b>{b.order_id}</b> · {b.puja.name} · {fmtWhen(b.start_at)} · {rupees(b.pricing.total)}</span>
                <StatusBadge status={b.status} />
              </button>
            ))}
          </div>
        )}
        {orderId ? <BookingView key={orderId} orderId={orderId} meta={meta} notify={notify} onClose={() => setOrderId(null)} />
          : <p className="text-sm text-slate-600">{myBookings.length ? "Select a booking above to see its payment and receipt." : "No bookings yet. After you reserve a slot it will appear here."}</p>}
      </Section>

      <Section id="enquiry" title="Enquiry" subtitle="Questions about a ritual, muhurat, custom requirements or group bookings? Ask Pandit Ji.">
        <EnquiryForm pujas={allPujas} preset={enqPreset} loggedIn={!!user} />
      </Section>

      <Section id="contact" title="Contact" subtitle="Reach out for muhurat and custom rituals">
        <div className="bg-white rounded-3xl border border-amber-200 p-5 grid md:grid-cols-3 gap-6">
          <div>
            <div className="text-sm text-slate-600">Pandit Ji</div>
            <div className="text-lg font-bold text-slate-800">{c.name}</div>
            {c.phone && <div className="text-sm text-slate-600">Phone: <a className="hover:underline" href={`tel:${c.phone.replace(/\s/g, "")}`}>{c.phone}</a></div>}
            {c.whatsapp && <div className="text-sm text-slate-600">WhatsApp: <a className="hover:underline" href={`https://wa.me/${c.whatsapp}`} target="_blank" rel="noreferrer">wa.me/{c.whatsapp}</a></div>}
            {c.email && <div className="text-sm text-slate-600">Email: <a className="hover:underline" href={`mailto:${c.email}`}>{c.email}</a></div>}
            {c.address && <div className="text-sm text-slate-600">Address: {c.address}</div>}
          </div>
          <div className="md:col-span-2 rounded-2xl border border-amber-200 p-4 text-sm text-slate-700 bg-amber-50">
            <div className="font-semibold text-amber-800">WhatsApp notifications</div>
            <p className="mt-1">Once you book or send an enquiry, Pandit Ji is notified on WhatsApp and you receive a confirmation message on the number you entered. Advance payments are verified by Pandit Ji, usually within a few hours.</p>
            {meta && <p className="mt-2">Free cancellation up to {meta.rules.cancel_cutoff_hours} hours before the puja. Bookings need at least {meta.rules.min_lead_hours} hours notice.</p>}
          </div>
        </div>
      </Section>

      <footer className="border-t border-amber-100 py-8 mt-10">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 text-center text-sm text-slate-500">© {new Date().getFullYear()} Puja &amp; Pandit Ji Services. All rights reserved.</div>
      </footer>

      {showAuth && <AuthModal onClose={() => setShowAuth(false)} onDone={(u) => { setUser(u); setShowAuth(false); notify(`Welcome, ${u.name}.`); }} />}
      <Toast toast={toast} />
    </div>
  );
}
