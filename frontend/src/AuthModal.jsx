import React, { useState } from "react";
import { auth, post } from "./api.js";
import { btnPrimary, ErrorBox, Field, inputCls } from "./ui.jsx";

export default function AuthModal({ onClose, onDone }) {
  const [mode, setMode] = useState("login");
  const [f, setF] = useState({ name: "", phone: "", password: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const body = mode === "login" ? { phone: f.phone, password: f.password } : f;
      const r = await post(mode === "login" ? "/auth/login" : "/auth/register", body);
      auth.save(r);
      onDone(r.user);
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Account">
      <form onSubmit={submit} className="bg-white rounded-3xl border border-amber-200 p-6 w-full max-w-sm grid gap-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xl font-bold text-amber-700">{mode === "login" ? "Login" : "Create account"}</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="text-slate-500 text-xl leading-none">×</button>
        </div>
        {mode === "register" && <Field label="Full name"><input required minLength={2} value={f.name} onChange={set("name")} className={inputCls} /></Field>}
        <Field label="Mobile number"><input required value={f.phone} onChange={set("phone")} inputMode="tel" placeholder="e.g. 98765 43210" className={inputCls} /></Field>
        <Field label="Password" hint={mode === "register" ? "At least 8 characters" : undefined}>
          <input required type="password" minLength={mode === "register" ? 8 : 1} value={f.password} onChange={set("password")} className={inputCls} />
        </Field>
        <ErrorBox message={err} />
        <button disabled={busy} className={btnPrimary}>{busy ? "Please wait…" : mode === "login" ? "Login" : "Create account"}</button>
        <button type="button" className="text-sm text-amber-700 hover:underline"
                onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
          {mode === "login" ? "New here? Create an account" : "Already have an account? Login"}
        </button>
        <p className="text-xs text-slate-500">An account is optional. It lets you see your bookings on any device and skip the captcha.</p>
      </form>
    </div>
  );
}
