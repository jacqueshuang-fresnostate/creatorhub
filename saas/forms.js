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

// The gateway validates every change. These previews never supply an expiry date.
(() => {
  const dialog = document.querySelector('dialog.confirm-action');
  if (!dialog) return;
  const clock = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', hourCycle: 'h23', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit',
  });
  function preview(form) {
    const plan = form.elements.plan;
    const days = form.elements.days;
    const cancel = plan.value === 'free';
    const until = Number(form.dataset.until) * 1000;
    const now = Date.now();
    const renewing = until > now;
    const label = cancel ? '取消开通' : !renewing ? '开通套餐' :
      form.dataset.current === plan.value ? '续期套餐' : '切换套餐';
    const end = Math.max(now, until) + Number(days.value) * 86400000;
    const detail = cancel ? '立即恢复免费档，剩余开通时间将清零。' :
      (renewing ? '从原到期日顺延，' : '') + '预计至 ' + clock.format(end) + '（北京时间）。';
    const button = form.querySelector('button[value=grant]');
    if (button.textContent !== label) button.textContent = label;
    const hint = form.querySelector('.grant-preview');
    const text = detail + '不生成订单，不计入实收。';
    if (hint.textContent !== text) hint.textContent = text;
    days.disabled = cancel;
    const seats = cancel || (renewing && form.dataset.current !== plan.value)
      ? '子账户名额可能减少，请先核对团队成员。' : '';
    return (cancel ? detail : plan.selectedOptions[0].textContent + ' · ' + days.value + ' 天。' + detail) + seats;
  }
  for (const form of document.querySelectorAll('form.grant')) {
    // WebKit fires password change between pointerdown and click. Replacing
    // the button text at that point can swallow the first click.
    for (const select of form.querySelectorAll('select')) {
      select.addEventListener('change', () => preview(form));
    }
    form.closest('details').addEventListener('toggle', event => {
      if (event.target.open) preview(form);
    });
    preview(form);
  }
  const warnings = {
    reset: '此账号的原密码和现有登录会话将立即失效。临时密码仅显示一次。',
    disable: '此账号将无法登录。暂停主账号也会暂停关联子账户。已提交的任务仍会继续，数据和工作台将保留。',
    enable: '此账号将恢复登录权限。',
    remove: '移除子账户将回收其全部授权，此操作无法撤回。',
    assign: '本次选择将立即替换此账号的全部授权。',
  };
  for (const form of document.querySelectorAll('form[data-member]')) {
    let confirmed = false;
    form.addEventListener('submit', event => {
      if (confirmed) return;
      const button = event.submitter;
      if (!button || (button.value !== 'grant' && !Object.hasOwn(warnings, button.value))) return;
      const info = button.value === 'grant' ? preview(form) : warnings[button.value];
      const message = form.dataset.member + ' · ' + info;
      if (!dialog.showModal) {
        if (!window.confirm(message)) event.preventDefault();
        return;
      }
      event.preventDefault();
      dialog.classList.toggle('destructive', ['disable', 'remove'].includes(button.value));
      dialog.querySelector('h2').textContent = '确认' + button.textContent;
      dialog.querySelector('p').textContent = message;
      dialog.returnValue = '';
      dialog.addEventListener('close', () => {
        if (dialog.returnValue !== 'ok') return;
        confirmed = true;
        try { form.requestSubmit(button); } finally { confirmed = false; }
      }, { once: true });
      dialog.showModal();
    });
  }
})();
