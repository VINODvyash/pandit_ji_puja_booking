import React, { useCallback, useEffect, useState } from "react";
import { download, get, patch, post } from "./api.js";
import { ErrorBox, fmtWhen, rupees, StatusBadge } from "./ui.jsx";

const TABS = [["payments", "Payments"], ["bookings", "Bookings"], ["enquiries", "Enquiries"], ["backups", "Backups"]];
const card = "bg-white border border-neutral-200 rounded-2xl";

function Stat({ label, value, tone = "" }) {
  return <div className={`${card} p-4`}><div className="text-xs text-neutral-500">{label}</div><div className={`text-2xl font-extrabold ${tone}`}>{value}</div></div>;
}

function BookingRow({ b, onChanged, notify }) {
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
      {b.status === "confirmed" && (
        <button disabled={busy} onClick={() => act(() => post(`/admin/bookings/${b.order_id}/complete`), "Marked completed.")} className="mt-3 rounded-lg border border-neutral-300 px-4 py-1.5 text-sm font-semibold">Mark puja completed</button>
      )}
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
  const [status, setStatus] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setErr("");
    try {
      setStats(await get("/admin/stats"));
      if (tab === "payments") setRows((await get("/admin/bookings?status=payment_submitted")).results);
      if (tab === "bookings") {
        const qs = new URLSearchParams({ ...(q.trim() ? { q: q.trim() } : {}), ...(status ? { status } : {}) });
        setRows((await get(`/admin/bookings?${qs}`)).results);
      }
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
          {rows.map((b) => <BookingRow key={b.order_id} b={b} onChanged={load} notify={notify} />)}
        </div>
      )}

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
