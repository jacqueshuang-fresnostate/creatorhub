// Only injected by a managed workspace. This short view ID cannot authenticate a request.
(() => {
  const view = document.currentScript.dataset.view;
  const api = (raw) => {
    const url = new URL(raw, location.href);
    return url.origin === location.origin && url.pathname.startsWith('/api/');
  };
  const send = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (!api(input instanceof Request ? input.url : input)) return send(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set('X-Jhub-View', view);
    return send(input, { ...init, headers });
  };
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(method, url, ...args) {
    open.call(this, method, url, ...args);
    if (api(url)) this.setRequestHeader('X-Jhub-View', view);
  };
  try {
    const marker = 'jhub:active-view';
    if (sessionStorage.getItem(marker) !== view) {
      sessionStorage.removeItem('creatorhub-risk-admin-token');
      sessionStorage.setItem(marker, view);
    }
    localStorage.setItem(marker, view);
    window.addEventListener('storage', event => {
      if ((event.key === null || event.key === marker) && event.newValue !== view) location.replace('/');
    });
    window.addEventListener('pageshow', event => {
      if (event.persisted && localStorage.getItem(marker) !== view) location.replace('/');
    });
  } catch { /* Private browsers may not allow Web Storage. Server checks remain mandatory. */ }
})();
