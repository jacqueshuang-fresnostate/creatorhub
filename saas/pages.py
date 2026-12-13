"""Server-rendered portal. No client-side credential storage or third-party assets."""
import time
from datetime import datetime
from html import escape
from secrets import token_hex
from urllib.parse import quote, urlencode

from starlette.responses import HTMLResponse

from . import accounts, billing, mail, plan_catalog

LOGOUT = '<form method="post" action="/logout"><button class="subtle">退出登录</button></form>'
CURRENT = '<label>当前密码<input name="current" type="password" autocomplete="current-password" maxlength="128" required></label>'


def stamp(value):
    return datetime.fromtimestamp(value, billing.CST).strftime('%Y-%m-%d %H:%M')


def money(cents):
    cents = int(cents)  # MySQL SUM over integer cents returns Decimal.
    return f'¥{cents // 100:,}.{cents % 100:02d}'


ICONS = {
    'users': 'M15 20v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0ZM16 4a3.5 3.5 0 0 1 0 7m2 3a4 4 0 0 1 4 4v2',
    'layers': 'm12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
    'ticket': 'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4V5ZM14 5v3m0 3v2m0 3v3',
    'audit': 'M12 21H5V3h10l4 4v4m-5-8v5h5M8 9h3m-3 4h2m9.5 3.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0Zm-1 2.5 3 3',
    'shield': 'm12 2 8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5l8-3ZM8 11l3 3 5-5',
    'grid': 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    'menu': 'M4 5h16M4 12h16M4 19h16',
    'logout': 'M12 3H4v18h8m-2-9h12m-5-5 5 5-5 5',
    'close': 'm6 6 12 12M18 6 6 18',
    'crown': 'm3 6 5 5 4-7 4 7 5-5-2 11H5L3 6Zm3 14h12',

    'next': 'M4 12h16m-7-7 7 7-7 7',
    'chevron': 'm6 9 6 6 6-6',
    'plus': 'M5 12h14M12 5v14',
    'magnify': 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM15.5 15.5 21 21',
    'card': 'M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM2 10h20M6 15h3',
    'order': 'M9 5H6a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3M9 2h6v5H9zM8 12h8m-8 4h5',
    'coins': 'M3 6a7 3 0 1 0 14 0A7 3 0 1 0 3 6ZM3 6v10c0 1.6 3 3 7 3m7-13v4M3 11c0 1.6 3 3 7 3m1-1a5 2.5 0 1 0 10 0 5 2.5 0 1 0-10 0Zm0 0v5a5 2.5 0 0 0 10 0v-5',
    'storage': 'M4 6a8 3 0 1 0 16 0A8 3 0 1 0 4 6Zm0 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
    'spark': 'M10 3c.8 6.5 2.5 8.2 9 9-6.5.8-8.2 2.5-9 9-.8-6.5-2.5-8.2-9-9 6.5-.8 8.2-2.5 9-9ZM19 2v5m-2.5-2.5h5',
    'pause': 'M8 5v14M16 5v14',
    'play': 'M6 4v16l13-8Z',
    'user': 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4.5 21v-1a6 6 0 0 1 6-6h3a6 6 0 0 1 6 6v1',
    'lock': 'M7 10V7a5 5 0 0 1 10 0v3m-11 0h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2Zm6 4v3',
    'eye': 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
    'hide': 'M3 3l18 18M9 5.4A10 10 0 0 1 12 5c6.5 0 10 7 10 7s-.7 1.5-2.4 3.2M6 7C3.5 9 2 12 2 12s3.5 7 10 7q2.8 0 4.9-1.4M10 10a3 3 0 0 0 4 4',
    'sun': 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
    'moon': 'M20.7 14A9 9 0 0 1 10 3.3 9 9 0 1 0 20.7 14Z',
}
COVERS = {
    'coast': '摄影师在山坡上拍摄夏日海湾',
    'train': '橙色列车穿过临海的山坡',
    'lane': '橘树下通往海边的石阶',
    'light': '海岛灯塔与傍晚的云彩',
}


def icon(name):
    return (f'<svg aria-hidden="true" class="icon {name}" viewBox="0 0 24 24" width="20" height="20" '
            f'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="{ICONS[name]}"/></svg>')


def gallery(start):
    frames, choices = [], []
    for key, description in COVERS.items():
        base = f'/_hub/covers/{key}'
        active = key == start
        src = f'{base}.webp' if active else f'{base}-thumb.webp'
        source = f'srcset="{base}-wide.webp"' if active else ''
        priority = ' fetchpriority="high"' if active else ''
        frames.append(f'''<picture class="slide" aria-hidden="{'false' if active else 'true'}">
            <source media="(max-width: 760px)" {source} data-wide="{base}-wide.webp">
            <img src="{src}" data-full="{base}.webp" alt="{description}" width="1122" height="1402"{priority}>
            </picture>''')
        choices.append(f'''<button type="button" class="frame-choice" aria-pressed="{'true' if active else 'false'}"
            aria-label="切换插画，{description}"><img src="{base}-thumb.webp" alt="" width="112" height="62"></button>''')
    return f'''<figure class="reel" aria-label="海岛插画轮播">
        <div class="frames">{''.join(frames)}</div>
        <div class="reel-controls" hidden>
            <div class="filmstrip" role="group" aria-label="选择插画"><span class="reel-glass" data-glasswork aria-hidden="true"></span>{''.join(choices)}</div>
            <button type="button" id="playback" aria-label="暂停轮播"><span class="reel-glass" data-glasswork aria-hidden="true"></span>{icon('pause')}{icon('play')}</button>
        </div></figure>'''


