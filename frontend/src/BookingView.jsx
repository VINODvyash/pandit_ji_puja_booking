import React, { useCallback, useEffect, useRef, useState } from "react";
import { get, post } from "./api.js";
import { btnOutline, btnPrimary, ErrorBox, fmtWhen, inputCls, rupees, StatusBadge, SvgImage } from "./ui.jsx";

const ACTIVE = ["pending_payment", "payment_submitted", "confirmed"];
const EVENT_LABEL = {
  created: "Booking created", payment_submitted: "Payment submitted", payment_verified: "Payment verified",
  confirmed: "Booking confirmed", reassigned: "Pandit Ji changed", refund_requested: "Refund started", payment_rejected: "Payment rejected", cancelled: "Booking cancelled",
  expired: "Hold expired", completed: "Puja completed", rescheduled: "Date or time changed", reviewed: "Rating received",
};

function Countdown({ until }) {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    const tick = () => setLeft(Math.max(0, Math.floor((new Date(until) - Date.now()) / 1000)));
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [until]);
  return <b>{String(Math.floor(left / 60)).padStart(2, "0")}:{String(left % 60).padStart(2, "0")}</b>;
}

function Reschedule({ booking: b, onDone, notify }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState("");
  const [slots, setSlots] = useState(null);
  const [busy, setBusy] = useState(false);
  const choose = async (d) => {
    setDate(d); setSlots(null);
    if (!d) return;
    try { setSlots((await get(`/bookings/${b.order_id}/slots?date=${d}`, { guestOrder: b.order_id })).slots.filter((s) => s.available && !(d === b.date && s.time === b.time))); }
    catch (e) { notify(e.message, "error"); }
  };
  const move = async (time) => {
    if (!window.confirm(`Move the puja to ${date} at ${time}?`)) return;
    setBusy(true);
    try { onDone(await post(`/bookings/${b.order_id}/reschedule`, { date, time }, { guestOrder: b.order_id })); setOpen(false); notify("Booking moved."); }
    catch (e) { notify(e.message, "error"); } finally { setBusy(false); }
  };
  if (!open) return <button type="button" onClick={() => setOpen(true)} className={btnOutline}>Change date or time</button>;
  return (
    <div className="w-full rounded-xl border border-neutral-200 p-3 text-sm grid gap-2">
      <label>New date<input type="date" value={date} onChange={(e) => choose(e.target.value)} className={inputCls} /></label>
      {slots && slots.length === 0 && <p>No free time on that day.</p>}
      <div className="flex flex-wrap gap-2">{slots?.map((s) => <button key={s.time} type="button" disabled={busy} onClick={() => move(s.time)} className="rounded-full border border-neutral-300 px-3 py-1">{s.time}</button>)}</div>
      <button type="button" onClick={() => setOpen(false)} className="justify-self-start underline">Close</button>
    </div>
  );
}

function Rating({ booking: b, onDone, notify }) {
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  if (b.review) return <p className="text-sm">You rated this puja {"★".repeat(b.review.rating)}. Thank you.</p>;
  const send = async (e) => {
    e.preventDefault();
    try { onDone(await post(`/bookings/${b.order_id}/review`, { rating, comment }, { guestOrder: b.order_id })); notify("Thank you for rating."); }
    catch (ex) { notify(ex.message, "error"); }
  };
  return (
    <form onSubmit={send} className="rounded-xl border border-neutral-200 p-3 grid gap-2 text-sm">
      <label>How was the puja?
        <select value={rating} onChange={(e) => setRating(Number(e.target.value))} className={inputCls}>
          {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{"★".repeat(n)}</option>)}
        </select>
      </label>
      <input placeholder="Comment (only we see it)" aria-label="Comment" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} className={inputCls} />
      <button className={`${btnOutline} justify-self-start`}>Send rating</button>
    </form>
  );
}

const loadCheckout = () => new Promise((resolve, reject) => {
  if (window.Razorpay) return resolve();
  const s = document.createElement("script");
  s.src = "https://checkout.razorpay.com/v1/checkout.js";
  s.onload = resolve;
  s.onerror = () => { s.remove(); reject(new Error("Could not load the payment window. Check your connection.")); };
  document.body.appendChild(s);
});

