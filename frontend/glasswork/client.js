// Glasswork v1.1.0, vendored at 2fb84e9cda31b83c83ec325dcc1451324b352c2e.
// Each visible plate gets its own fitted lens. Unmounted and off-screen controls
// keep no SVG definitions or resize listeners.
import { liquidGlass, isLensSupported } from './vendor/lens.js';
import { sampler, adapt, tintFloor } from './vendor/adapt.js';

const selector = '[data-glasswork]';
const root = document.documentElement;
const dark = matchMedia('(prefers-color-scheme: dark)');
const reduced = matchMedia('(prefers-reduced-transparency: reduce)');
const forced = matchMedia('(forced-colors: active)');
const canRefract = isLensSupported();
const surfaces = new Map();

function kind() {
  return ['light', 'dark'].includes(root.dataset.theme) ? root.dataset.theme : dark.matches ? 'dark' : 'light';
}

function solid() {
  return forced.matches || reduced.matches || root.dataset.transparency === 'reduced';
}

function update(el, state) {
  el.dataset.kind = kind();
  const enabled = state.visible && !document.hidden && !solid() && canRefract;
  if (enabled && !state.lens) {
    state.lens = liquidGlass(el, { rim:40, edge:1.1, power:2.6, dispersion:0.15 });
  } else if (!enabled && state.lens) {
    state.lens.destroy();
    state.lens = null;
  }
}

const viewport = new IntersectionObserver(entries => {
  for (const { target, isIntersecting } of entries) {
    const state = surfaces.get(target);
    if (state) { state.visible = isIntersecting; update(target, state); }
  }
});

function visit(tree, callback) {
  if (!(tree instanceof HTMLElement)) return;
  if (tree.matches(selector)) callback(tree);
  tree.querySelectorAll(selector).forEach(callback);
}

function attach(el) {
  if (surfaces.has(el) || !el.isConnected) return;
  const state = { visible:false, lens:null };
  surfaces.set(el, state);
  update(el, state);
  viewport.observe(el);
}

function detach(el) {
  const state = surfaces.get(el);
  if (!state) return;
  viewport.unobserve(el);
  state.lens?.destroy();
  surfaces.delete(el);
  el.removeAttribute('data-kind');
}

visit(document.body, attach);
new MutationObserver(records => {
  for (const change of records) {
    if (change.type === 'attributes') {
      if (change.target.matches(selector)) attach(change.target);
      else detach(change.target);
    } else {
      for (const node of change.removedNodes) {
        if (!node.isConnected) visit(node, detach);
      }
      for (const node of change.addedNodes) visit(node, attach);
    }
  }
}).observe(document.body, { childList:true, subtree:true, attributes:true, attributeFilter:['data-glasswork'] });

// Only the portal illustrations are sampled. They are first-party, and the
// object-fit crop and animated image bounds determine which pixels lie under a control.
const reel = document.querySelector('.reel');
let reader;
let sampleFrame = 0;
function sampleReel() {
  sampleFrame = 0;
  if (document.hidden || solid()) return;
  const img = reel.querySelector('.slide[aria-hidden="false"] img');
  if (!img?.complete || !img.naturalWidth) return;
  const frame = img.getBoundingClientRect();
  if (!frame.width || !frame.height) return;
  reader ??= sampler();
  const position = getComputedStyle(img).objectPosition.split(' ').map(value => parseFloat(value) / 100);
  if (!reader.capture(img, frame.width, frame.height, ...position)) return;
  for (const el of reel.querySelectorAll(selector)) {
    const box = el.getBoundingClientRect();
    const patch = reader.sample({ x:box.left - frame.left, y:box.top - frame.top, w:box.width, h:box.height });
    if (!patch) continue;
    const ink = el.dataset.kind === 'dark' ? 'light' : 'dark';
    const material = adapt(patch, ink);
    el.style.setProperty('--gw-density', material.density.toFixed(3));
    el.style.setProperty('--gw-keep', material.saturate.toFixed(3));
    el.style.setProperty('--gw-sample-floor', tintFloor(patch.luminance, patch.texture, ink, ink === 'dark' ? 1 : .12).toFixed(3));
  }
}

function queueSample() {
  if (reel && !sampleFrame) sampleFrame = requestAnimationFrame(sampleReel);
}
if (reel) {
  new ResizeObserver(queueSample).observe(reel);
  new MutationObserver(queueSample).observe(reel.querySelector('.frames'), {
    subtree:true, attributes:true, attributeFilter:['aria-hidden'],
  });
  reel.addEventListener('load', queueSample, true);
  reel.addEventListener('transitionend', queueSample);
  reel.addEventListener('animationend', queueSample);
  queueSample();
}

function sync() {
  for (const [el, state] of surfaces) update(el, state);
  queueSample();
}
for (const query of [dark, reduced, forced]) query.addEventListener('change', sync);
document.addEventListener('visibilitychange', sync);
new MutationObserver(sync).observe(root, { attributes:true, attributeFilter:['data-theme', 'data-transparency'] });
