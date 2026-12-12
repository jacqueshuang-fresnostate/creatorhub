// Progressive controls. All submissions and credential checks still go through the native forms.
(() => {
  for (const button of document.querySelectorAll('.secret-toggle')) {
    const input = document.getElementById(button.getAttribute('aria-controls'));
    if (!input) continue;
    button.hidden = false;
    button.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.classList.toggle('is-shown', show);
      button.setAttribute('aria-label', (show ? '隐藏' : '显示') + button.dataset.label);
    });
  }

  for (const form of document.querySelectorAll('form.auth-form')) {
    const password = form.elements.namedItem('password');
    const confirm = form.elements.namedItem('confirm');
    if (!password || !confirm) continue;
    const feedback = form.querySelector('#password-match');
    let hasChecked = false;
    function update() {
      const mismatch = confirm.value.length > 0 && confirm.value !== password.value;
      const message = mismatch ? '两次密码不同，请重新确认。' : '';
      confirm.setCustomValidity(message);
      feedback.textContent = hasChecked ? message : '';
      if (hasChecked && mismatch) confirm.setAttribute('aria-invalid', 'true');
      else confirm.removeAttribute('aria-invalid');
    }
    function showFeedback() {
      hasChecked = true;
      update();
    }
    for (const input of [password, confirm]) {
      input.addEventListener('input', update);
      input.addEventListener('change', update);
    }
    confirm.addEventListener('blur', showFeedback);
    confirm.addEventListener('invalid', showFeedback);
    form.addEventListener('submit', event => {
      showFeedback();
      if (!confirm.reportValidity()) event.preventDefault();
    });
  }

  const resend = document.querySelector('button.resend[data-wait]');
  if (resend) {
    const ready = Date.now() + Number(resend.dataset.wait) * 1000;
    const label = resend.textContent;
    function refresh() {
      const seconds = Math.max(0, Math.ceil((ready - Date.now()) / 1000));
      resend.disabled = seconds > 0;
      resend.textContent = seconds ? seconds + ' 秒后可重发' : label;
      if (seconds) setTimeout(refresh, 1000);
    }
    refresh();
  }

  document.querySelector('.form-error')?.focus();
})();
