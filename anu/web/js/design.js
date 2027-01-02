// Draws a post on a canvas: six looks, six colours, any script. Nothing is uploaded.

export const LOOKS = { photo: "Photo", bold: "Bold", elegant: "Elegant", playful: "Playful", minimal: "Minimal", subtitle: "Subtitle" };
export const SHAPES = { portrait: "Portrait 4:5", square: "Square 1:1", story: "Story 9:16" };
export const COLOURS = { // dark, light, accent
  forest: ["#123c33", "#f4efe2", "#f3b33d"],
  ocean: ["#0f2f57", "#e9f3fa", "#2fc1c6"],
  sunset: ["#5b1a33", "#fff0e4", "#ff7a45"],
  berry: ["#3a1259", "#f8ecfb", "#ff5fa2"],
  gold: ["#2a2013", "#fbf4e4", "#d9a441"],
  mono: ["#141414", "#f6f6f4", "#ff4b3e"],
};
const SIZES = { portrait: [1080, 1350], square: [1080, 1080], story: [1080, 1920] };
const SANS = '"Segoe UI", system-ui, -apple-system, Roboto, "Noto Sans", sans-serif';
const SERIF = 'Georgia, "Noto Serif", "Nirmala UI", serif';
const RTL = /[\u0590-\u08ff]/;

// ---- text ----

/** Words to break a line at. Scripts without spaces are cut where a word ends. */
function pieces(c, text, width) {
  return text.split(/\s+/).filter(Boolean).flatMap((word) => {
    if (c.measureText(word).width <= width) return [{ word, gap: " " }];
    const parts = [...new Intl.Segmenter(undefined, { granularity: "word" }).segment(word)].map((s) => s.segment);
    const small = parts.length > 1 ? parts : [...new Intl.Segmenter().segment(word)].map((s) => s.segment);
    return small.map((part, i) => ({ word: part, gap: i ? "" : " " }));
  });
}

function wrap(c, text, width) {
  const lines = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const { word, gap } of pieces(c, paragraph, width)) {
      const longer = line ? line + gap + word : word;
      if (line && c.measureText(longer).width > width) { lines.push(line); line = word; }
      else line = longer;
    }
    if (line) lines.push(line);
  }
  return lines;
}

/** The largest size at which the text fits the box, without cutting words if possible. */
function fit(c, text, { width, height, max, min = 26, weight = 700, family = SANS, leading = 1.18 }) {
  // Letters with marks above and below, as in Hindi, need more room between lines.
  const tall = /[\u0900-\u0dff\u0e00-\u0e7f]/.test(text) ? leading + 0.17 : leading;
  let size = max;
  for (; ; size -= 3) {
    c.font = `${weight} ${size}px ${family}`;
    const widest = Math.max(0, ...text.split(/\s+/).map((w) => c.measureText(w).width));
    const lines = wrap(c, text, width);
    const step = size * tall;
    if (size <= min || (widest <= width && lines.length * step <= height)) {
      const room = Math.max(1, Math.floor(height / step));
      const kept = lines.slice(0, room);
      if (kept.length < lines.length) kept[room - 1] = `${kept[room - 1].replace(/.{2}$/u, "")}…`;
      return { lines: kept, size, step, font: c.font, height: kept.length * step };
    }
  }
}

function write(c, t, x, y, width, { colour, align = "start", each }) {
  if (!t.lines.length) return y;
  c.font = t.font;
  c.fillStyle = colour;
  c.textBaseline = "middle";
  const rtl = RTL.test(t.lines[0]);
  c.direction = rtl ? "rtl" : "ltr";
  c.textAlign = align;
  const at = align === "center" ? x + width / 2 : rtl ? x + width : x;
  t.lines.forEach((line, i) => {
    const middle = y + t.step * (i + 0.5);
    each?.(line, at, middle, c.measureText(line).width);
    c.fillStyle = colour;
    c.fillText(line, at, middle);
  });
  c.direction = "ltr";
  return y + t.height;
}

// ---- shapes ----