function OnlinePayment({ booking, onPaid, notify }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const kind = booking.status === "pending_payment" ? "advance" : "balance";
  const amount = kind === "advance" ? booking.pricing.advance_amount : booking.pricing.due_amount;
  const guest = { guestOrder: booking.order_id };

  const pay = async () => {
    setBusy(true); setErr("");
    try {
      await loadCheckout();
      const o = await post(`/bookings/${booking.order_id}/checkout`, { kind }, guest);
      const rzp = new window.Razorpay({
        key: o.key_id, order_id: o.razorpay_order_id, amount: o.amount, currency: o.currency,
        name: o.name, description: o.description, prefill: o.prefill,
        ...(o.timeout_seconds ? { timeout: o.timeout_seconds } : {}),
        modal: { ondismiss: () => setBusy(false) },
        handler: async (result) => {
          try {
            const b = await post(`/bookings/${booking.order_id}/checkout/verify`, result, guest);
            notify(b.status === "confirmed" ? "Payment received. Thank you!" : "Payment is being processed. This page will update.");
          } catch (e) { setErr(`${e.message} If money was taken, it will be matched automatically; do not pay again yet.`); }
          finally { setBusy(false); onPaid(); }
        },
      });
      rzp.open();
    } catch (e) { setErr(e.message); setBusy(false); }
  };

  return (
    <div className="rounded-2xl border border-neutral-200 bg-neutral-50 p-5 grid gap-3" data-testid="online-payment">
      <div className="font-semibold text-slate-800">Pay {kind}: {rupees(amount)}</div>
      {kind === "advance" && booking.hold_expires_at && (
        <div className="text-sm text-neutral-900">Slot held for <Countdown until={booking.hold_expires_at} /> more minutes</div>
      )}
      <p className="text-sm text-slate-600">UPI, cards and netbanking, securely through Razorpay.</p>
      <ErrorBox message={err} />
      <button type="button" disabled={busy} onClick={pay} className={btnPrimary}>{busy ? "Please wait…" : "Pay now"}</button>
    </div>
  );
}

