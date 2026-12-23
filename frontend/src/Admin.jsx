import React, { useCallback, useEffect, useState } from "react";
import { download, get, patch, post } from "./api.js";
import { ErrorBox, fmtWhen, rupees, StatusBadge } from "./ui.jsx";

const TABS = [["payments", "Payments"], ["bookings", "Bookings"], ["pandits", "Pandits"], ["reviews", "Ratings"], ["enquiries", "Enquiries"], ["backups", "Backups"]];
const card = "bg-white border border-neutral-200 rounded-2xl";

function Stat({ label, value, tone = "" }) {
  return <div className={`${card} p-4`}><div className="text-xs text-neutral-500">{label}</div><div className={`text-2xl font-extrabold ${tone}`}>{value}</div></div>;
}

function BookingRow({ b, pandits, onChanged, notify }) {
  const [busy, setBusy] = useState(false);
  const act = async (fn, okText) => {
    setBusy(true);
    try { await fn(); notify(okText); onChanged(); } catch (e) { notify(e.message, "error"); } finally { setBusy(false); }
  };
  const submitted = b.payments.filter((p) => p.status === "submitted");
  return (
    <div className={`${card} p-4`} data-testid={`admin-${b.order_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="font-bold">{b.order_id} · {b.puja.name}</div>
          <div className="text-sm text-neutral-600">{b.customer.name} · <a className="underline" href={`tel:${b.customer.phone}`}>{b.customer.phone}</a></div>
          <div className="text-sm text-neutral-600">{fmtWhen(b.start_at)} · {b.package.name}</div>
          <div className="text-sm text-neutral-600">Pandit: {b.pandit?.name ?? "not assigned"}</div>
          <div className="text-sm text-neutral-600">{[b.address.line1, b.address.city, b.address.pincode].filter(Boolean).join(", ")}
            {b.address.map_url && <> · <a className="underline text-pink-600" href={b.address.map_url} target="_blank" rel="noreferrer">Map</a></>}
          </div>
        </div>
        <div className="text-right"><StatusBadge status={b.status} /><div className="text-sm mt-1">{rupees(b.pricing.total)} · paid {rupees(b.pricing.paid_amount)}</div></div>
      </div>
      {submitted.map((p) => (
        <div key={p.id} className="mt-3 rounded-xl bg-sky-50 border border-sky-200 p-3 flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm"><b>{rupees(p.amount)}</b> ({p.kind}) · UTR <code className="bg-white px-1 rounded">{p.utr}</code></div>
          <div className="flex gap-2">
            <button disabled={busy} onClick={() => act(() => post(`/admin/payments/${p.id}/verify`), "Payment verified. Customer notified.")} className="rounded-lg bg-emerald-600 text-white px-4 py-1.5 text-sm font-semibold disabled:opacity-60">Verify</button>
            <button disabled={busy} onClick={() => { const note = prompt("Reason for rejecting (shown to the customer):", "UTR not found in bank statement"); if (note !== null) act(() => post(`/admin/payments/${p.id}/reject`, { note }), "Payment rejected."); }} className="rounded-lg border border-red-300 text-red-700 px-4 py-1.5 text-sm font-semibold disabled:opacity-60">Reject</button>
          </div>
        </div>
      ))}
      {b.payments.filter((p) => ["failed", "manual", "pending"].includes(p.refund_status)).map((p) => (
        <div key={p.id} className="mt-3 rounded-xl bg-amber-50 border border-amber-200 p-3 flex flex-wrap items-center justify-between gap-2 text-sm">
          <span>Refund {rupees(p.amount)} · {p.refund_status === "manual" ? `send it yourself (UTR ${p.utr}), then mark done` : p.refund_status}</span>
          <button disabled={busy} onClick={() => act(() => post(`/admin/payments/${p.id}/refund`), "Refund updated.")} className="rounded-lg border border-neutral-400 px-4 py-1.5 font-semibold">{p.refund_status === "manual" ? "Mark refunded" : "Retry refund"}</button>
        </div>
      ))}
      {["pending_payment", "payment_submitted", "confirmed"].includes(b.status) && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <select disabled={busy} value="" aria-label="Change Pandit" onChange={(e) => { const id = Number(e.target.value); if (id) act(() => post(`/admin/bookings/${b.order_id}/assign`, { pandit_id: id }), "Pandit changed."); }} className="rounded-lg border border-neutral-300 px-2 py-1.5 bg-white">
            <option value="">Change Pandit…</option>
            {pandits.filter((p) => p.active && p.id !== b.pandit?.id && p.expertise.includes(b.puja.slug)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <button disabled={busy} onClick={() => { if (window.confirm("Cancel this booking and refund any payment in full?")) act(() => post(`/bookings/${b.order_id}/cancel`, { reason: "cancelled by admin" }), "Booking cancelled."); }} className="rounded-lg border border-red-300 text-red-700 px-4 py-1.5 font-semibold">Cancel &amp; refund</button>
        </div>
      )}
      {["confirmed", "completed"].includes(b.status) && b.pricing.due_amount > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span>Cash balance {rupees(b.pricing.due_amount)} received by:</span>
          {[["business", "Us"], ["pandit", "Pandit"]].map(([who, label]) => (
            <button key={who} disabled={busy} onClick={() => { if (window.confirm(`Record ${rupees(b.pricing.due_amount)} cash received by ${label}?`)) act(() => post(`/admin/bookings/${b.order_id}/cash`, { collected_by: who }), "Cash recorded."); }} className="rounded-lg border border-neutral-300 px-3 py-1.5 font-semibold">{label}</button>
          ))}
        </div>
      )}
      {b.status === "confirmed" && (
        <button disabled={busy} onClick={() => act(() => post(`/admin/bookings/${b.order_id}/complete`), "Marked completed.")} className="mt-3 rounded-lg border border-neutral-300 px-4 py-1.5 text-sm font-semibold">Mark puja completed</button>
      )}
    </div>
  );
}

const NEW_PANDIT = { share_percent: 0, name: "", phone: "", city: "", experience_years: 0, languages: "", bio: "", expertise: [] };

function Pandits({ pandits, pujas, onChanged, notify }) {
  const [f, setF] = useState(NEW_PANDIT);
  const [editing, setEditing] = useState(null);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const toggle = (slug) => setF((x) => ({ ...x, expertise: x.expertise.includes(slug) ? x.expertise.filter((s) => s !== slug) : [...x.expertise, slug] }));
  const edit = (p) => { setEditing(p.id); setF({ ...p, languages: p.languages.join(", ") }); };
  const reset = () => { setEditing(null); setF(NEW_PANDIT); };
  const save = async (e) => {
    e.preventDefault();
    const { id, has_login, leave, ...rest } = f;
    const body = { ...rest, experience_years: Number(f.experience_years) || 0, share_percent: Number(f.share_percent) || 0, languages: f.languages.split(",").map((s) => s.trim()).filter(Boolean) };
    try {
      if (editing) await patch(`/admin/pandits/${editing}`, body); else await post("/admin/pandits", body);
      notify("Pandit saved."); reset(); onChanged();
    } catch (ex) { notify(ex.message, "error"); }
  };
  const setActive = async (p) => { try { await patch(`/admin/pandits/${p.id}`, { active: !p.active }); onChanged(); } catch (e) { notify(e.message, "error"); } };
  const input = "rounded-xl border border-neutral-300 px-3 py-2";
  const [money, setMoney] = useState(null);
  const [paying, setPaying] = useState(false);
  const setLogin = async (p) => {
    const password = window.prompt(`New password for ${p.name} (he logs in with ${p.phone}):`);
    if (!password) return;
    const send = (replace) => post(`/admin/pandits/${p.id}/login`, { password, replace });
    try {
      try { await send(false); } catch (e) {
        if (e.code !== "account_exists" || !window.confirm(`${e.message} Give this account to ${p.name}? Its old password will stop working.`)) throw e;
        await send(true);
      }
      notify("Login saved. Tell him the password."); onChanged();
    } catch (e) { notify(e.message, "error"); }
  };
  const showMoney = async (p) => { try { setMoney({ id: p.id, ...(await get(`/admin/pandits/${p.id}/payouts`)) }); } catch (e) { notify(e.message, "error"); } };
  const pay = async (e) => {
    e.preventDefault();
    const form = e.target;
    const d = new FormData(form);
    setPaying(true);
    try {
      setMoney({ id: money.id, ...(await post(`/admin/pandits/${money.id}/payouts`, { amount: Number(d.get("amount")), method: d.get("method"), reference: d.get("reference") })) });
      form.reset(); notify("Recorded.");
    } catch (ex) { notify(ex.message, "error"); } finally { setPaying(false); }
  };

  return (
    <div className="space-y-3">
      {pandits.map((p) => (
        <div key={p.id} className={`${card} p-4 flex flex-wrap items-center justify-between gap-2`}>
          <div className="text-sm">
            <div className="font-bold">{p.name} {!p.active && <span className="text-red-700 font-normal">(inactive)</span>}</div>
            <div className="text-neutral-600">{p.phone} · {p.expertise.length} pujas{p.leave?.length ? ` · on leave ${p.leave.slice(0, 5).join(", ")}${p.leave.length > 5 ? "…" : ""}` : ""}</div>
          </div>
          <div className="flex gap-2 text-sm">
            <button onClick={() => edit(p)} className="rounded-lg border border-neutral-300 px-3 py-1.5">Edit</button>
            <button onClick={() => setActive(p)} className="rounded-lg border border-neutral-300 px-3 py-1.5">{p.active ? "Deactivate" : "Activate"}</button>
            <button onClick={() => setLogin(p)} className="rounded-lg border border-neutral-300 px-3 py-1.5">{p.has_login ? "Reset password" : "Give login"}</button>
            <button onClick={() => showMoney(p)} className="rounded-lg border border-neutral-300 px-3 py-1.5">Payments</button>
          </div>
          {money?.id === p.id && (
            <div className="w-full text-sm border-t border-neutral-200 pt-3 grid gap-2">
              <div>Share {money.share_percent}% · earned {rupees(money.earned)} · settled {rupees(money.settled)} · <b>{money.owed >= 0 ? `you owe ${rupees(money.owed)}` : `he owes you ${rupees(-money.owed)}`}</b></div>
              <form onSubmit={pay} className="flex flex-wrap gap-2">
                <input name="amount" type="number" required placeholder="Amount" aria-label="Amount" className={input} />
                <select name="method" aria-label="Method" className={input}><option value="upi">UPI</option><option value="bank">Bank</option><option value="cash">Cash</option><option value="correction">Correction</option></select>
                <input name="reference" placeholder="Reference" aria-label="Reference" className={input} />
                <button disabled={paying} className="rounded-lg bg-neutral-900 text-white px-4 py-1.5 font-semibold disabled:opacity-60">Record payment to him</button>
              </form>
              {money.payouts.map((x) => <div key={x.id} className="text-neutral-600">{fmtWhen(x.created_at)} · {rupees(x.amount)} · {x.method.replace("_", " ")} {x.reference}</div>)}
            </div>
          )}
        </div>
      ))}
      <form onSubmit={save} className={`${card} p-4 grid sm:grid-cols-2 gap-3 text-sm`}>
        <b className="sm:col-span-2">{editing ? "Edit Pandit" : "Add a Pandit"}</b>
        <input required minLength={2} placeholder="Name" aria-label="Name" value={f.name} onChange={set("name")} className={input} />
        <input required placeholder="Mobile (WhatsApp)" aria-label="Mobile" value={f.phone} onChange={set("phone")} className={input} />
        <input placeholder="City" aria-label="City" value={f.city} onChange={set("city")} className={input} />
        <input type="number" min={0} max={80} placeholder="Years of experience" aria-label="Years of experience" value={f.experience_years} onChange={set("experience_years")} className={input} />
        <input placeholder="Languages, comma separated" aria-label="Languages" value={f.languages} onChange={set("languages")} className={`${input} sm:col-span-2`} />
        <textarea placeholder="Short introduction" aria-label="Introduction" maxLength={1000} value={f.bio} onChange={set("bio")} className={`${input} sm:col-span-2`} />
        <label className="sm:col-span-2">His share of each booking (%)<input type="number" min={0} max={100} value={f.share_percent} onChange={set("share_percent")} className={`${input} ml-2 w-24`} /></label>
        <fieldset className="sm:col-span-2 grid sm:grid-cols-2 gap-1">
          <legend className="font-semibold mb-1">Expertise</legend>
          {pujas.map((p) => <label key={p.slug} className="flex items-center gap-2"><input type="checkbox" checked={f.expertise.includes(p.slug)} onChange={() => toggle(p.slug)} />{p.name}</label>)}
        </fieldset>
        <div className="sm:col-span-2 flex gap-2">
          <button className="rounded-xl bg-neutral-900 text-white font-semibold px-5 py-2">Save</button>
          {editing && <button type="button" onClick={reset} className="rounded-xl border border-neutral-300 px-5 py-2">Cancel</button>}
        </div>
      </form>
    </div>
  );
}

function Reviews({ rows, onChanged, notify }) {
  const toggle = async (r) => { try { await patch(`/admin/reviews/${r.id}`, { hidden: !r.hidden }); onChanged(); } catch (e) { notify(e.message, "error"); } };
  if (!rows.length) return <p className="text-neutral-500 text-sm">No ratings yet.</p>;
  return (
    <div className="space-y-3">
      {rows.map((r) => (
        <div key={r.id} className={`${card} p-4 flex flex-wrap justify-between gap-2 text-sm`}>
          <div><b>{"★".repeat(r.rating)}</b> {r.puja} · {r.pandit}<div className="text-neutral-600">{r.customer} · {r.order_id} {r.comment && `· ${r.comment}`}</div></div>
          <button onClick={() => toggle(r)} className="rounded-lg border border-neutral-300 px-3 py-1.5">{r.hidden ? "Count it again" : "Leave out of average"}</button>
        </div>
      ))}
    </div>
  );
}

export default function Admin({ notify }) {
  const [tab, setTab] = useState("payments");
  const [stats, setStats] = useState(null);
  const [rows, setRows] = useState([]);
  const [enq, setEnq] = useState([]);
  const [backups, setBackups] = useState({ retention_days: 30, results: [] });
  const [q, setQ] = useState("");
  const [pandits, setPandits] = useState([]);
  const [pujas, setPujas] = useState([]);
  const [reviews, setReviews] = useState([]);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setErr("");
    try {
      setStats(await get("/admin/stats"));
      setPandits((await get("/admin/pandits")).results);
      if (tab === "pandits") setPujas((await get("/admin/pujas")).results);
      if (tab === "payments") setRows((await get("/admin/bookings?status=payment_submitted")).results);
      if (tab === "bookings") {
        const qs = new URLSearchParams({ ...(q.trim() ? { q: q.trim() } : {}), ...(status ? { status } : {}) });
        setRows((await get(`/admin/bookings?${qs}`)).results);
      }
      if (tab === "reviews") setReviews((await get("/admin/reviews")).results);
      if (tab === "enquiries") setEnq((await get("/admin/enquiries")).results);
      if (tab === "backups") setBackups(await get("/admin/backups"));
    } catch (e) { setErr(e.message); }
  }, [tab, q, status]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [load, q]);

  const backupNow = async () => {
    setBusy(true);
    try { await post("/admin/backups"); notify("Backup created."); await load(); } catch (e) { notify(e.message, "error"); } finally { setBusy(false); }
  };
  const setEnqStatus = async (id, s) => { try { await patch(`/admin/enquiries/${id}`, { status: s }); load(); } catch (e) { notify(e.message, "error"); } };
  const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5" data-testid="admin">
      <h1 className="text-2xl font-extrabold">Pandit Ji dashboard</h1>
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat label="To verify" value={stats.payments_awaiting_verification} tone={stats.payments_awaiting_verification ? "text-pink-600" : ""} />
          <Stat label="Upcoming confirmed" value={stats.upcoming_confirmed} />
          <Stat label="Collected" value={rupees(stats.collected_amount)} />
          <Stat label="Last backup" value={stats.last_backup_at ? fmtWhen(stats.last_backup_at).split(",")[0] : "None yet"} />
        </div>
      )}
      {stats?.refunds_needing_attention > 0 && <div className="rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm p-3">{stats.refunds_needing_attention} refund(s) need your attention. Open Bookings and filter by cancelled.</div>}
      {stats?.failed_background_jobs > 0 && <div className="rounded-xl bg-red-50 border border-red-200 text-red-800 text-sm p-3">{stats.failed_background_jobs} background job(s) failed (for example WhatsApp messages). Check the worker log.</div>}

      <div className="flex gap-2 overflow-x-auto no-scrollbar">
        {TABS.map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`rounded-full px-4 py-1.5 text-sm font-semibold border whitespace-nowrap ${tab === k ? "bg-neutral-900 text-white border-neutral-900" : "bg-white border-neutral-300"}`}>{l}</button>
        ))}
        <button onClick={load} className="ml-auto rounded-full px-4 py-1.5 text-sm border border-neutral-300 bg-white">Refresh</button>
      </div>
      <ErrorBox message={err} onRetry={load} />

      {tab === "bookings" && (
        <div className="flex flex-wrap gap-2">
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, phone, order, city…" className="flex-1 min-w-[12rem] rounded-xl border border-neutral-300 px-4 py-2" />
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-xl border border-neutral-300 px-3 py-2 bg-white">
            <option value="">All statuses</option>
            {["pending_payment", "payment_submitted", "confirmed", "completed", "cancelled", "expired"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
          </select>
        </div>
      )}

      {(tab === "payments" || tab === "bookings") && (
        <div className="space-y-3">
          {rows.length === 0 && !err && <p className="text-neutral-500 text-sm">{tab === "payments" ? "No payments waiting. All caught up. 🎉" : "No bookings match."}</p>}
          {rows.map((b) => <BookingRow key={b.order_id} b={b} pandits={pandits} onChanged={load} notify={notify} />)}
        </div>
      )}

      {tab === "pandits" && <Pandits pandits={pandits} pujas={pujas} onChanged={load} notify={notify} />}

      {tab === "reviews" && <Reviews rows={reviews} onChanged={load} notify={notify} />}

      {tab === "enquiries" && (
        <div className="space-y-3">
          {enq.length === 0 && <p className="text-neutral-500 text-sm">No enquiries yet.</p>}
          {enq.map((e) => (
            <div key={e.enquiry_id} className={`${card} p-4`}>
              <div className="flex flex-wrap justify-between gap-2">
                <div><b>{e.name}</b> · <a className="underline" href={`tel:${e.phone}`}>{e.phone}</a>{e.puja_name && <span className="text-neutral-500"> · {e.puja_name}</span>}</div>
                <span className="text-xs text-neutral-500">{fmtWhen(e.created_at)}</span>
              </div>
              <p className="text-sm mt-1">{e.message}</p>
              {e.preferred_date && <p className="text-xs text-neutral-500 mt-1">Preferred date: {e.preferred_date}</p>}
              <div className="mt-2 flex gap-2">
                {["new", "contacted", "closed"].map((s) => (
                  <button key={s} onClick={() => setEnqStatus(e.enquiry_id, s)} className={`rounded-full px-3 py-1 text-xs font-semibold border ${e.status === s ? "bg-neutral-900 text-white border-neutral-900" : "border-neutral-300"}`}>{s}</button>
                ))}
                <a className="ml-auto text-xs underline text-pink-600" target="_blank" rel="noreferrer" href={`https://wa.me/${e.phone.replace(/\D/g, "")}`}>WhatsApp</a>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "backups" && (
        <div className="space-y-3">
          <div className={`${card} p-4 flex flex-wrap items-center justify-between gap-3`}>
            <p className="text-sm text-neutral-700">A full backup of all bookings, payments, users, history and enquiries is taken every day and kept for <b>{backups.retention_days} days</b>.</p>
            <button disabled={busy} onClick={backupNow} className="rounded-xl bg-ig text-white font-semibold px-5 py-2 disabled:opacity-60">{busy ? "Working…" : "Back up now"}</button>
          </div>
          {backups.results.length === 0 && <p className="text-neutral-500 text-sm">No backups yet.</p>}
          {backups.results.map((b) => (
            <div key={b.backup_id} className={`${card} p-4 flex flex-wrap items-center justify-between gap-2`}>
              <div className="text-sm">
                <div className="font-semibold">{fmtWhen(b.created_at)} <span className="text-xs font-normal text-neutral-500">({b.kind})</span></div>
                <div className="text-neutral-500">{kb(b.size_bytes)} · {b.counts?.postgres_bookings ?? 0} bookings · {b.counts?.mongo_enquiries ?? 0} enquiries · expires {fmtWhen(b.expires_at).split(",")[0]}</div>
              </div>
              <button onClick={() => download(`/admin/backups/${b.backup_id}/download`, `pooja-backup-${b.backup_id}.json.gz`).catch((e) => notify(e.message, "error"))} className="rounded-lg border border-neutral-300 px-4 py-1.5 text-sm font-semibold">Download</button>
            </div>
          ))}
          <p className="text-xs text-neutral-500">Backups contain customers' personal data. Keep downloaded copies safe. To restore, run <code>python manage.py restore &lt;id&gt; --yes</code> on the server.</p>
        </div>
      )}
    </div>
  );
}