function cover(c, img, x, y, w, h) {
  const scale = Math.max(w / img.width, h / img.height);
  const [sw, sh] = [w / scale, h / scale];
  c.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, x, y, w, h);
}

function inside(c, path, draw) {
  c.save();
  c.beginPath();
  path();
  c.clip();
  draw();
  c.restore();
}

function disc(c, x, y, r, colour) {
  c.fillStyle = colour;
  c.beginPath();
  c.arc(x, y, r, 0, Math.PI * 2);
  c.fill();
}

const tint = (hex, alpha) => `${hex}${Math.round(alpha * 255).toString(16).padStart(2, "0")}`;

/** Brand at one end, page number at the other, and an arrow while there is more. */
function furniture(c, d, colour, y) {
  const { w, m, brand, at, count, accent } = d;
  c.font = `600 32px ${SANS}`;
  c.textBaseline = "middle";
  c.fillStyle = colour;
  if (brand) { c.textAlign = "left"; c.fillText(brand, m, y, w * 0.6); }
  if (count < 2) return;
  c.textAlign = "right";
  c.fillText(`${at + 1}/${count}`, w - m - (at < count - 1 ? 76 : 0), y);
  if (at === count - 1) return;
  c.strokeStyle = accent;
  c.lineWidth = 6;
  c.lineCap = c.lineJoin = "round";
  c.beginPath();
  c.moveTo(w - m - 52, y); c.lineTo(w - m, y);
  c.moveTo(w - m - 18, y - 18); c.lineTo(w - m, y); c.lineTo(w - m - 18, y + 18);
  c.stroke();
}

// ---- looks ----

