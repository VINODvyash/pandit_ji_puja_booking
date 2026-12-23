import React, { useCallback, useEffect, useState } from "react";
import { get, post, request } from "./api.js";
import { btnPrimary, ErrorBox, fmtWhen, inputCls, rupees } from "./ui.jsx";

const card = "bg-white border border-neutral-200 rounded-2xl p-4";

function Job({ j }) {
  return (
    <div className={`${card} text-sm`}>
      <div className="font-bold">{j.puja} · {fmtWhen(j.start_at)}</div>
      <div className="text-neutral-600">{j.order_id} · {j.package}{j.add_ons.length ? ` · ${j.add_ons.join(", ")}` : ""}</div>
      {j.customer ? (
        <>
          <div>{j.customer.name} · <a className="underline" href={`tel:${j.customer.phone}`}>{j.customer.phone}</a></div>
          <div>{j.address} · <a className="underline text-pink-600" href={j.map_url} target="_blank" rel="noreferrer">Map</a></div>
          {j.notes && <div>Notes: {j.notes}</div>}
          {j.balance_due > 0 && <div>Balance to collect: <b>{rupees(j.balance_due)}</b></div>}
        </>
      ) : <div>{j.city}{j.share != null && ` · your share ${rupees(j.share)}`}</div>}
    </div>
  );
}

export default function PanditHome({ notify }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try { setD(await get("/pandit/me")); setErr(""); } catch (e) { setErr(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const addLeave = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try {
      const r = await post("/pandit/leave", { date_from: f.get("from"), date_to: f.get("to") || f.get("from"), reason: f.get("reason") });
      notify(r.bookings_to_reassign.length ? `Leave saved. You still have ${r.bookings_to_reassign.join(", ")}; the office has been told.` : "Leave saved.");
      e.target.reset(); load();
    } catch (ex) { notify(ex.message, "error"); }
  };
  const removeLeave = async (date) => {
    try { await request("DELETE", `/pandit/leave?date_from=${date}&date_to=${date}`); load(); } catch (e) { notify(e.message, "error"); }
  };

  if (err) return <div className="max-w-3xl mx-auto px-4 pt-4"><ErrorBox message={err} onRetry={load} /></div>;
  if (!d) return <div className="max-w-3xl mx-auto px-4 pt-4">Loading…</div>;
  const m = d.earnings;
  return (
    <div className="max-w-3xl mx-auto px-4 pt-4 space-y-4" data-testid="pandit-home">
      <h1 className="text-xl font-extrabold">Namaste, {d.name}</h1>
      <div className={card}>Earned {rupees(m.earned)} · settled {rupees(m.settled)} · <b>{m.owed >= 0 ? `to receive ${rupees(m.owed)}` : `to hand over ${rupees(-m.owed)}`}</b></div>
      <h2 className="font-bold">Coming bookings</h2>
      {d.upcoming.length === 0 && <p className="text-sm text-neutral-500">None right now.</p>}
      {d.upcoming.map((j) => <Job key={j.order_id} j={j} />)}
      <h2 className="font-bold">My leave</h2>
      <form onSubmit={addLeave} className={`${card} grid sm:grid-cols-3 gap-2 text-sm`}>
        <label>From<input name="from" type="date" required className={inputCls} /></label>
        <label>To<input name="to" type="date" className={inputCls} /></label>
        <label>Reason<input name="reason" maxLength={80} className={inputCls} /></label>
        <button className={btnPrimary}>Add leave</button>
      </form>
      {d.leave.map((x) => <div key={x.date} className="flex justify-between text-sm"><span>{x.date} {x.reason}</span><button onClick={() => removeLeave(x.date)} className="underline">Remove</button></div>)}
      <h2 className="font-bold">Completed</h2>
      {d.completed.map((j) => <Job key={j.order_id} j={j} />)}
    </div>
  );
}
