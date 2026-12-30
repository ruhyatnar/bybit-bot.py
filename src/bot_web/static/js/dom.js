// Pembantu DOM kecil: cari elemen, isi teks, dan ganti anak hanya bila berubah.

export const $ = id => document.getElementById(id);

export function setText(id, text, className) {
  const el = $(id);
  if (!el) return;
  if (el.textContent !== text) el.textContent = text;
  if (className !== undefined && el.className !== className) el.className = className;
}
export function element(tag, text, props = {}) {
  return Object.assign(document.createElement(tag), {textContent: text}, props);
}
// Isi yang sama tidak diganti supaya seleksi teks dan posisi pembaca layar tidak hilang saat update langsung.
export function replaceChanged(el, ...nodes) {
  if (nodes.length === el.childNodes.length && nodes.every((n, i) => n.isEqualNode(el.childNodes[i]))) return;
  el.replaceChildren(...nodes);
}

export function appendFacts(container, items) {
  const nodes = items.flatMap(([k, v, className]) => {
    const dt = element('dt', k);
    const dd = element('dd', '', className ? {className} : {});
    if (v instanceof Node) dd.append(v);
    else dd.textContent = v;
    return [dt, dd];
  });
  replaceChanged(container, ...nodes);
}