const DRAW = {
  photo(c, d) {
    const { w, h, m, dark, accent, img, bottom } = d;
    if (img) cover(c, img, 0, 0, w, h);
    else {
      c.fillStyle = dark; c.fillRect(0, 0, w, h);
      const glow = c.createRadialGradient(w * 0.75, h * 0.22, 40, w * 0.75, h * 0.22, w * 0.9);
      glow.addColorStop(0, tint(accent, 0.85)); glow.addColorStop(1, tint(accent, 0));
      c.fillStyle = glow; c.fillRect(0, 0, w, h);
      c.strokeStyle = "#ffffff22"; c.lineWidth = 3;
      for (let r = 130; r < w; r += 95) { c.beginPath(); c.arc(w * 0.75, h * 0.22, r, 0, Math.PI * 2); c.stroke(); }
    }
    const shade = c.createLinearGradient(0, h * 0.28, 0, h);
    shade.addColorStop(0, tint(dark, 0)); shade.addColorStop(0.55, tint(dark, 0.78)); shade.addColorStop(1, tint(dark, 0.97));
    c.fillStyle = shade; c.fillRect(0, 0, w, h);
    const head = fit(c, d.headline, { width: w - 2 * m, height: h * 0.3, max: 118, weight: 800, leading: 1.08 });
    const body = fit(c, d.text, { width: w - 2 * m, height: h * 0.13, max: 44, weight: 400, leading: 1.35 });
    let y = h - bottom - 70 - body.height - (d.text ? 22 : 0) - head.height;
    c.fillStyle = accent; c.fillRect(m, y - 40, 96, 12);
    y = write(c, head, m, y, w - 2 * m, { colour: "#ffffff" });
    write(c, body, m, y + 22, w - 2 * m, { colour: "#ffffffe6" });
    furniture(c, d, "#ffffff", h - bottom);
  },

  bold(c, d) {
    const { w, h, m, dark, light, accent, img, top, bottom } = d;
    c.fillStyle = dark; c.fillRect(0, 0, w, h);
    const head = fit(c, d.headline, { width: w - 2 * m, height: h * 0.4, max: 172, weight: 900, leading: 1.02 });
    const y = write(c, head, m, top, w - 2 * m, { colour: light }) + 40;
    // The circle fills what the headline leaves, and the text stands beside it.
    const r = Math.min(w * 0.4, (h - bottom - 56 - y) / 2), x = w - r * 0.78;
    disc(c, x, y + r, r, accent);
    if (img) inside(c, () => c.arc(x, y + r, r - 22, 0, Math.PI * 2), () => cover(c, img, x - r, y, 2 * r, 2 * r));
    else disc(c, x, y + r, r * 0.52, dark);
    const body = fit(c, d.text, { width: x - r - m - 30, height: 2 * r, max: 42, weight: 500, leading: 1.35 });
    write(c, body, m, y, x - r - m - 30, { colour: light });
    furniture(c, { ...d, accent: light }, light, h - bottom);
  },

  elegant(c, d) {
    const { w, h, m, dark, light, accent, img, top, bottom } = d;
    c.fillStyle = light; c.fillRect(0, 0, w, h);
    c.strokeStyle = tint(dark, 0.55); c.lineWidth = 3;
    c.strokeRect(44, 44, w - 88, h - 88);
    let y = top + 10, room = h - top - bottom - 90;
    if (img) {
      const aw = w * 0.52, ah = room * 0.52, ax = (w - aw) / 2;
      const arch = () => { c.moveTo(ax, y + ah); c.lineTo(ax, y + aw / 2); c.arc(w / 2, y + aw / 2, aw / 2, Math.PI, 0); c.lineTo(ax + aw, y + ah); c.closePath(); };
      inside(c, arch, () => cover(c, img, ax, y, aw, ah));
      y += ah + 34; room -= ah + 34;
    }
    const width = w - 2 * m - 60;
    const head = fit(c, d.headline, { width, height: room * (d.text ? 0.58 : 0.9), max: img ? 88 : 116, weight: 600, family: SERIF, leading: 1.14 });
    const body = fit(c, d.text, { width: width - 40, height: room * 0.3, max: 38, weight: 400, leading: 1.45 });
    const all = head.height + (d.text ? 70 + body.height : 0);
    y += Math.max(0, (room - all) / 2);
    y = write(c, head, m + 30, y, width, { colour: dark, align: "center" });
    if (d.text) {
      c.save(); c.translate(w / 2, y + 36); c.rotate(Math.PI / 4); c.fillStyle = accent; c.fillRect(-9, -9, 18, 18); c.restore();
      c.fillStyle = tint(dark, 0.35); c.fillRect(w / 2 - 130, y + 35, 100, 2); c.fillRect(w / 2 + 30, y + 35, 100, 2);
      write(c, body, m + 50, y + 70, width - 40, { colour: dark, align: "center" });
    }
    furniture(c, d, dark, h - bottom);
  },

  playful(c, d) {
    const { w, h, m, dark, light, accent, img, top, bottom } = d;
    c.fillStyle = light; c.fillRect(0, 0, w, h);
    disc(c, w * 0.04, h * 0.95, w * 0.34, tint(accent, 0.5));
    disc(c, w * 0.98, h * 0.05, w * 0.27, accent);
    for (let i = 0; i < 5; i++) for (let j = 0; j < 4; j++) disc(c, w * 0.8 + i * 34, h * 0.8 + j * 34, 5, tint(dark, 0.35));
    let y = top, room = h - top - bottom - 80;
    if (img) {
      const pw = w * 0.62, ph = room * 0.5;
      c.save(); c.translate(w * 0.44, y + ph / 2 + 12); c.rotate(-0.055);
      c.shadowColor = "#00000038"; c.shadowBlur = 40; c.shadowOffsetY = 16;
      c.fillStyle = "#ffffff"; c.beginPath(); c.roundRect(-pw / 2 - 20, -ph / 2 - 20, pw + 40, ph + 40, 34); c.fill();
      c.shadowColor = "transparent";
      inside(c, () => c.roundRect(-pw / 2, -ph / 2, pw, ph, 20), () => cover(c, img, -pw / 2, -ph / 2, pw, ph));
      c.restore();
      y += ph + 74; room -= ph + 74;
    }
    const width = w - 2 * m;
    const head = fit(c, d.headline, { width: width - 30, height: room * (d.text ? 0.62 : 0.9), max: img ? 104 : 142, weight: 900, leading: 1.14 });
    const body = fit(c, d.text, { width, height: room * 0.28, max: 42, weight: 500, leading: 1.35 });
    if (!img) y += Math.max(0, (room - head.height - body.height - 30) / 2);
    y = write(c, head, m, y, width, { colour: dark, each: (line, x, middle, long) => {
      c.fillStyle = tint(accent, 0.55);
      c.beginPath(); c.roundRect((c.direction === "rtl" ? x - long : x) - 12, middle + head.size * 0.08, long + 24, head.size * 0.34, 12); c.fill();
    } });
    write(c, body, m, y + 28, width, { colour: dark });
    furniture(c, { ...d, accent: dark }, dark, h - bottom);
  },

  minimal(c, d) {
    const { w, h, m, dark, light, accent, img, top, bottom } = d;
    c.fillStyle = light; c.fillRect(0, 0, w, h);
    let y = top;
    if (img) { cover(c, img, 0, 0, w, h * 0.55); y = h * 0.55 + 64; }
    const room = h - y - bottom - 60, width = w - 2 * m;
    const head = fit(c, d.headline, { width, height: room * (d.text ? 0.58 : 0.9), max: img ? 84 : 128, weight: 700, leading: 1.1 });
    const body = fit(c, d.text, { width, height: room * 0.32, max: 40, weight: 400, leading: 1.45 });
    if (!img) y += Math.max(0, (room - head.height - body.height - 30) * 0.55);
    c.fillStyle = accent; c.fillRect(m, y - 30, 34, 34);
    y = write(c, head, m, y + 26, width, { colour: dark });
    write(c, body, m, y + 24, width, { colour: tint(dark, 0.8) });
    furniture(c, d, dark, h - bottom);
  },

  subtitle(c, d) {
    const { w, h, dark, img } = d;
    if (img) cover(c, img, 0, 0, w, h);
    else { c.fillStyle = dark; c.fillRect(0, 0, w, h); }
    const width = w * 0.9;
    const t = fit(c, [d.headline, d.text].filter(Boolean).join("\n"), { width, height: h * 0.34, max: Math.round(Math.min(w, h * 1.4) / 15), min: 18, weight: 700, leading: 1.25 });
    c.lineJoin = "round";
    write(c, t, (w - width) / 2, h * 0.955 - t.height, width, { colour: "#ffffff", align: "center", each: (line, x, middle) => {
      c.strokeStyle = "#000000d9"; c.lineWidth = t.size * 0.2; c.strokeText(line, x, middle);
    } });
  },
};

