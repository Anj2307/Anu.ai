// The demo on the product page. The same rules as anu/core/privacy.py, in the browser.

const luhn = (text) => {
  const digits = [...text].filter((c) => /\d/.test(c)).map(Number).reverse();
  return digits.reduce((sum, d, i) => sum + (i % 2 ? (d * 2 > 9 ? d * 2 - 9 : d * 2) : d), 0) % 10 === 0;
};
const KINDS = [
  ["KEY", /\b(?:sk|lsv2|tvly|duffel_test|duffel_live|ghp|gho)[-_][\w-]{16,}/g],
  ["EMAIL", /[\w.+-]+@[\w-]+\.[\w.-]*\w/g],
  ["CARD", /(?<![\w.])\d(?:[ -]?\d){12,18}(?![\w.])/g, luhn],
  ["AADHAAR", /(?<![\w.])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![\w])/g],
  ["PAN", /\b[A-Z]{5}\d{4}[A-Z]\b/g],
  ["PHONE", /(?<![\w.])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)/g],
];

function hide(text) {
  const marks = new Map();
  for (const [kind, pattern, right = () => true] of KINDS) {
    text = text.replace(pattern, (value) => {
      if (!right(value)) return value;
      if (!marks.has(value)) marks.set(value, `[${kind}_${[...marks.values()].filter((m) => m.startsWith(`[${kind}_`)).length + 1}]`);
      return marks.get(value);
    });
  }
  return { text, count: marks.size };
}

const you = document.getElementById("you");
const model = document.getElementById("model");
const count = document.getElementById("count");

function show() {
  const { text, count: hidden } = hide(you.value);
  model.replaceChildren(...text.split(/(\[[A-Z]+_\d+\])/).map((part, i) => {
    if (i % 2 === 0) return part;
    const mark = document.createElement("mark");
    mark.textContent = part;
    return mark;
  }));
  count.textContent = `${hidden} private detail${hidden === 1 ? "" : "s"} replaced. Edit the text to try it. This demo runs in your browser and sends nothing.`;
}
you.addEventListener("input", show);
show();
