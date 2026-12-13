import React, { useEffect, useState } from "react";
import { get } from "./api.js";

export const inputCls =
  "mt-1 w-full rounded-xl border border-neutral-300 bg-neutral-50 px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-pink-500 focus:bg-white";
export const btnPrimary =
  "inline-flex items-center justify-center rounded-xl bg-ig text-white px-5 py-3 font-semibold shadow-sm hover:brightness-110 active:scale-[.98] transition focus:outline-none focus:ring-2 focus:ring-pink-500 disabled:opacity-60 disabled:cursor-not-allowed";
export const btnOutline =
  "inline-flex items-center justify-center rounded-xl border border-neutral-300 bg-white text-neutral-800 px-5 py-3 font-semibold hover:bg-neutral-100 active:scale-[.98] transition disabled:opacity-60 disabled:cursor-not-allowed";

export const rupees = (n) => `₹ ${Number(n || 0).toLocaleString("en-IN")}`;

export const fmtWhen = (iso) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });

export function Section({ id, title, subtitle, children }) {
  return (
    <section id={id} className="max-w-3xl mx-auto px-4 sm:px-6 my-10 animate-rise">
      <div className="mb-6">
        <h2 className="text-2xl md:text-3xl font-extrabold text-neutral-900">{title}</h2>
        {subtitle && <p className="text-sm md:text-base text-neutral-500 mt-1">{subtitle}</p>}
      </div>
      {children}
    </section>
  );
}

export function Field({ label, children, hint }) {
  return (
    <label className="block text-sm font-medium text-slate-700">
      {label}
      {children}
      {hint && <span className="block text-xs font-normal text-slate-500 mt-1">{hint}</span>}
    </label>
  );
}

export function ErrorBox({ message, onRetry }) {
  if (!message) return null;
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 text-red-800 text-sm px-4 py-3 flex items-start justify-between gap-3">
      <span>{message}</span>
      {onRetry && <button type="button" onClick={onRetry} className="underline shrink-0">Retry</button>}
    </div>
  );
}

const dataUri = (svg) => `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
export const SvgImage = ({ svg, alt, className }) => <img src={dataUri(svg)} alt={alt} className={className} />;

// Server-generated captcha (the answer never reaches the browser).
export function useCaptcha(enabled) {
  const [c, setC] = useState({ id: "", svg: "", loading: false, error: "" });
  const refresh = async () => {
    if (!enabled) return;
    setC((x) => ({ ...x, loading: true, error: "" }));
    try {
      const r = await get("/captcha");
      setC({ id: r.captcha_id, svg: r.svg, loading: false, error: "" });
    } catch (e) {
      setC({ id: "", svg: "", loading: false, error: e.message });
    }
  };
  useEffect(() => { refresh(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [enabled]);
  return { ...c, refresh };
}

export function CaptchaField({ captcha, value, onChange }) {
  return (
    <div className="grid grid-cols-3 gap-4 items-end">
      <div className="col-span-2">
        <Field label="Enter Captcha">
          <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="Type the code shown" autoComplete="off"
                 className={`${inputCls} tracking-widest uppercase`} />
        </Field>
      </div>
      <div className="flex flex-col items-center">
        {captcha.svg ? (
          <SvgImage svg={captcha.svg} alt="Captcha code" className="rounded-xl border border-amber-300 select-none h-12" />
        ) : (
          <div className="h-12 text-xs text-slate-500 flex items-center">{captcha.loading ? "Loading…" : captcha.error ? "Unavailable" : ""}</div>
        )}
        <button type="button" onClick={captcha.refresh} className="text-xs text-amber-700 mt-1 hover:underline">Refresh</button>
      </div>
    </div>
  );
}

export function Toast({ toast }) {
  if (!toast) return null;
  const tone = toast.kind === "error" ? "bg-red-700" : "bg-emerald-700";
  return (
    <div role="status" className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-50 max-w-[90vw] rounded-xl ${tone} text-white text-sm px-5 py-3 shadow-lg`}>
      {toast.text}
    </div>
  );
}

export const STATUS_LABEL = {
  pending_payment: ["Awaiting advance payment", "bg-amber-100 text-amber-800"],
  payment_submitted: ["Payment submitted, awaiting verification", "bg-sky-100 text-sky-800"],
  confirmed: ["Confirmed", "bg-emerald-100 text-emerald-800"],
  completed: ["Completed", "bg-slate-200 text-slate-700"],
  cancelled: ["Cancelled", "bg-red-100 text-red-700"],
  expired: ["Expired (advance not received in time)", "bg-red-100 text-red-700"],
};

export function StatusBadge({ status }) {
  const [label, cls] = STATUS_LABEL[status] || [status, "bg-slate-100 text-slate-700"];
  return <span className={`inline-block rounded-full px-3 py-1 text-xs font-semibold ${cls}`}>{label}</span>;
}
