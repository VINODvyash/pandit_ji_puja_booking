// Per-device favourites ("hearts") and saved pujas. Plain localStorage; the site works fine without it.
import { useCallback, useState } from "react";

const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || "[]"); } catch { return []; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };

export function useSet(key) {
  const [items, setItems] = useState(() => read(key));
  const toggle = useCallback((id) => {
    setItems((cur) => {
      const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
      write(key, next);
      return next;
    });
  }, [key]);
  return [items, toggle];
}

// Cover art for each puja: a gradient and an emoji (no image files needed).
const COVERS = {
  "satyanarayan-katha": ["from-amber-400 via-orange-500 to-rose-500", "🪔"],
  "griha-pravesh": ["from-emerald-400 via-teal-500 to-sky-500", "🏠"],
  rudrabhishek: ["from-indigo-500 via-violet-500 to-fuchsia-500", "🔱"],
  "navratri-puja": ["from-rose-500 via-red-500 to-orange-500", "🌺"],
  "marriage-puja": ["from-pink-500 via-fuchsia-500 to-purple-600", "💍"],
};
export const coverFor = (slug) => COVERS[slug] || ["from-amber-400 via-pink-500 to-purple-600", "🕉️"];
export const FESTIVAL_EMOJI = {
  "Makar Sankranti": "🪁", Mahashivratri: "🔱", Holi: "🎨", Navratri: "🌺", "Ganesh Chaturthi": "🐘",
  Dussehra: "🏹", Diwali: "🪔", "Chhath Puja": "🌅", "Guru Purnima": "🙏",
};