/** Draws slide `at` of a post. `img` is a loaded picture or null. */
export function drawPost(canvas, post, at, img) {
  let [w, h] = SIZES[post.shape] || SIZES.portrait;
  if (post.look === "subtitle" && img) { // the picture keeps its own shape
    const scale = Math.min(1, 1920 / Math.max(img.width, img.height));
    [w, h] = [Math.round(img.width * scale), Math.round(img.height * scale)];
  }
  canvas.width = w;
  canvas.height = h;
  const c = canvas.getContext("2d");
  const [dark, light, accent] = COLOURS[post.colour] || COLOURS.forest;
  const story = post.shape === "story"; // Instagram covers the top and bottom of a story
  const slide = post.slides[at];
  (DRAW[post.look] || DRAW.photo)(c, {
    w, h, dark, light, accent, img, at, count: post.slides.length, brand: post.brand,
    m: 84, top: story ? 270 : 110, bottom: story ? 340 : 92, headline: slide.headline, text: slide.text,
  });
}

export const loadPicture = (src) => new Promise((done) => {
  const img = new Image();
  img.onload = () => {
    // A photo from a phone can take 50 MB once opened. This is as sharp as is needed.
    const scale = Math.min(1, 2160 / Math.max(img.naturalWidth, img.naturalHeight));
    const small = document.createElement("canvas");
    small.width = Math.max(1, Math.round(img.naturalWidth * scale));
    small.height = Math.max(1, Math.round(img.naturalHeight * scale));
    small.getContext("2d").drawImage(img, 0, 0, small.width, small.height);
    if (src.startsWith("blob:")) URL.revokeObjectURL(src);
    done(small);
  };
  img.onerror = () => done(null);
  img.src = src;
});
