// Only progressive enhancements. Credentials are submitted by the browser, not JS.
(() => {
  const one = selector => document.querySelector(selector);
  const theme = one('.theme');
  const root = document.documentElement;
  const system = matchMedia('(prefers-color-scheme: dark)');
  const appearanceKey = 'creatorhub-appearance';
  const legacyKey = 'jhub-portal-theme';
  function readAppearance() {
    let stored;
    try { stored = JSON.parse(localStorage.getItem(appearanceKey)); } catch { /* optional */ }
    if (!stored || typeof stored !== 'object' || Array.isArray(stored)) stored = {};
    if (!['light', 'dark', 'system'].includes(stored.theme)) {
      let legacy;
      try { legacy = localStorage.getItem(legacyKey); } catch { /* optional */ }
      stored.theme = ['light', 'dark'].includes(legacy) ? legacy : 'system';
    }
    return stored;
  }
  let preference = readAppearance();
  const apply = () => {
    const dark = preference.theme === 'system' ? system.matches : preference.theme === 'dark';
    root.dataset.themeMode = preference.theme;
    root.dataset.theme = dark ? 'dark' : 'light';
    root.dataset.transparency = preference.transparency === 'reduced' ? 'reduced' : 'system';
    root.dataset.motion = preference.motion === 'reduced' ? 'reduced' : 'system';
    theme.title = dark ? '切换到浅色模式' : '切换到深色模式';
    theme.setAttribute('aria-label', theme.title);
  };
  apply();
  theme.hidden = false;
  theme.onclick = () => {
    preference = { ...readAppearance(), theme: root.dataset.theme === 'dark' ? 'light' : 'dark' };
    apply();
    try { localStorage.setItem(appearanceKey, JSON.stringify(preference)); } catch { /* optional */ }
  };
  system.addEventListener('change', () => { if (preference.theme === 'system') apply(); });
  function sync() {
    preference = readAppearance();
    apply();
  }
  window.addEventListener('storage', event => {
    if ([appearanceKey, legacyKey, null].includes(event.key)) sync();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) sync(); });

  const reveal = one('#reveal');
  if (reveal) {
    reveal.hidden = false;
    reveal.onclick = () => {
      const password = one('#password');
      const show = password.type === 'password';
      password.type = show ? 'text' : 'password';
      reveal.setAttribute('aria-label', show ? '隐藏密码' : '显示密码');
      reveal.classList.toggle('shown', show);
    };
  }

  const reel = one('.reel');
  if (!reel) return;

  const slides = [...reel.querySelectorAll('.slide')];
  const choices = [...reel.querySelectorAll('.frame-choice')];
  const playback = one('#playback');
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let current = slides.findIndex(slide => slide.getAttribute('aria-hidden') === 'false');
  let target = current;
  let sequence = 0;
  let playing = !reducedMotion.matches && preference.motion !== 'reduced';
  let timer;

  function schedule() {
    clearTimeout(timer);
    reel.dataset.playing = String(playing && !document.hidden);
    playback.classList.toggle('paused', !playing);
    playback.setAttribute('aria-label', playing ? '暂停轮播' : '播放轮播');
    if (playing && !document.hidden) timer = setTimeout(() => display(target + 1), 7500);
  }

  async function display(index) {
    target = (index + slides.length) % slides.length;
    const ticket = ++sequence;
    const destination = target;
    const slide = slides[destination];
    const img = slide.querySelector('img');
    if (img.getAttribute('src') !== img.dataset.full) {
      const source = slide.querySelector('source');
      source.srcset = source.dataset.wide;
      img.src = img.dataset.full;
    }
    // Keep the previous illustration on screen during slow loads and rapid selections.
    try {
      await img.decode();
    } catch {
      if (!img.naturalWidth) {
        if (ticket === sequence) { target = current; playing = false; schedule(); }
        return;
      }
    }
    if (ticket !== sequence) return;
    slides[current].setAttribute('aria-hidden', 'true');
    choices[current].setAttribute('aria-pressed', 'false');
    current = destination;
    slide.setAttribute('aria-hidden', 'false');
    choices[current].setAttribute('aria-pressed', 'true');
    schedule();
  }

  function pause() {
    sequence++;
    target = current;
    playing = false;
    schedule();
  }

  function select(index) {
    pause();
    display(index);
  }

  choices.forEach((button, index) => {
    button.addEventListener('click', () => select(index));
    button.addEventListener('keydown', event => {
      const destinations = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: slides.length - 1 };
      if (!Object.hasOwn(destinations, event.key)) return;
      event.preventDefault();
      const next = (destinations[event.key] + slides.length) % slides.length;
      choices[next].focus();
      select(next);
    });
  });
  playback.addEventListener('click', () => {
    if (playing) pause();
    else { playing = true; schedule(); }
  });
  document.addEventListener('focusin', event => {
    if (event.target.closest('form, .filmstrip')) pause();
  });
  document.addEventListener('visibilitychange', schedule);
  reducedMotion.addEventListener('change', event => { if (event.matches) pause(); });
  new MutationObserver(() => {
    if (preference.motion === 'reduced' && playing) pause();
  }).observe(root, { attributes:true, attributeFilter:['data-motion'] });

  const surface = reel.querySelector('.frames');
  let gesture;
  surface.addEventListener('pointerdown', event => {
    if (event.isPrimary && event.pointerType !== 'mouse') {
      gesture = { id: event.pointerId, x: event.clientX, y: event.clientY };
      surface.setPointerCapture(event.pointerId);
    }
  });
  surface.addEventListener('pointercancel', () => { gesture = null; });
  surface.addEventListener('pointerup', event => {
    if (!gesture || event.pointerId !== gesture.id) return;
    const dx = event.clientX - gesture.x;
    const dy = event.clientY - gesture.y;
    gesture = null;
    if (Math.abs(dx) >= 40 && Math.abs(dx) > Math.abs(dy) * 1.5) select(target + (dx < 0 ? 1 : -1));
  });

  reel.querySelector('.reel-controls').hidden = false;
  schedule();
})();
