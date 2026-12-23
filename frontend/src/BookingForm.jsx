import React, { useEffect, useMemo, useState } from "react";
import { auth, get, mine, post } from "./api.js";
import { btnOutline, btnPrimary, CaptchaField, ErrorBox, Field, inputCls, rupees, useCaptcha } from "./ui.jsx";

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };

const EMPTY = {
  name: "", phone: "", email: "", line1: "", line2: "", landmark: "", city: "", state: "", pincode: "",
  pujaSlug: "", panditId: "", packageKey: "", addOns: [], festival: "", date: "", time: "", notes: "", lat: "", lng: "",
};

export default function BookingForm({ pujas, festivals, meta, preset, loggedIn, onCreated, notify }) {
  const [f, setF] = useState(EMPTY);
  const [quote, setQuote] = useState(null);
  const [slots, setSlots] = useState({ loading: false, items: [], error: "" });
  const [captchaText, setCaptchaText] = useState("");
  const captcha = useCaptcha(!loggedIn);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [locating, setLocating] = useState(false);
  const [pandits, setPandits] = useState([]);

  const puja = useMemo(() => pujas.find((p) => p.slug === f.pujaSlug), [pujas, f.pujaSlug]);
  const pkg = useMemo(() => puja?.packages.find((p) => p.key === f.packageKey), [puja, f.packageKey]);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));

  // "Book now" on a card, or a festival chip, pre-fills the form.
  useEffect(() => {
    if (!preset) return;
    setF((x) => ({ ...x, ...(preset.slug ? { pujaSlug: preset.slug, packageKey: "", addOns: [], time: "" } : {}), ...(preset.festival ? { festival: preset.festival } : {}) }));
  }, [preset]);

  // Pandits who perform the chosen puja.
  useEffect(() => {
    setPandits([]);
    setF((x) => ({ ...x, panditId: "" }));
    if (!puja) return;
    let live = true;
    get(`/pandits?puja=${puja.slug}`).then((r) => live && setPandits(r.results)).catch(() => {});
    return () => { live = false; };
  }, [puja?.slug]); // eslint-disable-line react-hooks/exhaustive-deps

  // Pick the first package when a puja is chosen.
  useEffect(() => {
    if (puja && !puja.packages.some((p) => p.key === f.packageKey)) setF((x) => ({ ...x, packageKey: puja.packages[0].key, addOns: [] }));
  }, [puja, f.packageKey]);

  // Live price.
  useEffect(() => {
    if (!puja || !pkg) { setQuote(null); return; }
    let live = true;
    post("/quote", { puja: puja.slug, package: pkg.key, add_ons: f.addOns, festival: f.festival || undefined })
      .then((q) => { if (live) { setQuote(q); setErr(""); } })
      .catch((e) => live && (setQuote(null), setErr(e.message)));
    return () => { live = false; };
  }, [puja, pkg, f.addOns, f.festival]);

  // Available slots for the chosen puja and date.
  const loadSlots = async () => {
    if (!puja || !f.date) return;
    setSlots({ loading: true, items: [], error: "" });
    try {
      const r = await get(`/pujas/${puja.slug}/slots?date=${f.date}${f.panditId ? `&pandit=${f.panditId}` : ""}`);
      setSlots({ loading: false, items: r.slots, error: "" });
    } catch (e) { setSlots({ loading: false, items: [], error: e.message }); }
  };
  useEffect(() => { setF((x) => ({ ...x, time: "" })); loadSlots(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [puja?.slug, f.date, f.panditId]);

  const toggleAddOn = (key) => setF((x) => ({ ...x, addOns: x.addOns.includes(key) ? x.addOns.filter((k) => k !== key) : [...x.addOns, key] }));
  const choosePackage = (key) => {
    const p = puja.packages.find((x) => x.key === key);
    setF((x) => ({ ...x, packageKey: key, addOns: p.includes_materials ? x.addOns.filter((k) => !puja.add_ons.find((a) => a.key === k)?.included_in_full) : x.addOns }));
  };

  const useMyLocation = () => {
    if (!navigator.geolocation) { notify("Location is not supported in this browser.", "error"); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => { setF((x) => ({ ...x, lat: pos.coords.latitude.toFixed(6), lng: pos.coords.longitude.toFixed(6) })); setLocating(false); notify("Location added to your booking."); },
      () => { setLocating(false); notify("Could not get your location. You can still book with the address.", "error"); },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    if (!puja) return setErr("Please choose a puja.");
    if (!f.date) return setErr("Please choose a date.");
    if (!f.time) return setErr("Please choose an available time slot.");
    setBusy(true);
    try {
      const body = {
        puja: puja.slug, package: f.packageKey, add_ons: f.addOns, festival: f.festival || undefined,
        ...(f.panditId ? { pandit: Number(f.panditId) } : {}),
        date: f.date, time: f.time, notes: f.notes || undefined,
        customer: { name: f.name, phone: f.phone, email: f.email || undefined },
        address: { line1: f.line1, line2: f.line2 || undefined, landmark: f.landmark || undefined, city: f.city, state: f.state, pincode: f.pincode,
                   ...(f.lat && f.lng ? { lat: f.lat, lng: f.lng } : {}) },
        ...(auth.access ? {} : { captcha_id: captcha.id, captcha_answer: captchaText }),
      };
      const b = await post("/bookings", body);
      if (b.access_token) mine.add(b.order_id, b.access_token);
      setCaptchaText(""); captcha.refresh();
      notify(`Booking ${b.order_id} reserved. Complete the advance payment to confirm.`);
      onCreated(b.order_id);
    } catch (ex) {
      setErr(ex.message);
      if (ex.code === "slot_taken") { setF((x) => ({ ...x, time: "" })); loadSlots(); }
      if (ex.code === "captcha_failed") { setCaptchaText(""); captcha.refresh(); }
    } finally { setBusy(false); }
  };

  const minDate = addDays(Math.ceil((meta?.rules.min_lead_hours ?? 12) / 24));
  const maxDate = addDays(meta?.rules.max_advance_days ?? 180);
  const freeSlots = slots.items.filter((s) => s.available);

  return (
    <form onSubmit={submit} className="bg-white rounded-2xl border border-neutral-200 p-5 grid md:grid-cols-2 gap-5" data-testid="booking-form">
      <div className="grid gap-4 content-start">
        <Field label="Full Name"><input required minLength={2} name="name" value={f.name} onChange={set("name")} autoComplete="name" className={inputCls} /></Field>
        <Field label="Mobile Number" hint="Booking updates are sent on WhatsApp to this number">
          <input required name="phone" value={f.phone} onChange={set("phone")} inputMode="tel" autoComplete="tel" placeholder="e.g. 98765 43210" className={inputCls} />
        </Field>
        <Field label="Address line"><input required minLength={3} name="line1" value={f.line1} onChange={set("line1")} placeholder="House / flat, street" className={inputCls} /></Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="City"><input required name="city" value={f.city} onChange={set("city")} className={inputCls} /></Field>
          <Field label="State"><input required name="state" value={f.state} onChange={set("state")} className={inputCls} /></Field>
          <Field label="PIN code"><input required name="pincode" pattern="\d{6}" title="6-digit PIN code" value={f.pincode} onChange={set("pincode")} inputMode="numeric" className={inputCls} /></Field>
          <Field label="Landmark (optional)"><input name="landmark" value={f.landmark} onChange={set("landmark")} className={inputCls} /></Field>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={useMyLocation} disabled={locating} className={btnOutline}>{locating ? "Locating…" : "📍 Use my current location"}</button>
          {f.lat && f.lng && (
            <span className="text-xs text-emerald-700">
              Location saved ({f.lat}, {f.lng}) ·{" "}
              <a className="underline" target="_blank" rel="noreferrer" href={`https://www.google.com/maps?q=${f.lat},${f.lng}`}>view on map</a> ·{" "}
              <button type="button" className="underline" onClick={() => setF((x) => ({ ...x, lat: "", lng: "" }))}>remove</button>
            </span>
          )}
        </div>
        <Field label="Email (optional)"><input type="email" name="email" value={f.email} onChange={set("email")} className={inputCls} /></Field>
      </div>

      <div className="grid gap-4 content-start">
        <Field label="Select Puja or Ritual">
          <select required name="pujaSlug" value={f.pujaSlug} onChange={set("pujaSlug")} className={inputCls}>
            <option value="">-- Choose --</option>
            {["puja", "ritual"].map((cat) => (
              <optgroup key={cat} label={cat === "puja" ? "Pujas" : "Rituals"}>
                {pujas.filter((p) => p.category === cat).map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
              </optgroup>
            ))}
          </select>
        </Field>

        {puja && (
          <Field label="Pandit Ji" hint={pandits.find((p) => String(p.id) === f.panditId)?.bio || "Leave as is and we will send an available expert"}>
            <select name="panditId" value={f.panditId} onChange={set("panditId")} className={inputCls} data-testid="pandit">
              <option value="">Any available Pandit Ji</option>
              {pandits.map((p) => (
                <option key={p.id} value={p.id}>
                  {[p.name, p.experience_years ? `${p.experience_years} yrs` : "", p.languages.join("/"), p.city, p.rating?.count ? `★ ${p.rating.average} (${p.rating.count})` : ""].filter(Boolean).join(" · ")}
                </option>
              ))}
            </select>
          </Field>
        )}

        {puja && (
          <fieldset className="grid gap-2" data-testid="packages">
            <legend className="text-sm font-medium text-slate-700 mb-1">Package</legend>
            {puja.packages.map((p) => (
              <label key={p.key} className={`rounded-xl border p-3 cursor-pointer text-sm ${f.packageKey === p.key ? "border-amber-500 bg-neutral-50" : "border-neutral-200"}`}>
                <div className="flex items-center justify-between gap-3">
                  <span className="flex items-center gap-2">
                    <input type="radio" name="package" checked={f.packageKey === p.key} onChange={() => choosePackage(p.key)} />
                    <b>{p.name}</b>
                  </span>
                  <b className="text-pink-600">{rupees(p.price)}</b>
                </div>
                {p.note && <div className="text-xs text-slate-500 mt-1 ml-6">{p.note}</div>}
                {p.includes_materials && f.packageKey === p.key && (
                  <div className="text-xs text-slate-600 mt-2 ml-6">Includes: {p.includes.join(", ")}</div>
                )}
              </label>
            ))}
          </fieldset>
        )}

        {puja && puja.add_ons.length > 0 && (
          <fieldset className="grid gap-1">
            <legend className="text-sm font-medium text-slate-700 mb-1">Extras</legend>
            {puja.add_ons.map((a) => {
              const included = pkg?.includes_materials && a.included_in_full;
              return (
                <label key={a.key} className={`flex items-center justify-between text-sm ${included ? "text-slate-400" : "text-slate-700"}`}>
                  <span className="flex items-center gap-2">
                    <input type="checkbox" disabled={included} checked={included || f.addOns.includes(a.key)} onChange={() => toggleAddOn(a.key)} />
                    {a.name}
                  </span>
                  <span>{included ? "Included" : `+ ${rupees(a.price)}`}</span>
                </label>
              );
            })}
          </fieldset>
        )}

        <div className="grid grid-cols-2 gap-4">
          <Field label="Festival (optional)" hint={`Festival dates need ${meta?.rules.festival_advance_percent ?? 50}% advance`}>
            <select name="festival" value={f.festival} onChange={set("festival")} className={inputCls}>
              <option value="">-- None --</option>
              {festivals.map((x) => <option key={x}>{x}</option>)}
            </select>
          </Field>
          <Field label="Date">
            <input required type="date" name="date" min={minDate} max={maxDate} value={f.date} onChange={set("date")} className={inputCls} />
          </Field>
        </div>

        {puja && f.date && (
          <div data-testid="slots">
            <div className="text-sm font-medium text-slate-700 mb-2">
              Available time slots {!slots.loading && !slots.error && <span className="text-xs font-normal text-slate-500">({freeSlots.length} free)</span>}
            </div>
            {slots.loading && <div className="text-sm text-slate-500">Checking availability…</div>}
            <ErrorBox message={slots.error} onRetry={loadSlots} />
            {!slots.loading && !slots.error && freeSlots.length === 0 && <div className="text-sm text-red-700">No free slots on this date. Please pick another date.</div>}
            <div className="grid grid-cols-4 gap-2">
              {slots.items.map((s) => (
                <button key={s.time} type="button" disabled={!s.available} onClick={() => setF((x) => ({ ...x, time: s.time }))}
                        title={s.available ? `${s.time} to ${s.end_time}` : s.reason === "booked" ? "Already booked" : s.reason === "too_soon" ? "Too soon to book" : "Not available"}
                        className={`rounded-lg border px-2 py-1.5 text-sm ${f.time === s.time ? "bg-amber-600 text-white border-amber-600" : s.available ? "border-neutral-300 text-neutral-900 hover:bg-neutral-50" : "border-slate-200 text-slate-300 line-through cursor-not-allowed"}`}>
                  {s.time}
                </button>
              ))}
            </div>
            {f.time && puja && <p className="text-xs text-slate-500 mt-2">Selected {f.time}. The puja runs about {puja.duration_label || `${puja.duration_min} minutes`}.</p>}
          </div>
        )}

        <Field label="Special Instructions"><textarea name="notes" value={f.notes} onChange={set("notes")} maxLength={500} rows={2} className={inputCls} /></Field>

        {quote && (
          <div className="rounded-2xl border border-neutral-200 bg-neutral-50 p-4 text-sm" data-testid="quote">
            <div className="flex justify-between"><span>{quote.package.name}</span><span>{rupees(quote.package.price)}</span></div>
            {quote.add_ons.map((a) => <div key={a.key} className="flex justify-between text-slate-600"><span>+ {a.name}</span><span>{rupees(a.price)}</span></div>)}
            <div className="flex justify-between font-bold border-t border-neutral-200 mt-2 pt-2"><span>Total</span><span data-testid="quote-total">{rupees(quote.total)}</span></div>
            <div className="flex justify-between text-neutral-900"><span>Advance to confirm ({quote.advance_percent}%)</span><b data-testid="quote-advance">{rupees(quote.advance_amount)}</b></div>
            <div className="flex justify-between text-slate-600"><span>Balance after the puja</span><span>{rupees(quote.balance_amount)}</span></div>
          </div>
        )}

        {!loggedIn && <CaptchaField captcha={captcha} value={captchaText} onChange={setCaptchaText} />}
        <ErrorBox message={err} />
        <button disabled={busy} className={btnPrimary} data-testid="book-submit">{busy ? "Booking…" : "Reserve slot & continue to payment"}</button>
        <p className="text-xs text-slate-500">Your slot is held for {meta?.rules.hold_minutes ?? 30} minutes while you pay the advance.</p>
      </div>
    </form>
  );
}
