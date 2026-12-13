import React, { useEffect, useState } from "react";
import { auth, post } from "./api.js";
import { btnPrimary, CaptchaField, ErrorBox, Field, inputCls, useCaptcha } from "./ui.jsx";

export default function EnquiryForm({ pujas, preset, loggedIn }) {
  const [f, setF] = useState({ name: "", phone: "", puja: "", preferred_date: "", message: "" });
  const [captchaText, setCaptchaText] = useState("");
  const captcha = useCaptcha(!loggedIn);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  useEffect(() => { if (preset?.slug) { setF((x) => ({ ...x, puja: preset.slug })); setDone(null); } }, [preset]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const body = { name: f.name, phone: f.phone, message: f.message, ...(f.puja ? { puja: f.puja } : {}), ...(f.preferred_date ? { preferred_date: f.preferred_date } : {}),
                     ...(auth.access ? {} : { captcha_id: captcha.id, captcha_answer: captchaText }) };
      const r = await post("/enquiries", body);
      setDone(r);
      setF({ name: "", phone: "", puja: "", preferred_date: "", message: "" }); setCaptchaText("");
    } catch (ex) {
      setErr(ex.message);
      if (ex.code === "captcha_failed") setCaptchaText("");
    } finally { captcha.refresh(); setBusy(false); }
  };

  if (done) {
    return (
      <div className="bg-white rounded-2xl border border-emerald-200 p-6" data-testid="enquiry-done">
        <h3 className="text-lg font-bold text-emerald-700">Enquiry sent</h3>
        <p className="text-sm text-slate-700 mt-1">{done.message} Your reference is <b>{done.enquiry_id}</b>.</p>
        <button onClick={() => setDone(null)} className="mt-4 text-sm text-pink-600 underline">Send another enquiry</button>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="bg-white rounded-2xl border border-neutral-200 p-5 grid md:grid-cols-2 gap-5" data-testid="enquiry-form">
      <div className="grid gap-4 content-start">
        <Field label="Your name"><input required minLength={2} value={f.name} onChange={set("name")} className={inputCls} data-testid="enq-name" /></Field>
        <Field label="Mobile number"><input required value={f.phone} onChange={set("phone")} inputMode="tel" placeholder="e.g. 98765 43210" className={inputCls} data-testid="enq-phone" /></Field>
        <Field label="About (optional)">
          <select value={f.puja} onChange={set("puja")} className={inputCls}>
            <option value="">General question</option>
            {pujas.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </select>
        </Field>
        <Field label="Preferred date (optional)"><input type="date" value={f.preferred_date} onChange={set("preferred_date")} className={inputCls} /></Field>
      </div>
      <div className="grid gap-4 content-start">
        <Field label="Your question or requirement" hint="For example: muhurat for a date, custom rituals, group bookings">
          <textarea required minLength={5} maxLength={1000} rows={5} value={f.message} onChange={set("message")} className={inputCls} data-testid="enq-message" />
        </Field>
        {!loggedIn && <CaptchaField captcha={captcha} value={captchaText} onChange={setCaptchaText} />}
        <ErrorBox message={err} />
        <button disabled={busy} className={btnPrimary} data-testid="enq-submit">{busy ? "Sending…" : "Send enquiry"}</button>
      </div>
    </form>
  );
}