def page(title, body, *, wide=False, status=200, cover='coast', admin=False, signed_in=False, child=False):
    nonce = token_hex(16)
    brand = '<a href="/" class="brand" aria-label="J-hub 首页"><img src="/_hub/j-hub.svg" width="38" height="38" alt="">J-hub</a>'
    theme = f'''<button type="button" class="theme" hidden aria-label="切换明暗模式">{icon('moon')}{icon('sun')}</button>'''
    stylesheet = '<link rel="stylesheet" href="/_hub/console.css">' if wide else ''
    if wide:
        if title in ('团队成员', '工作台'):
            stylesheet += f'<link rel="stylesheet" href="/_hub/team.css"><script defer nonce="{nonce}" src="/_hub/team.js"></script>'
        stylesheet += f'<script defer nonce="{nonce}" src="/_hub/console.js"></script>'
        content = shell(title, body, brand, theme, admin, child)
    else:
        nav = ''
        if not signed_in:
            switch = '<a href="/">会员登录</a>' if admin else '<a href="/admin">管理员入口</a>'
            plans_link = '<a href="/plans">会员方案</a>' if title != '会员方案' else '<a href="/">会员登录</a>'
            nav = f'<nav class="site-nav" aria-label="网站导航">{plans_link}{switch}</nav>'
        content = f'''<main class="stage">
            <header class="masthead">{brand}{nav}{theme}</header>
            <section class="sheet"><div class="entry">{body}</div></section>
            {gallery(cover)}</main>'''
    return HTMLResponse(f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · J-hub</title>
<meta name="color-scheme" content="light dark">
<script nonce="{nonce}">
try {{
  const root=document.documentElement.dataset;
  let prefs;
  try {{ prefs=JSON.parse(localStorage.getItem('creatorhub-appearance')) }} catch {{}}
  const valid=['light','dark','system'];
  const mode=valid.includes(prefs?.theme) ? prefs.theme : localStorage.getItem('jhub-portal-theme');
  root.themeMode=valid.includes(mode) ? mode : 'system';
  root.theme=root.themeMode==='system' ? (matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light') : root.themeMode;
  root.transparency=prefs?.transparency==='reduced' ? 'reduced' : 'system';
}} catch {{}}
</script>
<link rel="icon" href="/_hub/j-hub.svg"><link rel="stylesheet" href="/_hub/portal.css">
{stylesheet}<link rel="stylesheet" href="/_hub/forms.css">
<link rel="stylesheet" href="/_hub/glasswork.css">
<script defer nonce="{nonce}" src="/_hub/portal.js"></script><script defer nonce="{nonce}" src="/_hub/forms.js"></script>
<script defer nonce="{nonce}" src="/_hub/glasswork.js"></script></head>
<body>{content}</body></html>''', status_code=status, headers={
        'Content-Security-Policy': f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'self'; img-src 'self' blob:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin',
        'X-Frame-Options': 'DENY', 'X-Content-Type-Options': 'nosniff',
    })


def notice(text, status=400):
    return page('操作未完成', f'<h1>操作未完成</h1><p role="alert">{escape(text)}</p><a href="/">返回首页</a>', status=status)


def success(title, text, link='/', action='返回首页'):
    return page(title, f'<h1>{escape(title)}</h1><p role="status">{escape(text)}</p><a class="primary" href="{escape(link)}">{escape(action)}</a>')


def form_error(message):
    return f'<p role="alert" class="form-error" tabindex="-1">{escape(message)}</p>' if message else ''


def password_field(name, label):
    current = name == 'current'
    autocomplete = 'current-password' if current else 'new-password'
    length = '' if current else ' minlength="12"'
    hint = ''
    described = ''
    if name == 'password':
        hint = '<small id="password-rule">12–128 个字符</small>'
        described = ' aria-describedby="password-rule"'
    elif name == 'confirm':
        described = ' aria-describedby="password-match"'
    feedback = '<small id="password-match" aria-live="polite"></small>' if name == 'confirm' else ''
    return f'''<div class="auth-secret"><div class="auth-label"><label for="auth-{name}">{label}</label>{hint}</div>
        <div class="auth-secret-input"><input id="auth-{name}" type="password" name="{name}" autocomplete="{autocomplete}"
        maxlength="128"{length}{described} required><button class="secret-toggle" type="button" hidden
        aria-controls="auth-{name}" aria-label="显示{label}" data-label="{label}">{icon('eye')}{icon('hide')}</button></div>{feedback}</div>'''


def new_password_fields():
    return password_field('password', '新密码') + password_field('confirm', '确认新密码')


def login(admin, config, *, error='', username='', return_to=''):
    title = '管理员登录' if admin else '会员登录'
    hint = '管理会员、套餐权益与收款记录。' if admin else '集中管理 11 个平台的账号与发布计划。'
    otp = ''
    if admin and config.totp:
        otp = '<label>动态口令<input name="otp" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]{6}" placeholder="验证器中的 6 位数字" required></label>'
    recover = '<a href="/recover">忘记密码？</a>' if not admin and config.smtp_host else ''
    help_text = ''
    if not admin:
        help_text = '还没有账号？<a href="/join">邀请注册</a>'
        if config.signup:
            help_text += '<a href="/register">邮箱注册</a>'
        help_text = f'<p class="help">{help_text}</p>'
    intro = form_error(error) if error else f'<p>{hint}</p>'
    destination = '<input type="hidden" name="return_to" value="/admin/plans">' if admin and return_to == '/admin/plans' else ''
    return page(title, f'''<h1>{title}</h1>{intro}
    <form method="post" action="{'/admin/login' if admin else '/login'}" class="sign-in">{destination}
    <div><label for="username">{'管理员账号' if admin else '会员账号或邮箱'}</label>
    <div class="field">{icon('user')}<input id="username" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="80" value="{escape(username[:80])}"
    placeholder="{'请输入管理员账号' if admin else '请输入账号或邮箱'}" required></div></div>
    <div><div class="line"><label for="password">密码</label>{recover}</div>
    <div class="field">{icon('lock')}<input id="password" name="password" type="password" autocomplete="current-password" maxlength="128" placeholder="请输入密码" required>
    <button type="button" hidden aria-label="显示密码" aria-controls="password" id="reveal">{icon('eye')}{icon('hide')}</button></div></div>{otp}
    <button type="submit">{'登录管理后台' if admin else '登录会员中心'}{icon('next')}</button></form>
    {help_text}''', cover='light' if admin else 'coast', admin=admin, status=400 if error else 200)


def join(*, error='', username='', label=''):
    return page('邀请注册', rf'''<h1>邀请注册</h1><p>使用管理员发给你的一次性邀请码创建账号。</p>
    <form class="auth-form" action="/join" method="post">{form_error(error)}
    <label>邀请码<input name="code" maxlength="64" required autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="粘贴邀请码"></label>
    <label>会员名称<input name="label" maxlength="48" required value="{escape(label[:48])}" placeholder="个人或团队名称"></label>
    <label>登录账号<input name="username" minlength="3" maxlength="80" autocomplete="username" autocapitalize="none"
      pattern="\s*[A-Za-z0-9][A-Za-z0-9._@+\-]{{2,79}}\s*" title="3–80 位，英文字母或数字开头，可含 . _ @ + -"
      spellcheck="false" required value="{escape(username[:80])}" placeholder="3–80 位，可使用邮箱"></label>
    {new_password_fields()}<button type="submit">注册会员</button></form>
    <p class="help">已有账号？<a href="/">会员登录</a></p>''', cover='lane', status=400 if error else 200)


def invitations(number, code, submission):
    once = f'<input type="hidden" name="submission" value="{escape(submission)}">'
    records = accounts.invitations(number)
    banner = ''
    if code:
        banner = f'''<aside role="status"><b>邀请码仅显示一次</b><code>{escape(code)}</code>
        将邀请码和本站的 /join 地址交付会员，勿公开分享。 <a href="/admin/invites">完成</a></aside>'''
    rows = []
    for item in records[:20]:
        action = ''
        if item['used_by']:
            state = '已使用 · ' + escape(item['used_by'])
        elif item['revoked'] or item['expires'] <= time.time():
            state = '已撤销' if item['revoked'] else '已过期'
        else:
            state = '待使用'
            action = f'''<form action="/admin/invites" method="post">{once}<input type="hidden" name="id" value="{item['id']}">
            <button name="action" value="revoke" class="subtle">撤销邀请</button></form>'''
        rows.append(f'''<div class="row"><div><b>邀请 #{item['id']}</b><small>有效至 {stamp(item['expires'])}</small></div>
        <span>{state}</span>{action}</div>''')
    return page('邀请码', f'''<div class="line"><h1>邀请码</h1>
        <form action="/admin/invites" method="post">{once}<button name="action" value="create">生成邀请码</button></form></div>
        <p>一个邀请码可注册一位会员，7 天内有效。无可用工作台时，会员会进入待分配队列。</p>
        {banner}<article class="ledger" data-glasswork aria-label="邀请记录">{''.join(rows) or '<p class="empty">本页暂无邀请记录。</p>'}</article>
        {pager(number, len(records) > 20)}''', wide=True, admin=True)


def mail_form(purpose, address=None, *, child=False, error='', email_value='', label=''):
    title = mail.PURPOSES[purpose]
    hint = {'register': '验证邮箱后创建会员账号。', 'recover': '请输入账号绑定的已验证邮箱。',
            'bind': '验证后可通过此邮箱找回密码。'}[purpose]
    mail_actions = ''
    if address is None:
        fields = f'''<label>邮箱地址<input name="email" type="email" autocomplete="email" inputmode="email" maxlength="80"
        autocapitalize="none" spellcheck="false" value="{escape(email_value[:80])}" required></label>
        <button name="step" value="send">发送验证码</button>'''
    else:
        hint = f'符合条件的邮箱 {escape(address)} 会收到一封验证邮件。验证码 15 分钟内有效。'
        email_field = f'<input type="hidden" name="email" value="{escape(address)}">'
        fields = email_field + '''<label>邮件验证码<input name="code" autocomplete="one-time-code" maxlength="40"
        autocapitalize="none" spellcheck="false" placeholder="粘贴邮件中的验证码" required></label>'''
        if purpose == 'register':
            fields += f'<label>会员名称<input name="label" maxlength="48" value="{escape(label[:48])}" required placeholder="个人或团队名称"></label>'
        fields += password_field('current', '当前密码') if purpose == 'bind' else new_password_fields()
        submit = {'register': '验证并注册', 'recover': '重置密码', 'bind': '绑定邮箱'}[purpose]
        fields += f'<button name="step" value="confirm">{submit}</button>'
        cooldown = ' data-wait="60"' if not error else ''
        mail_actions = f'''<div class="mail-actions"><form method="post" action="/{purpose}">{email_field}
            <button class="resend" name="step" value="send"{cooldown}>重新发送验证码</button></form><a href="/{purpose}">更换邮箱</a></div>'''
    back = '<a href="/account">返回账号安全</a>' if purpose == 'bind' else '<a href="/">返回会员登录</a>'
    body = f'''<h1>{title}</h1><p>{hint}</p><form class="auth-form" method="post" action="/{purpose}">
        {form_error(error)}{fields}</form>{mail_actions}<p class="help">{back}</p>'''
    if purpose == 'bind':
        return page('账号安全', f'<div class="account-bind" data-glasswork>{body}</div>', wide=True, child=child, status=400 if error else 200)
    return page(title, body, status=400 if error else 200)


def account(user, config, *, error='', return_to=''):
    first = user['temporary']
    admin = user['slot'] == accounts.ADMIN
    label, login = escape(user['label']), escape(user['login'])
    destination = '<input type="hidden" name="return_to" value="/admin/plans">' if first and admin and return_to == '/admin/plans' else ''
    form = f'''<form class="auth-form" method="post" action="/password">{destination}{form_error(error)}
        {'' if first else password_field('current', '当前密码')}{new_password_fields()}
        <small>保存后，其他设备需要重新登录。</small>
        <button type="submit">{'保存并进入' if first else '更新密码'}</button></form>'''
    status = 400 if error else 200
    if first:
        return page('设置新密码', f'''<h1>设置新密码</h1><p>为账号 {login} 设置日常登录密码。</p>{form}
            <div class="actions">{LOGOUT}</div>''', signed_in=True, cover='light' if admin else 'coast', status=status)
    details = f'<div><dt>登录账号</dt><dd>{login}</dd></div>'
    if not admin:
        plan = config.plans[billing.current_plan(user)]
        if user['parent_slot']:
            details += '<div><dt>身份</dt><dd>团队子账户</dd></div>'
        else:
            details += f'<div><dt>当前套餐</dt><dd><a href="/member">{escape(plan.name)}</a></dd></div>'
        if config.smtp_host:
            email = escape(user['email']) if user['email'] else '<a href="/bind">绑定邮箱</a>'
            details += f'<div><dt>找回密码邮箱</dt><dd>{email}</dd></div>'
    return page('账号安全', f'''<h1>账号安全</h1><div class="account-settings">
        <section data-glasswork><h2>{label}</h2><dl>{details}</dl></section><section data-glasswork><h2>修改密码</h2>{form}</section></div>''',
                wide=True, admin=admin, status=status, child=bool(user['parent_slot']))


def shell(title, body, brand, theme, admin, child):
    role = '平台管理员' if admin else '团队子账户' if child else '主账号'
    section = '管理后台' if admin else '会员服务'
    home = '/admin' if admin else '/workspace' if child else '/member'
    if admin:
        primary = [('/admin', '会员管理', 'users'), ('/admin/plans', '会员方案', 'layers'),
                   ('/admin/orders', '订单管理', 'order'), ('/admin/invites', '邀请码', 'ticket')]
    elif child:
        primary = [('/workspace', '工作台', 'grid')]
    else:
        primary = [('/member', '会员中心', 'card'), ('/workspace', '工作台', 'grid'),
                   ('/member/team', '团队成员', 'users'), ('/member/orders', '我的订单', 'order')]
    system = [('/admin/audit', '操作审计', 'audit')] if admin else []
    system.append(('/account', '账号安全', 'shield'))

    def links(items):
        return ''.join(f'<a href="{url}" title="{label}" aria-label="{label}"'
                       + (' aria-current="page"' if label == title else '')
                       + f'>{icon(symbol)}<span>{label}</span></a>' for url, label, symbol in items)

    return f'''<div class="console">
      <div class="rail" id="console-rail" data-glasswork>
        {brand}<nav class="console-nav" aria-label="{section}">
          <b>{'运营管理' if admin else '工作空间'}</b>{links(primary)}
          <b>系统</b>{links(system)}</nav>
      </div>
      <div class="desk">
        <header class="control-bar" data-glasswork>
          <button class="rail-switch" type="button" hidden aria-label="切换导航" aria-controls="console-rail">{icon('menu')}</button>
          <nav class="crumb" aria-label="当前位置"><a href="{home}">{section}</a><span>{escape(title)}</span></nav>
          {theme}<details class="profile-menu"><summary class="profile" aria-label="{role}菜单">
            <span aria-hidden="true">{'A' if admin else 'J'}</span><b>{role}</b>{icon('chevron')}</summary>
            <div class="profile-options" data-glasswork><a href="/account">{icon('shield')}账号安全</a>
              {LOGOUT}</div></details>
          <form method="post" action="/logout"><button aria-label="退出登录" title="退出登录">{icon('logout')}</button></form>
        </header>
        <main class="content" id="console-content">{body}</main>
      </div>
      <dialog id="nav-drawer" class="side-dialog" data-glasswork aria-label="{section}">
        <button type="button" class="dismiss" aria-label="关闭导航">{icon('close')}</button>
      </dialog>
    </div>'''


def metrics(items):
    cells = ''.join(f'<div data-glasswork><dt>{icon(symbol)}{name}</dt><dd>{value}</dd></div>' for symbol, name, value in items)
    return f'<dl class="metrics indicators">{cells}</dl>'


def membership(user, config, now=None):
    now = int(time.time()) if now is None else now
    plan = billing.current_plan(user, now)
    if plan == 'free':
        return escape(config.plans[plan].name), '长期有效' if not user['valid_until'] and not user['gift_until'] else '原权益已到期，数据保留'
    paid = user['valid_until'] > now
    end = stamp(user['valid_until'] if paid else user['gift_until'])
    term = ('付费至 ' if paid else '管理员开通至 ') + f'<time>{end}</time>'
    return escape(config.plans[plan].name), term


MEMBER_STATES = {'active': '正常', 'temporary': '待改密', 'disabled': '已停用', 'waiting': '待分配工作台'}
EXPIRIES = {'7': '7 天内到期', '30': '30 天内到期', 'expired': '已到期'}


def member_filters(params):
    return {key: value for key, value in (
        ('size', params.get('size') if params.get('size') in ('20', '50') else ''),
        ('q', params.get('q', '')[:80].strip()),
        ('status', params.get('status') if params.get('status') in MEMBER_STATES else ''),
        ('tier', params.get('tier') if params.get('tier') in plan_catalog.PLAN_CODES else ''),
        ('expiry', params.get('expiry') if params.get('expiry') in EXPIRIES else ''),
    ) if value}


def directory_url(filters, number, *, edit=False, receipt=None):
    params = dict(filters)
    if number:
        params['page'] = number
    if receipt:
        params['receipt'] = receipt
    return ('/admin/members' if edit else '/admin') + ('?' + urlencode(params) if params else '')


def options(choices, selected):
    return ''.join(f'<option value="{escape(value)}"{" selected" if selected == value else ""}>{escape(label)}</option>'
                   for value, label in choices.items())


def grant_form(user, config, pool, now, target, fields, submitted):
    reason = accounts.grant_blocker(user, pool, user['pending'], now)
    if reason:
        return f'<p class="grant-block"><b>开通套餐</b> {escape(reason)}</p>'
    active = user['gift_until'] > now
    plans = {code: f'{tier.name} · {tier.seats} 个子账户' for code, tier in config.plans.items() if code != 'free'}
    if active:
        plans['free'] = '取消开通，恢复免费档'
    current = user['gift_plan'] if active else ''
    selected = submitted.get('plan', current)
    durations = {str(d): f'{d} 天' for d in accounts.GRANT_DAYS}
    action = '续期或切换套餐' if active else '开通套餐'
    hint = ('从原到期日顺延，切换套餐立即生效。' if active else '从现在起生效。') + '不生成订单，不计入实收。'
    return f'''<form method="post" class="grant" action="{target}" data-until="{user['gift_until']}"
        data-current="{escape(current)}" data-member="{escape(user['label'])}">{fields}
        <input type="hidden" name="previous" value="{escape(accounts.grant_version(user))}">
        <label>会员套餐<select name="plan">{options(plans, selected)}</select></label>
        <label>开通时长<select name="days">{options(durations, submitted.get('days', '30'))}</select></label>
        <label>管理员密码<input type="password" name="current" autocomplete="current-password" maxlength="128" required></label>
        <button name="action" value="grant">{action}</button>
        <small class="grant-preview" aria-live="polite">{hint}</small></form>'''


def member_row(user, config, pool, now, target, submission, result):
    name = escape(user['label'])
    account = escape(user['login'])
    member = escape(user['slot'])
    state = ('待改密' if user['temporary'] else '正常') if user['active'] else '已停用'
    status_class = 'active' if state == '正常' else 'disabled' if not user['active'] else ''
    allocation = '<small>待分配工作台</small>' if user['workspace'] not in pool else ''
    toggle = ('disable', '暂停会员') if user['active'] else ('enable', '恢复会员')
    plan, term = membership(user, config, now)
    fields = f'{submission}<input type="hidden" name="member" value="{member}">'
    expanded = result.get('member') == user['slot'] and bool(result.get('error'))
    submitted = result if expanded and result.get('error') else {}
    grant = grant_form(user, config, pool, now, target, fields, submitted)
    seats = config.plans[billing.current_plan(user, now)].seats
    until = max(user['valid_until'], user['gift_until'])
    end = stamp(until).split()[0] if until > now else '已到期' if until else '长期有效'
    workspace = escape(user['workspace']) if not allocation else '待分配'
    return f'''<details class="member-row" data-drawer="管理会员"{" open" if expanded else ""}>
      <summary class="member-summary">
      <span class="person"><i aria-hidden="true">{escape(user['label'][:1])}</i><span><b>{name}</b><small>{account}</small></span></span>
      <span class="member-plan">{plan}</span>
      <span class="term">{end}</span>
      <span class="seats"><span>子账户 </span>{min(user['team_active'], seats)} / {seats}</span>
      <span class="workspace">{workspace}</span>
      <span class="member-status"><span class="status {status_class}">{state}</span></span>
      <span class="manage-hint">管理 {icon('chevron')}</span></summary>
      <div class="expanded"><h3>{name}</h3><p>{account}</p>
      <p class="current-tier">{plan} · {term}</p>
      <dl class="member-facts"><div><dt>会员编号</dt><dd>{member}</dd></div>
      <div><dt>验证邮箱</dt><dd>{escape(user['email'] or '未绑定')}</dd></div>
      <div><dt>工作台</dt><dd>{escape(user['workspace'] or '待分配')}</dd></div>
      <div><dt>子账户 · 启用 / 名额</dt><dd>{user['team_active']} / {config.plans[billing.current_plan(user, now)].seats}
      <small>共 {user['team_total']} 人</small></dd></div></dl>
      {grant}
      <form method="post" class="actions" data-member="{name}" action="{target}">{fields}
      <button class="subtle" name="action" value="reset">重置密码</button>
      <button class="subtle" name="action" value="{toggle[0]}">{toggle[1]}</button></form>
      </div></details>'''


def directory_banner(result, label, url):
    if not result:
        return ''
    if result.get('error'):
        return f'<aside id="result" role="alert">{escape(result["error"])}</aside>'
    if result.get('issued'):
        _, password = result['issued']
        return f'''<aside id="result" role="status"><strong>{escape(label)} · 临时密码（仅显示一次）</strong>
        <code>{escape(password)}</code>请通过安全渠道交付。会员首次登录后必须修改密码。 <a href="{url}">完成</a></aside>'''
    message = {'enable': '会员已恢复。', 'disable': '会员已暂停。', 'grant': '会员套餐已更新，额度按最新套餐生效。'}
    return f'<aside id="result" role="status">{message[result["action"]]} <a href="{url}">完成</a></aside>'


def directory_toolbar(filters, config, size):
    tiers = {code: tier.name for code, tier in config.plans.items()}
    selects = ''.join(f'''<label><span>{title}</span><select name="{key}">
        <option value="">{title}</option>{options(choices, filters.get(key))}</select></label>'''
        for key, title, choices in [('status', '全部状态', MEMBER_STATES), ('tier', '全部套餐', tiers),
                                    ('expiry', '到期时间', EXPIRIES)])
    return f'''<form method="get" action="/admin" class="search" role="search">
    <input type="hidden" name="size" value="{size}">
    <label class="directory-query">{icon('magnify')}<input type="search" name="q" aria-label="搜索会员名称、账号、邮箱或编号"
        placeholder="会员名称或账号" maxlength="80" value="{escape(filters.get('q', ''))}"></label>
    {selects}<button>搜索</button><a class="clear-filter" href="/admin?size={size}">重置</a></form>'''


def create_member(target, submission, result):
    retry = result.get('action') == 'create' and result.get('error')
    return f'''<details class="add" data-drawer="新增会员"{" open" if retry else ""}>
    <summary class="primary">{icon('plus')}新增会员</summary>
    <form method="post" class="create" action="{target}">{submission}
    <label>会员名称<input name="label" maxlength="48" placeholder="例如，北岸工作室" value="{escape(result.get('label',''))}" required></label>
    <label>登录账号<input name="username" placeholder="邮箱或英文账号" minlength="3" maxlength="80" autocomplete="off"
        value="{escape(result.get('username',''))}" required></label>
    <small>新会员首次登录须改密，分配工作台后可开通套餐。</small>
    <button name="action" value="create">创建并生成临时密码</button></form></details>'''


def member_pager(filters, number, total, size):
    last = max(0, (total - 1) // size)
    def button(index, label, direction):
        content = icon('chevron')
        if index < 0 or index > last:
            return f'<span aria-disabled="true" class="{direction}">{content}</span>'
        return f'<a href="{escape(directory_url(filters, index))}" class="{direction}" aria-label="{label}">{content}</a>'
    other = ''.join(f'<input type="hidden" name="{key}" value="{escape(value)}">'
                    for key, value in filters.items() if key != 'size')
    sizes = options({str(n):f'{n} 条/页' for n in (10, 20, 50)}, str(size))
    return f'''<nav class="member-pager" aria-label="会员分页"><span>共 {total} 条</span>
      <form method="get" action="/admin">{other}<label><select name="size" aria-label="每页条数">{sizes}</select></label>
      <noscript><button>切换</button></noscript></form>
      {button(min(number - 1, last), '上一页', 'previous')}<b aria-current="page">{number + 1}</b>
      {button(number + 1, '下一页', 'next-page')}</nav>'''


def console(pool, config, filters, number, submission, result=None):
    result = result or {}
    issued = result.get('issued')
    stats = billing.operations()  # Expire old transfer orders before deciding which rows can be granted.
    size = int(filters.get('size', 10))
    summary, matches, label = accounts.member_index(pool, filters.get('q', ''), number, issued[0] if issued else None,
        status=filters.get('status'), tier=filters.get('tier'), expiry=filters.get('expiry'), size=size)
    target = escape(directory_url(filters, number, edit=True))
    hidden = f'<input type="hidden" name="submission" value="{escape(submission)}">'
    banner = directory_banner(result, label, escape(directory_url(filters, number)))
    toolbar = directory_toolbar(filters, config, size)
    assigned = summary['assigned']
    figures = metrics([('users', '全部会员', summary['total']), ('crown', '有效付费会员', summary['paid']),
                       ('order', '待付款订单', stats['pending']), ('coins', '累计实收', money(stats['net']))])
    mode = {'off': '收款未开启', 'transfer': '转账核销', 'stripe': 'Stripe 测试' if '_test_' in config.stripe_key else 'Stripe 正式'}[config.payment]
    now = int(time.time())
    rows = ''.join(member_row(o, config, pool, now, target, hidden, result) for o in matches)
    heading = '''<div class="member-row table-head"><b>会员信息</b><b>套餐</b><b>到期时间</b>
        <b>子账户</b><b>工作台</b><b>账号状态</b><b>操作</b></div>'''
    if not rows:
        if number or filters.keys() - {'size'}:
            message = '没有匹配的会员' if not number else '本页没有会员'
            action = '<a href="/admin">查看全部会员</a>'
        else:
            message = '还没有会员'
            action = '点击「新增会员」创建账号，或<a href="/admin/invites">生成邀请码</a>让会员自行注册。'
        rows = f'<div class="directory-empty">{icon("users")}<h2>{message}</h2><p>{action}</p></div>'
    links = member_pager(filters, number, summary['filtered'], size)
    return page('会员管理', f'''<div class="directory-head"><div><h1>会员管理</h1>
      <p>工作台已分配 <strong>{assigned} / {len(pool)}</strong></p></div>
      {create_member(target, hidden, result)}</div>
    {figures}{banner}<section class="directory" aria-label="会员目录" data-glasswork>{toolbar}
    <article class="ledger members">{heading}{rows}</article>{links}</section>
    <p class="site-state">{'开放注册' if config.signup else '邀请注册'} · {mode} · {'管理员动态口令已启用' if config.totp else '管理员动态口令未启用'} · 累计实收已扣除退款</p>
    <dialog id="member-drawer" class="side-dialog" data-glasswork aria-labelledby="drawer-title">
      <div class="line"><h2 id="drawer-title"></h2><button type="button" class="dismiss" aria-label="关闭">{icon('close')}</button></div>
      <div class="drawer-body"></div></dialog>
    <dialog data-glasswork class="confirm-action" aria-labelledby="confirm-title" aria-describedby="confirm-copy">
    <h2 id="confirm-title"></h2><p id="confirm-copy"></p>
    <form method="dialog" class="actions"><button class="subtle" value="cancel" autofocus>取消</button>
    <button value="ok">确认</button></form></dialog>''', wide=True, admin=True)


def plan_editor(code, plan, values, error):
    # The editable display values may come from a rejected submission. Titles, summaries
    # and hidden version identifiers always come from the catalog being edited.
    name = escape(plan.name)
    current_price = f'{plan.cents // 100}.{plan.cents % 100:02d}'
    price = escape(values.get('price', current_price)) if code != 'free' else '0.00'
    price_attr = (f'min="{plan_catalog.MIN_PAID_CENTS // 100}" max="{plan_catalog.MAX_PAID_CENTS / 100:.2f}"'
                  if code != 'free' else 'readonly')
    quotas = [('accounts', '平台账号（个）'), ('seats', '子账户名额（人）'), ('gib', '存储空间（GiB）'), ('ai', '每月 AI 调用（次）')]
    quota_inputs = ''.join(f'''<label>{label}<input type="number" name="{key}" inputmode="numeric"
        min="0" max="{plan_catalog.SEATS_MAX if key == 'seats' else plan_catalog.QUOTA_MAX}" step="1"
        {'readonly' if key == 'seats' and code == 'free' else ''} value="{escape(values.get(key, str(getattr(plan, key))))}" required></label>'''
                          for key, label in quotas)
    return f'''<details class="plan-editor" data-glasswork id="edit-{code}"{' open' if error else ''}>
        <summary><span class="editor-name">{name}</span><span class="editor-price">{money(plan.cents).removesuffix('.00')}
        <small>{' / 30 天' if plan.cents else ' / 长期'}</small></span>
        <span class="editor-limits"><span>{plan.accounts:,} 个平台账号</span><span>{plan.seats} 个子账户</span><span>{plan.gib:,} GiB 存储</span>
        <span>每月 {plan.ai:,} 次 AI 调用</span></span><span class="editor-action">编辑 {icon('chevron')}</span></summary>
        <form class="editor-form" aria-label="编辑{name}" action="/admin/plans" method="post">
        <input type="hidden" name="code" value="{code}"><input type="hidden" name="revision" value="{plan.revision}">
        {form_error(error)}<div class="editor-basics">
        <label>方案名称<input name="name" maxlength="{plan_catalog.NAME_MAX}" value="{escape(values.get('name', plan.name))}" required></label>
        <label>{'价格（元 / 30 天）' if code != 'free' else '免费档价格（元，固定）'}
        <input type="number" inputmode="decimal" name="price" step="0.01" {price_attr} value="{price}" required></label></div>
        <div class="editor-quotas">{quota_inputs}</div>
        <div class="editor-save"><label>管理员密码<input type="password" name="current" maxlength="128"
        autocomplete="current-password" required></label><button type="submit">保存方案</button></div>
        </form></details>'''


def plan_settings(config, *, saved=False, error='', submitted=None, status=None):
    title = '会员方案'
    intro = f'<h1>{title}</h1><p>价格用于新订单，额度对同档会员即时生效。调低子账户名额后，优先保留先创建且已启用的成员。</p>'
    submitted = submitted or {}
    code = submitted.get('code')
    # A stale POST must never be retried with an automatically refreshed revision.
    if status == 409 or (code in config.plans and str(config.plans[code].revision) != submitted.get('revision')):
        return page(title, intro + form_error(error or '此方案已被其他管理员更新。')
                    + '<a class="primary" href="/admin/plans">重新加载会员方案</a>',
                    wide=True, admin=True, status=409)
    notice = '<aside role="status">会员方案已保存。</aside>' if saved else ''
    if error and code not in config.plans:
        notice = form_error(error)
    editors = ''.join(plan_editor(key, plan, submitted if key == code else {}, error if key == code else '')
                      for key, plan in config.plans.items())
    return page(title, intro + notice + f'<div class="plan-editors">{editors}</div>',
                wide=True, admin=True, status=status or (400 if error else 200))


def plans(config, user, pending, now):
    active = billing.current_plan(user, now)
    version = billing.subscription_version(user, now)
    items = []
    for key, plan in config.plans.items():
        action = ''
        if key != 'free' and config.payment != 'off' and not pending and active in ('free', key):
            action = f'''<form method="post" action="/member/orders"><input type="hidden" name="nonce" value="{token_hex(16)}">
            <input type="hidden" name="expected_revision" value="{plan.revision}">
            <input type="hidden" name="expected_cents" value="{plan.cents}">
            <input type="hidden" name="expected_subscription" value="{version}">
            <button name="plan" value="{key}">{'续费' if key == active else '订购'} 30 天</button></form>'''
        price = money(plan.cents).removesuffix('.00')
        selected = '<span class="current">当前套餐</span>' if key == active else ''
        included = ((f'{plan.accounts:,}', '平台账号', '个'), (str(plan.seats), '子账户', '人'), (f'{plan.gib:,}', '存储', ' GiB'),
                    (f'{plan.ai:,}', '每月 AI', '次'))
        quotas = ''.join(f'<div><dt>{label}</dt><dd>{amount}<small>{unit}</small></dd></div>'
                         for amount, label, unit in included)
        items.append(f'''<li data-glasswork><div class="plan-identity"><b>{escape(plan.name)}</b>{selected}</div>
            <dl class="plan-quotas">{quotas}</dl><div class="plan-rate"><strong>{price}</strong>
            <small>{' / 30 天' if plan.cents else ' / 长期'}</small></div>{action}</li>''')
    return '<ul class="plan-menu">' + ''.join(items) + '</ul>'


def welcome(config):
    tiers = tuple(config.plans.values())
    headings = ''.join(f'<th scope="col">{escape(plan.name)}</th>' for plan in tiers)
    def comparison(label, values):
        cells = ''.join(f'<td>{value}</td>' for value in values)
        return f'<tr><th scope="row">{label}</th>{cells}</tr>'
    rows = [
        comparison('价格', (money(p.cents).removesuffix('.00') for p in tiers)),
        comparison('有效期', ('30 天' if p.cents else '长期' for p in tiers)),
        comparison('平台账号', (f'{p.accounts:,} 个' for p in tiers)),
        comparison('子账户', (f'{p.seats} 人' for p in tiers)),
        comparison('存储空间', (f'{p.gib:,} GiB' for p in tiers)),
        comparison('每月 AI 调用', (f'{p.ai:,} 次' for p in tiers)),
    ]
    create = '<a class="primary" href="/register">免费注册会员</a>' if config.signup else '<a class="primary" href="/join">使用邀请码注册</a>'
    return page('会员方案', f'''<h1>会员方案</h1><p>比较团队名额、平台账号、存储和 AI 用量。</p>
    <table class="plan-table" aria-label="会员套餐对比"><thead><tr><th scope="col">权益</th>{headings}</tr></thead>
    <tbody>{''.join(rows)}</tbody></table><div class="actions join">{create}</div>
    <p class="note">付费套餐按 30 天预付，到期后回到{escape(config.plans['free'].name)}。AI 模型密钥需自备。</p>''', cover='train')


def payment_prompt(order):
    oid = escape(order['id'])
    if order['channel'] == 'transfer':
        return f'''<aside><b>待转账 · {money(order['cents'])}</b><p class="instructions">{escape(order['instructions'])}</p>
        请在 {stamp(order['created'] + 86400)} 前转账，备注订单号：<code>{oid}</code>
        <small>已付款请勿重复转账或关闭订单。管理员核对银行流水后开通。</small>
        <form method="post" class="actions" action="/member/transfer"><input type="hidden" name="order" value="{oid}">
        <button class="subtle" name="action" value="cancel">未转账，关闭此订单</button></form></aside>'''
    if order['checkout_url']:
        action = f'<a class="primary" href="{escape(order["checkout_url"])}" rel="noreferrer">前往 Stripe 收银台 ↗</a>'
    else:
        action = f'''<form method="post" action="/member/orders"><input type="hidden" name="retry_order" value="{oid}">
        <button name="plan" value="{escape(order['plan'])}">重试打开收银台</button></form>'''
    test = '测试模式 · ' if order['channel'] == 'stripe_test' else ''
    return f'''<aside class="line"><div><b>{test}待支付 · {money(order['cents'])}</b><code>{oid}</code>
    <small>已付款请等待支付确认，勿重复提交。<a href="/member">刷新状态</a></small></div>{action}</aside>'''


def subscription(snapshot, usage, assigned):
    user, config, now = snapshot.user, snapshot.config, snapshot.now
    pending, limits = snapshot.pending, snapshot.limits
    plan, term = membership(user, config, now)
    paid, granted = user['valid_until'] > now, user['gift_until'] > now
    remaining = (user['valid_until'] if paid else user['gift_until']) - now
    reminder = ''
    if 0 < remaining <= 7 * 86400:
        left = f'剩余 {(remaining + 86399) // 86400} 天' if remaining >= 86400 else '不足 24 小时'
        reminder = f'<small class="quota-alert">即将到期 · {left}</small>'
    quotas = [('user', '平台账号', usage['accounts'] if usage else None, limits['accounts']),
              ('storage', '已用存储 · GiB', usage['bytes'] / 1024**3 if usage else None, limits['storage'] // 1024**3),
              ('spark', '本月 AI 调用', limits['used'], limits['ai'])]
    figures = [f'<div><dt>{icon("card")}当前套餐</dt><dd>{plan}</dd><small>{term}</small>{reminder}</div>']
    for symbol, label, used, limit in quotas:
        heading = f'<dt>{icon(symbol)}{label}</dt>'
        if used is None:
            figures.append(f'<div>{heading}<dd>—</dd><small>{"等待同步" if assigned else "工作台待分配"}</small></div>')
            continue
        if isinstance(used, float):
            count = '&lt; 0.01' if 0 < used < 0.01 else f'{used:,.2f}'.rstrip('0').rstrip('.')
        else:
            count = f'{used:,}'
        meter = (f'<meter min="0" max="{limit}" value="{min(used, limit)}" aria-hidden="true"></meter>'
                 if limit > 0 else '')
        state = '超过额度' if used > limit else '已达额度' if used == limit else ''
        if not state and used >= limit * 0.8:
            state = f'已用 {int(used * 100 / limit)}% · 接近上限'
        figures.append(f'<div>{heading}<dd>{count}<span> / {limit:,}</span></dd>{meter}'
                       + (f'<small class="quota-alert">{state}</small>' if state else '') + '</div>')
    payment = ''
    if pending:
        if config.payment != pending['channel'].removesuffix('_test'):
            payment = '<aside>存在待付款订单，但此收款方式已暂停。请联系管理员核实，勿重复付款。</aside>'
        else:
            payment = payment_prompt(pending)
    explanation = f'按 30 天预付，手动续费后顺延。到期后回到{escape(config.plans["free"].name)}。'
    if not assigned:
        explanation = '工作台正在等待分配，开通前无需付款。你可以先查看套餐，或在「账号安全」管理登录信息。'
    elif granted:
        explanation = '当前套餐由管理员开通，续期请联系管理员。'
        if config.payment != 'off':
            explanation += '到期后也可自行订购。'
    elif config.payment == 'off':
        explanation = '自助购买尚未开放，请联系管理员。'
    elif paid and not pending:
        explanation = f'到期前续费同档套餐，期限顺延 30 天至 {stamp(user["valid_until"] + billing.TERM)}。不会自动扣款。'
    if config.payment == 'stripe' and '_test_' in config.stripe_key:
        explanation += ' Stripe 测试环境，不发生真实扣款。'
    action = f'<a class="primary" href="/workspace">进入工作台{icon("next")}</a>' if assigned else '<span class="status">等待分配工作台</span>'
    prompt = '<aside>工作台暂时不可用，使用量未能同步。请稍后重试或联系管理员。</aside>' if assigned and not usage else ''
    blocked = pending or not assigned or granted
    seats = config.plans[billing.current_plan(user, now)].seats
    active = snapshot.team_active
    capacity = f'{min(active, seats)}<span> / {seats}</span>' if seats else '—'
    team_hint = f'{active - seats} 人等待名额' if active > seats else ('管理成员' if seats else '查看团队')
    figures.insert(1, f'''<div><dt>{icon("users")}子账户</dt><dd>{capacity}</dd>
        <small><a href="/member/team">{team_hint}{icon("next")}</a></small></div>''')
    return page('会员中心', f'''<div class="line greeting"><div><h1>你好，{escape(user['label'])}</h1>
    <p>{escape(user['login'])} · 主账号</p></div>{action}</div>
    <dl class="metrics usage-strip" data-glasswork>{''.join(figures)}</dl>{prompt}{payment}
    <h2 id="plans">会员方案</h2><p>{explanation}</p>{plans(config, user, blocked, now)}
    <p class="note">AI 每月 1 日按北京时间重置，按发起调用计次，模型费用另由供应商收取。超额后限制新增账号、文件上传或 AI 调用，不删除旧数据。</p>''', wide=True)


def pager(number, more, query=''):
    if not number and not more:
        return ''
    extra = '&amp;q=' + quote(query) if query else ''
    previous = f'<a href="?page={number - 1}{extra}">上一页</a>' if number else ''
    following = f'<a href="?page={number + 1}{extra}">下一页</a>' if more else ''
    return f'<div class="actions pager" role="navigation" aria-label="分页">{previous}<small>第 {number + 1} 页</small>{following}</div>'


def _transfer_form(order):
    action, label = {'paid': ('refund', '登记全额退款'), 'pending': ('settle', '核实到账'),
                     'expired': ('reconcile', '补录到账')}[order['status']]
    notice = '仅登记已在银行完成的交易，请先核对金额和流水。'
    extra = ''
    if action == 'reconcile':
        start = datetime.fromtimestamp(order['created'], billing.CST)
        end = datetime.fromtimestamp(order['created'] + 86400, billing.CST)
        notice = '仅补录付款期限内已到账的银行转账。请核对该会员的其他订单，确认后从开通日或当前到期日顺延 30 天。'
        extra = f'''<label>到账时间（北京时间）<input name="received_at" type="datetime-local" step="1"
            min="{start:%Y-%m-%dT%H:%M:%S}" max="{end:%Y-%m-%dT%H:%M:%S}" required></label>
            <label>补录原因与核对备注<input name="note" maxlength="200" required></label>'''
    return f'''<details><summary>{label}</summary><p>{notice}</p>
        <form method="post" action="/admin/transfer"><input type="hidden" name="order" value="{escape(order['id'])}">
        <label>{'退款' if action == 'refund' else '收款'}流水号<input name="reference" minlength="6" maxlength="80" required></label>
        <label>核对金额（分）<input name="amount" inputmode="numeric" required></label>{extra}{CURRENT}
        <button name="action" value="{action}">确认{label}</button></form></details>'''


def order_list(user, config, number, query=''):
    admin = user['slot'] == accounts.ADMIN
    title = '订单管理' if admin else '我的订单'
    orders = billing.orders_for(user['slot'], number, query)
    clear = '<a class="clear-filter" href="/admin/orders">清除筛选</a>' if query else ''
    search = f'''<form method="get" class="search filter" role="search">{icon('magnify')}<input type="search" name="q" maxlength="80"
        aria-label="查找订单" placeholder="订单号、流水号或会员账号" value="{escape(query)}"><button class="subtle">搜索</button>{clear}</form>''' if admin else ''
    rows = []
    for order in orders[:20]:
        status = {'pending': '待付款', 'paid': '已支付', 'cancelled': '已关闭', 'expired': '已过期', 'refunded': '已退款'}[order['status']]
        method = {'transfer': '转账', 'stripe': 'Stripe', 'stripe_test': 'Stripe 测试'}[order['channel']]
        action = ''
        if not admin and order['status'] == 'pending':
            action = '<a href="/member">继续付款 →</a>'
        if (admin and order['channel'] == config.payment == 'transfer'
                and order['status'] in ('pending', 'paid', 'expired')):
            action = _transfer_form(order)
        if (admin and config.payment == 'stripe' and order['channel'] in ('stripe', 'stripe_test')
                and order['status'] == 'pending' and order['checkout']):
            action = f'''<details><summary>重查 Stripe</summary>
            <p>向 Stripe 核对支付结果。已付订单将开通套餐，已过期订单将关闭，不会再次扣款。</p>
            <form method="post" action="/admin/stripe"><input type="hidden" name="order" value="{escape(order['id'])}">
            {CURRENT}<button type="submit">重查支付状态</button></form></details>'''
        ref = ''
        if admin and order['reference']:
            ref = '<small>流水 · ' + escape(order['reference']) + '</small>'
            if order['refund_ref']:
                ref += '<small>退款 · ' + escape(order['refund_ref']) + '</small>'
        deduction = f'<small>已退 {money(order["refunded"])}</small>' if order['refunded'] else ''
        state_class = {'paid': 'active', 'pending': 'pending'}.get(order['status'], 'inactive')
        rows.append(f'''<div class="row order-row"><div><b>{escape(order['plan_name'])}{' · ' + escape(order['login']) if admin else ''}</b>
        <small>{stamp(order['created'])} · {method}</small><small>订单号 {escape(order['id'])}</small>{ref}</div>
        <div class="order-total"><b>{money(order['cents'])}</b>{deduction}</div>
        <div><span class="status {state_class}">{status}</span></div>{action}</div>''')
    empty = '本页暂无订单。' if number else '暂无订单。'
    if query:
        empty = '没有匹配的订单，请更换订单号、流水号或会员账号。'
    elif not admin:
        empty += ' <a href="/member">查看会员方案</a>'
    return page(title, f'<h1>{title}</h1><p>每笔订单对应 30 天服务，以下时间均为北京时间。</p>{search}'
                + '<article class="ledger" data-glasswork aria-label="订单记录">'
                + (''.join(rows) or f'<p class="empty">{empty}</p>') + '</article>' + pager(number, len(orders) > 20, query),
                wide=True, admin=admin)


def audit_log(number):
    entries = billing.operations(number)
    rows = ''.join(f'''<div class="row"><div><b>{escape(r['action'])}</b><small>{escape(r['detail'])}</small></div>
        <div>{escape(r['actor'])} → {escape(r['target'])}</div><small>{stamp(r['created'])}</small></div>''' for r in entries[:40])
    return page('操作审计', '<h1>操作审计</h1><p>会员、工作台、套餐与收款记录按北京时间从新到旧排列。</p>'
                + '<article class="ledger" data-glasswork aria-label="操作记录">' + (rows or '<p class="empty">本页暂无操作记录。</p>')
                + '</article>' + pager(number, len(entries) > 40), wide=True, admin=True)
