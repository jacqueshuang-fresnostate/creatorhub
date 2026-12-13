// Keep ordinary links, forms and <details> usable without the enhanced console.
(() => {
  const root = document.querySelector('.console');
  const toggle = root.querySelector('.rail-switch');
  const rail = root.querySelector('.rail');
  const nav = root.querySelector('#nav-drawer');
  const mobile = matchMedia('(max-width: 960px)');
  const pager = root.querySelector('.member-pager select');
  pager?.addEventListener('change', () => pager.form.requestSubmit());
  const profile = root.querySelector('.profile-menu');
  document.addEventListener('click', event => {
    if (!profile.contains(event.target)) profile.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && profile.open) {
      profile.open = false;
      profile.querySelector('summary').focus();
    }
  });
  if (!nav.showModal) return;

  for (const dialog of root.querySelectorAll('.side-dialog')) {
    dialog.querySelector('.dismiss').onclick = () => dialog.close();
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right) dialog.close();
    });
  }
  function resize() {
    if (nav.open) nav.close();
    toggle.setAttribute('aria-expanded', String(!mobile.matches && !root.classList.contains('compact')));
  }
  nav.addEventListener('close', () => {
    root.prepend(rail);
    resize();
  });
  mobile.addEventListener('change', resize);
  toggle.onclick = () => {
    if (mobile.matches) {
      nav.append(rail);
      nav.showModal();
      toggle.setAttribute('aria-expanded', 'true');
    } else {
      root.classList.toggle('compact');
      resize();
    }
  };
  root.classList.add('enhanced');
  toggle.hidden = false;
  resize();

  const drawer = root.querySelector('#member-drawer');
  if (!drawer) return;
  // Return to the same part of a long, filtered directory after a POST redirect.
  const positionKey = 'jhub-member-list-y';
  drawer.addEventListener('submit', event => {
    if (event.defaultPrevented) return;
    try { sessionStorage.setItem(positionKey, String(scrollY)); } catch { /* optional */ }
  });
  try {
    const position = Number(sessionStorage.getItem(positionKey));
    sessionStorage.removeItem(positionKey);
    const banner = root.querySelector('#result[role=status]:not(:has(code))');
    if (position > 0 && banner && location.hash === '#result') {
      window.addEventListener('load', () => requestAnimationFrame(() => {
        scrollTo(0, position);
        if (banner.getBoundingClientRect().top < 70) {
          banner.classList.add('saved-toast');
          setTimeout(() => banner.classList.remove('saved-toast'), 5000);
        }
      }), {once:true});
    }
  } catch { /* optional */ }
  const target = drawer.querySelector('.drawer-body');
  function present(details) {
    if (drawer.open) return;
    const body = details.lastElementChild;
    const trigger = details.querySelector('summary');
    drawer.querySelector('h2').textContent = details.dataset.drawer;
    target.append(body);
    details.open = true;
    drawer.addEventListener('close', () => {
      for (const input of body.querySelectorAll('input[type=password]')) input.value = '';
      details.append(body);
      details.open = false;
      trigger.focus({preventScroll:true});
    }, {once:true});
    drawer.showModal();
    drawer.scrollTop = 0;
  }
  const entries = root.querySelectorAll('[data-drawer]');
  for (const details of entries) {
    const trigger = details.querySelector('summary');
    trigger.setAttribute('aria-haspopup','dialog');
    trigger.addEventListener('click', event => {
      event.preventDefault();
      present(details);
    });
  }
  // Form errors from a redirect reopen the same editor after the preview
  // listeners in forms.js have been attached to the original details.
  document.addEventListener('DOMContentLoaded', () => {
    for (const entry of entries) {
      if (!entry.open) continue;
      const warning = document.querySelector('#result[role=alert]');
      if (warning) entry.lastElementChild.prepend(warning);
      present(entry);
      break;
    }
  });
})();