function PaymentPanel({ booking, onPaid, notify }) {
  const [info, setInfo] = useState(null);
  const [utr, setUtr] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const kind = booking.status === "pending_payment" ? "advance" : "balance";

  useEffect(() => {
    let live = true;
    get(`/bookings/${booking.order_id}/payment-info`, { guestOrder: booking.order_id })
      .then((r) => live && setInfo(r)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [booking.order_id, booking.status]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      await post(`/bookings/${booking.order_id}/payments`, { kind, utr }, { guestOrder: booking.order_id });
      notify("Payment reference sent. Pandit Ji will verify it shortly.");
      setUtr("");
      onPaid();
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  return (
    <div className="rounded-2xl border border-neutral-200 bg-neutral-50 p-5 grid md:grid-cols-2 gap-6" data-testid="payment-panel">
      <div>
        <div className="font-semibold text-slate-800">Pay {kind === "advance" ? "advance" : "balance"}: {info ? rupees(info.amount) : "…"}</div>
        {kind === "advance" && booking.hold_expires_at && (
          <div className="text-sm text-neutral-900 mt-1">Slot held for <Countdown until={booking.hold_expires_at} /> more minutes</div>
        )}
        {info && (
          <>
            <SvgImage svg={info.qr_svg} alt="UPI payment QR code" className="mt-3 w-52 h-52 rounded-xl border border-neutral-200 bg-white p-2" />
            <div className="text-sm text-slate-600 mt-2">UPI ID: <b className="text-slate-800">{info.upi_id}</b> ({info.payee})</div>
            <a href={info.upi_link} className={`${btnOutline} mt-3 md:hidden`}>Open UPI app</a>
          </>
        )}
      </div>
      <form onSubmit={submit} className="grid gap-3 content-start">
        <p className="text-sm text-slate-700">After paying, enter the UTR / transaction reference from your UPI app so Pandit Ji can confirm it.</p>
        <label className="block text-sm font-medium text-slate-700">UTR / reference number
          <input required value={utr} onChange={(e) => setUtr(e.target.value)} placeholder="12-digit UTR" minLength={8} maxLength={30} className={`${inputCls} uppercase`} data-testid="utr" />
        </label>
        <ErrorBox message={err} />
        <button disabled={busy || !info} className={btnPrimary} data-testid="utr-submit">{busy ? "Sending…" : "I have paid, submit reference"}</button>
      </form>
    </div>
  );
}

function Receipt({ b, meta }) {
  const ref = useRef(null);
  const print = () => {
    const w = window.open("", "print");
    if (!w || !ref.current) { window.print(); return; }
    w.document.write(`<!doctype html><html><head><title>Receipt ${b.order_id}</title><style>body{font-family:system-ui,Segoe UI,Roboto,Arial;padding:24px}.box{border:1px solid #ddd;border-radius:12px;padding:16px}.muted{color:#475569}</style></head><body>${ref.current.innerHTML}</body></html>`);
    w.document.close(); w.focus(); w.print();
  };
  const phone = b.customer.phone.replace(/\D/g, "");
  // One encodeURIComponent over the whole text: newlines become %0A exactly once.
  const text = [
    "Receipt - Puja Booking", `Order ID: ${b.order_id}`, `Name: ${b.customer.name}`, `Puja: ${b.puja.name} (${b.package.name})`,
    `When: ${fmtWhen(b.start_at)} IST`, `Paid: ${rupees(b.pricing.paid_amount)} of ${rupees(b.pricing.total)}`, "",
    `Thank you for booking with ${meta?.pandit.name ?? "Pandit Ji"}.`,
  ].join("\n");
  return (
    <div className="rounded-2xl border border-neutral-200 bg-white p-5">
      <div ref={ref}>
        <div className="box">
          <h3 className="text-xl font-bold text-pink-600">Receipt – Puja Booking</h3>
          <p className="text-sm text-slate-600">Order ID: {b.order_id}</p>
          <hr className="my-3" />
          <div className="grid md:grid-cols-2 gap-4 text-sm">
            <div>
              <div className="font-semibold">Customer</div>
              <div className="muted">{b.customer.name}</div>
              <div className="muted">{b.customer.phone}</div>
              <div className="muted">{[b.address.line1, b.address.line2, b.address.landmark, b.address.city, b.address.state, b.address.pincode].filter(Boolean).join(", ")}</div>
              <a className="muted underline" href={b.address.map_url} target="_blank" rel="noreferrer">Open location in Maps</a>
            </div>
            <div>
              <div className="font-semibold">Booking details</div>
              <div className="muted">{b.puja.name}</div>
              <div className="muted">{b.package.name}</div>
              {b.add_ons.map((a) => <div key={a.key} className="muted">+ {a.name} ({rupees(a.price)})</div>)}
              <div className="muted">{fmtWhen(b.start_at)} IST</div>
              {b.festival && <div className="muted">Festival: {b.festival}</div>}
            </div>
          </div>
          <hr className="my-3" />
          <div className="text-sm grid gap-1">
            <div className="flex justify-between"><span>Total</span><b>{rupees(b.pricing.total)}</b></div>
            <div className="flex justify-between"><span>Paid</span><span>{rupees(b.pricing.paid_amount)}</span></div>
            <div className="flex justify-between"><span>Balance due</span><span>{rupees(b.pricing.due_amount)}</span></div>
          </div>
          {b.notes && <div className="mt-3 text-sm"><div className="font-semibold">Notes</div><div className="muted">{b.notes}</div></div>}
          <hr className="my-3" />
          <div className="text-sm"><div className="font-semibold">Pandit Ji</div><div className="muted">{[b.pandit?.name, b.pandit?.phone].filter(Boolean).join(" · ") || "To be assigned"}</div></div>
          <div className="text-sm mt-2"><div className="font-semibold">Support</div><div className="muted">{meta?.pandit.phone}</div></div>
        </div>
      </div>
      <div className="flex flex-wrap gap-3 mt-4">
        <button type="button" onClick={print} className={btnPrimary}>Print / Save PDF</button>
        <a href={`https://wa.me/${phone}?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer" className={btnOutline}>Send receipt on WhatsApp</a>
        <a href={b.whatsapp_link} target="_blank" rel="noreferrer" className={btnOutline}>Message us on WhatsApp</a>
      </div>
    </div>
  );
}

export default function BookingView({ orderId, meta, notify, onClose }) {
  const [b, setB] = useState(null);
  const [err, setErr] = useState("");
  const [history, setHistory] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setB(await get(`/bookings/${orderId}`, { guestOrder: orderId })); setErr(""); }
    catch (e) { setErr(e.status === 404 ? "This booking is not available on this device. Login with the account used to book it." : e.message); }
  }, [orderId]);

  useEffect(() => { setB(null); setHistory(null); load(); }, [orderId, load]);
  useEffect(() => {
    if (!b || !["pending_payment", "payment_submitted"].includes(b.status)) return;
    const t = setInterval(load, 10000);  // pick up verification by Pandit Ji
    return () => clearInterval(t);
  }, [b, load]);

  const cancel = async () => {
    if (!window.confirm("Cancel this booking?")) return;
    setBusy(true);
    try { setB(await post(`/bookings/${orderId}/cancel`, {}, { guestOrder: orderId })); notify("Booking cancelled."); }
    catch (e) { notify(e.message, "error"); } finally { setBusy(false); }
  };
  const showHistory = async () => {
    try { setHistory((await get(`/bookings/${orderId}/history`, { guestOrder: orderId })).events); }
    catch (e) { notify(e.message, "error"); }
  };

  if (err) return <ErrorBox message={err} onRetry={load} />;
  if (!b) return <div className="text-slate-500">Loading booking…</div>;
  const needsAdvance = b.status === "pending_payment";
  const needsBalance = ["confirmed", "completed"].includes(b.status) && b.pricing.due_amount > 0 && !b.payments.some((p) => p.kind === "balance" && p.status === "submitted");

  return (
    <div className="grid gap-4" data-testid="booking-view">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm text-slate-500">Order ID</div>
          <div className="text-xl font-bold text-slate-800" data-testid="order-id">{b.order_id}</div>
        </div>
        <div className="flex items-center gap-3"><StatusBadge status={b.status} /><button onClick={onClose} className="text-sm text-slate-500 underline">Close</button></div>
      </div>
      {b.status === "payment_submitted" && <div className="rounded-xl bg-sky-50 border border-sky-200 text-sky-900 text-sm p-3">Your payment reference is with Pandit Ji for verification. This page updates automatically, and you will get a WhatsApp message once confirmed.</div>}
      {b.status === "confirmed" && <div className="rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-sm p-3">Your booking is confirmed for {fmtWhen(b.start_at)} IST. Balance of {rupees(b.pricing.due_amount)} is payable after the puja.</div>}
      {(needsAdvance || needsBalance) && meta?.payment.online && <OnlinePayment booking={b} onPaid={load} notify={notify} />}
      {(needsAdvance || needsBalance) && meta?.payment.manual_upi && <PaymentPanel booking={b} onPaid={load} notify={notify} />}
      {b.refund_due && <div className="rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm p-3">
        {b.payments.some((p) => p.refund_status) && b.payments.every((p) => !p.refund_status || p.refund_status === "processed")
          ? "Your refund has been sent. Banks usually take 5 to 7 working days to show it."
          : "Your refund is being processed."}
      </div>}
      <Receipt b={b} meta={meta} />
      {b.status === "completed" && <Rating booking={b} onDone={setB} notify={notify} />}
      <div className="flex flex-wrap gap-3">
        {b.can_reschedule && <Reschedule booking={b} onDone={setB} notify={notify} />}
        {ACTIVE.includes(b.status) && <button disabled={busy} onClick={cancel} className={btnOutline}>Cancel booking</button>}
        <button onClick={showHistory} className={btnOutline}>Show booking history</button>
      </div>
      {history && (
        <ol className="text-sm text-slate-700 border-l-2 border-neutral-300 pl-4 grid gap-2" data-testid="history">
          {history.map((e, i) => <li key={i}><b>{EVENT_LABEL[e.event] || e.event}</b> <span className="text-slate-500">· {fmtWhen(e.at.$date ?? e.at)}</span></li>)}
        </ol>
      )}
    </div>
  );
}
