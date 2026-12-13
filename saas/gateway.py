"""One origin. Member identity and role come exclusively from the server session.

No Docker API, customer data volume or workbench runtime is available to this process.
"""
from __future__ import annotations

import hmac
import os
import re
from base64 import b64encode
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import anyio
import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

from . import (
    accounts,
    admin_forms,
    billing,
    database,
    mail,
    pages,
    plan_catalog,
    stripe,
    team,
    team_pages,
)
from .settings import EMAIL, Settings

ROOT = Path(__file__).resolve().parent
SAFE = {'GET', 'HEAD'}
METHODS = [*SAFE, 'POST', 'PUT', 'DELETE', 'PATCH']
LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'


def site_for(public: str, workspaces: str):
    public = public.strip().lower().rstrip('/')
    if public:
        if not re.fullmatch(rf'https://{LABEL}(?:\.{LABEL})+(?::[1-9][0-9]{{0,4}})?', public):
            raise ValueError('JHUB_PUBLIC_ORIGIN 应为完整的 HTTPS 站点地址，不含子路径')
        if urlsplit(public).port == 443:
            public = public[:-4]
    origin = public or 'http://localhost:18080'
    pool = []
    for raw in workspaces.split(','):
        name = raw.strip()
        if not re.fullmatch(LABEL, name) or name in pool or name in {'gateway', 'mysql', 'flyway', 'db-init', 'localhost', accounts.ADMIN}:
            raise ValueError('JHUB_WORKSPACES 必须为不重复的内部服务名，用逗号分隔')
        pool.append(name)
    return origin, tuple(pool)


@asynccontextmanager
async def lifespan(application):
    state = application.state
    state.origin, state.pool = site_for(os.getenv('JHUB_PUBLIC_ORIGIN', ''), os.environ['JHUB_WORKSPACES'])
    state.host = urlsplit(state.origin).netloc
    state.secure = state.origin.startswith('https:')
    state.config = Settings.load(state.secure)
    accounts.initialize()
    accounts.sync_security(state.config)
    accounts.provision(state.pool)
    # Raw transport, not a shared cookie jar. No redirects or environment proxy.
    async with httpx.AsyncHTTPTransport(trust_env=False) as transport:
        application.state.transport = transport
        async with anyio.create_task_group() as tasks:
            if state.config.payment == 'stripe':
                tasks.start_soon(stripe.reconcile_loop, state.config)
            try:
                yield
            finally:
                tasks.cancel_scope.cancel()


def session_response(token: str, cookie: str, secure: bool, path='/'):
    response = RedirectResponse(path, status_code=303, headers={'Cache-Control': 'no-store'})
    if token:
        response.set_cookie(cookie, token, max_age=accounts.TTL, httponly=True, secure=secure, samesite='strict')
    else:
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite='strict')
    return response


async def read_form(request, *, grants=False):
    if request.headers.get('content-type', '').split(';')[0] != 'application/x-www-form-urlencoded':
        raise accounts.Denied('表单格式不正确。')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > (256 * 1024 if grants else 8192):
            raise accounts.Denied('表单超出长度限制。')
        body.extend(chunk)
    try:
        values = parse_qs(body.decode('ascii'), max_num_fields=3000 if grants else 12, errors='strict')
    except ValueError:
        raise accounts.Denied('表单格式不正确。') from None
    form = {key: vals[0] for key, vals in values.items()}
    if grants:
        form['account'] = values.get('account', [])
    return form


def workspace_key(slot):
    # Never follow a symlink supplied by another container into gateway secrets.
    path = Path('/run/jhub') / slot / 'access-password'
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as file:
        key = file.read(256).strip()
    if not 16 <= len(key) < 255:
        raise ValueError('workspace key not ready')
    return key


def internal_policy(config, slot, operation, proof):
    with accounts.database() as db:
        row = db.execute('SELECT slot,binding FROM owners WHERE workspace=%s', (slot,)).fetchone()
    if not row:
        return Response(status_code=403)
    try:
        message = (row['binding'] + ':' + operation).encode()
        expected = hmac.digest(workspace_key(slot), message, 'sha256').hex()
        if not hmac.compare_digest(expected.encode(), proof.encode()):
            return Response(status_code=403)
        return JSONResponse(billing.limits(config.with_current_plans(), row['slot'], operation == 'ai'))
    except accounts.Denied as exc:
        return JSONResponse({'detail': str(exc)}, status_code=429 if '额度' in str(exc) else 403)
    except (ValueError, OSError):
        return Response(status_code=503)


def service_headers(slot, binding):
    return {'host': '127.0.0.1:8000', 'accept-encoding': 'identity', 'x-jhub-binding': binding,
            'x-creatorhub-actor': 'workspace:' + slot,
            'authorization': 'Basic ' + b64encode(b'admin:' + workspace_key(slot)).decode('ascii')}


async def workspace_usage(user):
    slot = user['workspace']
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
            response = await client.get(f'http://{slot}:8000/_internal/usage',
                                        headers=service_headers(slot, user['binding']))
            response.raise_for_status()
            info = response.json()
            if all(type(info[k]) is int and info[k] >= 0 for k in ('bytes', 'accounts')):
                return info
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError):
        pass  # Subscription and renewal stay available when a workspace is offline.
    return None


async def payment_event(request, config):
    if config.payment != 'stripe' or len(request.headers.getlist('stripe-signature')) != 1:
        return Response(status_code=400)
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 256 * 1024:
            return Response(status_code=413)
        payload.extend(chunk)
    try:
        await run_in_threadpool(stripe.webhook, config, bytes(payload), request.headers['stripe-signature'])
    except accounts.Denied:
        return Response(status_code=400)
    except stripe.Retry:
        return Response(status_code=503)
    return Response(status_code=200)


async def mail_flow(request, token, user, purpose):
    state = request.app.state
    config = state.config
    member = user['slot'] if user else None
    if (not config.smtp_host or (purpose == 'register' and not config.signup)
            or (purpose != 'bind' and user)
            or (purpose == 'bind' and (member == accounts.ADMIN or not user or user['temporary'] or user['email']))):
        return pages.notice('此功能未开放，或请先退出已登录的账号。', 403)

    def render(address=None, **kwargs):
        return pages.mail_form(purpose, address, child=bool(user and user['parent_slot']), **kwargs)

    if request.method in SAFE:
        return render()
    if request.method != 'POST':
        return Response(status_code=405)
    try:
        form = await read_form(request)
    except accounts.Denied as exc:
        return render(error=str(exc))
    address = form.get('email', '').strip().lower()
    if not EMAIL.fullmatch(address) or len(address) > 80:
        return render(email_value=address, error='请输入有效的邮箱地址（最多 80 位）。')
    if form.get('step') == 'send':
        response = render(address)
        response.background = BackgroundTask(mail.send_code, config, state.origin, member, token, purpose, address)
        return response
    if form.get('step') != 'confirm':
        return render(email_value=address, error='请重新申请验证码。')
    try:
        await run_in_threadpool(mail.confirm, state.pool, member, token, purpose, form)
    except accounts.Denied as exc:
        return render(address, error=str(exc), label=form.get('label', ''))
    if purpose == 'bind':
        return pages.success('邮箱已验证', '以后可通过邮箱找回密码。', '/account', '返回账号安全')
    return pages.success('注册成功' if purpose == 'register' else '密码已更新',
                         '请使用邮箱和新密码登录会员中心。', '/', '会员登录')


def page_number(request):
    value = request.query_params.get('page', '0')
    if not re.fullmatch('[0-9]{1,6}', value):
        raise accounts.Denied('页码无效。')
    return int(value)


def redirect(path):
    return RedirectResponse(path, status_code=303, headers={'Cache-Control': 'no-store'})


async def member_directory(request, token, number):
    state = request.app.state
    filters = pages.member_filters(request.query_params)
    if request.method == 'POST':
        form = await read_form(request)
        admin_forms.claim(token, '/admin', form)
        try:
            issued = await run_in_threadpool(accounts.manage, token, state.pool, form)
            result = {'issued': issued, 'member': issued[0] if issued else form.get('member'),
                      'action': form.get('action')}
        except accounts.Denied as exc:
            # Carry harmless form fields across the redirect, never the admin password.
            result = {key: form[key] for key in ('action', 'member', 'plan', 'days', 'username', 'label') if key in form}
            result['error'] = str(exc)
        receipt = admin_forms.receipts.put(token, '/admin', result)
        return redirect(pages.directory_url(filters, number, receipt=receipt) + '#result')
    result = None
    if request.method == 'GET':
        result = admin_forms.receipts.take(token, '/admin', request.query_params.get('receipt'))
    config = await run_in_threadpool(state.config.with_current_plans)
    return await run_in_threadpool(pages.console, state.pool, config, filters, number,
                                   admin_forms.forms.put(token, '/admin'), result)


async def admin_portal(request, user, token):
    state = request.app.state
    path = request.scope['path']
    if request.method in SAFE:
        number = page_number(request)
        if path == '/admin':
            return await member_directory(request, token, number)
        if path == '/admin/plans':
            config = await run_in_threadpool(state.config.with_current_plans)
            return pages.plan_settings(config, saved=request.query_params.get('saved') == '1')
        if path == '/admin/invites':
            code = admin_forms.receipts.take(token, path, request.query_params.get('receipt')) if request.method == 'GET' else None
            submission = admin_forms.forms.put(token, path)
            return await run_in_threadpool(pages.invitations, number, code, submission)
        if path == '/admin/audit':
            return await run_in_threadpool(pages.audit_log, number)
        if path == '/admin/orders':
            return await run_in_threadpool(pages.order_list, user, state.config, number, request.query_params.get('q', '')[:80])
    if request.method == 'POST' and path == '/admin/invites':
        form = await read_form(request)
        admin_forms.claim(token, path, form)
        code = await run_in_threadpool(accounts.invite, token, form)
        if not code:
            return redirect('/admin/invites')
        return redirect('/admin/invites?receipt=' + admin_forms.receipts.put(token, path, code))
    if request.method == 'POST' and path == '/admin/plans':
        form = {}
        try:
            form = await read_form(request)
            await run_in_threadpool(plan_catalog.configure, token, form)
        except accounts.Denied as exc:
            form.pop('current', None)
            config = await run_in_threadpool(state.config.with_current_plans)
            status = 409 if isinstance(exc, plan_catalog.PlanConflict) else 400
            return pages.plan_settings(config, error=str(exc), submitted=form, status=status)
        return redirect('/admin/plans?saved=1')
    if request.method == 'POST' and path == '/admin/members':
        return await member_directory(request, token, page_number(request))
    if request.method == 'POST' and path == '/admin/transfer':
        await run_in_threadpool(billing.transfer_action, state.config, accounts.ADMIN, token, await read_form(request))
        return redirect('/admin/orders')
    if request.method == 'POST' and path == '/admin/stripe':
        order_id, _ = await run_in_threadpool(stripe.recheck, state.config, token, await read_form(request))
        return redirect('/admin/orders?q=' + quote(order_id, safe=''))
    return pages.notice('管理员不能进入会员的工作台。', 403)


async def team_request(user, action, **payload):
    """Use a fixed internal endpoint. The browser cannot supply a destination or grants."""
    workspace = user['workspace']
    try:
        headers = service_headers(workspace, user['binding'])
        headers['x-creatorhub-actor'] = 'member:' + user['slot']
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            result = await client.post(f'http://{workspace}:8000/_internal/team', headers=headers,
                                       json={'action': action, **payload})
            if result.status_code == 403:
                raise accounts.Denied('账号授权已变化，请刷新工作台。')
            if action == 'sync' and result.status_code >= 400:
                raise accounts.Denied('暂时无法同步作品，请联系主账号检查平台登录状态和同步服务。')
            result.raise_for_status()
            return result.json()
    except (httpx.HTTPError, OSError, ValueError):
        raise accounts.Denied('暂时无法连接工作台，请稍后重试。') from None


async def team_portal(request, user, token):
    path = '/member/team'
    slot = user['slot']
    assigned = user['workspace'] in request.app.state.pool
    if request.method == 'POST':
        form = await read_form(request, grants=True)
        admin_forms.claim(token, path, form)
        action = form.get('action')
        result = {'action': action, 'member': form.get('member', '')}
        try:
            keys = form.pop('account')
            if action in ('create', 'assign') and keys:
                if not assigned:
                    raise accounts.Denied('工作台尚未分配。')
                catalog = await team_request(user, 'directory')
                if not set(keys).issubset(row['key'] for row in catalog['accounts']):
                    raise accounts.Denied('可分配的账号已变化，请重新选择。')
            issued = await run_in_threadpool(team.manage, slot, token, form, account_keys=keys)
            if issued:
                result['member'], result['temporary'] = issued
        except accounts.Denied as exc:
            result.update(error=str(exc), label=form.get('label', '')[:48], username=form.get('username', '')[:80])
        return redirect(path + '?receipt=' + admin_forms.receipts.put(token, path, result) + '#result')
    if request.method not in SAFE:
        return Response(status_code=405)
    result = None
    if request.method == 'GET':
        result = admin_forms.receipts.take(token, path, request.query_params.get('receipt'))
    owner, seats, members = await run_in_threadpool(team.roster, slot, token)
    directory = None
    if assigned and (seats or members):
        try:
            directory = (await team_request(owner, 'directory'))['accounts']
        except accounts.Denied:
            pass  # Allow pause, reset and removal during a workspace outage.
    return team_pages.roster(owner, seats, members, directory, request.query_params.get('edit'),
                             admin_forms.forms.put(token, path), result)


def record_team_action(actor, key, action):
    with database.database() as db:
        accounts.audit(db, actor, '更新平台账号备注' if action == 'edit' else '同步账号作品', key)


async def restricted_workspace(request, user, token):
    path = request.scope['path']
    if path == '/member' and request.method in SAFE:
        return redirect('/workspace')
    # Default deny. In particular, never proxy the full workbench, even for GETs.
    if path != '/workspace' or request.method not in SAFE | {'POST'}:
        if path.startswith('/api/'):
            return JSONResponse({'detail': '请在授权工作台管理已分配的账号。'}, 403)
        return pages.notice('此功能仅面向主账号或管理员。', 403)
    if user['workspace'] not in request.app.state.pool:
        return pages.notice('工作台暂时不可用，请联系主账号。', 403)
    if request.method == 'POST':
        form = await read_form(request)
        admin_forms.claim(token, path, form)
    member, grants = await run_in_threadpool(team.access, user['slot'], token)
    if request.method == 'POST':
        key = form.get('target', '')
        action = form.get('action')
        if key not in grants or action not in ('edit', 'sync'):
            return pages.notice('未获此账号的操作权限。', 403)
        try:
            await team_request(member, action, grants=grants, target=key,
                               alias=form.get('alias', ''), tags=form.get('tags', ''))
            await run_in_threadpool(record_team_action, member['slot'], key, action)
            message = '备注和标签已更新。' if action == 'edit' else '已提交作品同步。稍后刷新即可查看最新作品。'
        except accounts.Denied as exc:
            message = str(exc)
        receipt = admin_forms.receipts.put(token, path, message)
        return redirect(f'/workspace?account={key}&receipt={receipt}#result')
    target = request.query_params.get('account', '')
    if target and target not in grants:
        return pages.notice('此账号已取消授权或不存在。', 403)
    status = admin_forms.receipts.take(token, path, request.query_params.get('receipt')) if request.method == 'GET' else ''
    info = {'accounts': [], 'recent': []}
    if grants:
        try:
            info = await team_request(member, 'workspace', grants=grants, target=target)
        except accounts.Denied as exc:
            status = str(exc)
    return team_pages.workspace(member, info, target, admin_forms.forms.put(token, path), status)


async def member_portal(request, user, token):
    state = request.app.state
    path, method = request.scope['path'], request.method
    if user['parent_slot']:
        return await restricted_workspace(request, user, token)
    if path == '/member/team':
        return await team_portal(request, user, token)
    member, workspace = user['slot'], user['workspace']
    assigned = workspace in state.pool
    if method in SAFE and path == '/member':
        usage = await workspace_usage(user) if assigned else None
        snapshot = await run_in_threadpool(billing.subscription_snapshot, state.config, member, token)
        return pages.subscription(snapshot, usage, snapshot.user['workspace'] in state.pool)
    if method in SAFE and path == '/member/orders':
        return await run_in_threadpool(pages.order_list, user, state.config, page_number(request))
    if method == 'POST' and path == '/member/transfer':
        await run_in_threadpool(billing.transfer_action, state.config, member, token, await read_form(request))
        return redirect('/member')
    if method == 'POST' and path == '/member/orders' and assigned:
        form = await read_form(request)
        order = await run_in_threadpool(
            billing.new_order, state.config, member, token, form.get('plan'), form.get('nonce', ''),
            expected_revision=form.get('expected_revision', ''), expected_cents=form.get('expected_cents', ''),
            expected_subscription=form.get('expected_subscription', ''),
            retry_order=form.get('retry_order'))
        if state.config.payment == 'stripe':
            await run_in_threadpool(stripe.checkout, state.config, order, state.origin)
        return redirect('/member')
    if path.startswith('/admin'):
        return pages.notice('此操作仅限平台管理员。', 403)
    if path != '/workspace' and not path.startswith(('/api/', '/static/')):
        return Response(status_code=404)
    if not assigned:
        return JSONResponse({'detail': '工作台尚未分配，请联系管理员。'}, 403)
    if path == '/workspace' and method not in SAFE:
        return Response(status_code=405)
    # A stale window left open while switching accounts must not write to the new one.
    view = accounts._digest(token).hex()[:24]
    if (path.startswith('/api/') and (method not in SAFE or 'x-jhub-view' in request.headers)
            and request.headers.get('x-jhub-view') != view):
        return JSONResponse({'detail': '登录身份已变更，请重新打开工作台。'}, 409)
    return await proxy(request, workspace, user, view, token)


async def dispatch(request: Request):
    state = request.app.state
    path, method = request.scope['path'], request.method
    if path == '/health' and method == 'GET':
        if not await run_in_threadpool(database.ready):
            return JSONResponse({'status': 'unavailable'}, status_code=503)
        return JSONResponse({'status': 'ok'})
    host = request.headers.get('host', '').lower()
    if len(request.headers.getlist('host')) != 1:
        return Response(status_code=403)
    if host == 'gateway:8000' and method == 'POST' and path in ('/_internal/limits', '/_internal/ai'):
        workspace = request.headers.get('x-jhub-slot')
        if workspace not in state.pool:
            return Response(status_code=403)
        return await run_in_threadpool(internal_policy, state.config, workspace, path.rsplit('/', 1)[1],
                                       request.headers.get('x-jhub-proof', ''))
    if state.secure:
        host = host.removesuffix(':443')
    elif host == '127.0.0.1:18080' and path in ('/', '/admin') and method == 'GET':
        return redirect(state.origin + path)
    if host != state.host:
        return pages.notice('请使用本站的统一登录地址。', 403)
    if method == 'POST' and path == '/_hub/stripe':
        return await payment_event(request, state.config)
    sources = request.headers.getlist('origin')
    if ((method not in SAFE or sources) and sources != [state.origin]) or (
            path.startswith('/api/') and request.headers.get('sec-fetch-site') in ('same-site', 'cross-site')):
        return JSONResponse({'detail': '仅允许同源请求'}, 403)
    if path.rstrip('/') == '/about':
        return Response(status_code=404)
    if method in SAFE and path == '/license':
        return FileResponse(ROOT.parent / 'LICENSE', media_type='text/plain')
    if method in SAFE and path in ('/_hub/glasswork.css', '/_hub/glasswork.js', '/_hub/glasswork-LICENSE.txt'):
        name = path.rsplit('/', 1)[1]
        return FileResponse(ROOT.parent / 'app/web' / name)
    if method in SAFE and path in ('/_hub/portal.js', '/_hub/forms.js', '/_hub/team.js', '/_hub/console.js'):
        return FileResponse(ROOT / path.rsplit('/', 1)[1], media_type='text/javascript')
    if method in SAFE and path.startswith('/_hub/covers/'):
        name = path.removeprefix('/_hub/covers/').removesuffix('.webp')
        cover = name.removesuffix('-thumb') if name.endswith('-thumb') else name.removesuffix('-wide')
        if cover not in pages.COVERS or not path.endswith('.webp'):
            return Response(status_code=404)
        return FileResponse(ROOT.parent / 'app/web/covers' / f'{name}.webp', media_type='image/webp',
                            headers={'Cache-Control': 'public, max-age=86400'})
    if method in SAFE and path in ('/_hub/portal.css', '/_hub/forms.css', '/_hub/console.css', '/_hub/team.css'):
        return FileResponse(ROOT / path.rsplit('/', 1)[1], media_type='text/css')
    if method in SAFE and path in ('/_hub/j-hub.svg', '/favicon.ico'):
        return FileResponse(ROOT.parent / 'app/web/j-hub.svg', media_type='image/svg+xml')
    cookie = '__Host-jhub-member' if state.secure else 'jhub_local_member'
    token = request.cookies.get(cookie, '')
    config = state.config
    try:
        if path == '/_hub/return' and method in SAFE:
            return pages.success('返回会员中心', '支付结果以收银台通知为准。请查看订单状态，勿重复付款。',
                                 '/member', '查看支付结果')
        user = await run_in_threadpool(accounts.session_user, token)
        if not user and path == '/join':
            if method in SAFE:
                return pages.join()
            if method == 'POST':
                try:
                    form = await read_form(request)
                except accounts.Denied as exc:
                    return pages.join(error=str(exc))
                try:
                    await run_in_threadpool(accounts.join, state.pool, form)
                except accounts.Denied:
                    return pages.join(username=form.get('username', ''), label=form.get('label', ''),
                                      error='注册未完成。请核对邀请码和登录账号，并确认两次新密码相同。')
                return pages.success('注册成功', '请使用刚才设置的会员账号和密码登录。', '/', '会员登录')
        if path in ('/register', '/recover', '/bind'):
            return await mail_flow(request, token, user, path[1:])
        if method == 'POST' and path in ('/login', '/admin/login'):
            if user:
                return pages.notice('请先退出当前账号，再切换身份。', 409)
            admin = path == '/admin/login'
            username = ''
            return_to = ''
            try:
                form = await read_form(request)
                username = form.get('username', '')
                if admin and form.get('return_to') == '/admin/plans':
                    return_to = '/admin/plans'
                token = await run_in_threadpool(accounts.login, admin, username, form.get('password', ''),
                                                config.totp, form.get('otp', ''))
            except accounts.Denied as exc:
                return pages.login(admin, config, error=str(exc), username=username, return_to=return_to)
            return session_response(token, cookie, state.secure, return_to or ('/admin' if admin else '/member'))
        if not user:
            if method in SAFE and path == '/plans':
                return pages.welcome(await run_in_threadpool(config.with_current_plans))
            if method in SAFE and path == '/admin/plans':
                return pages.login(True, config, return_to='/admin/plans')
            if method in SAFE and path in ('/', '/login', '/admin', '/admin/login', '/member', '/member/team', '/account', '/workspace'):
                return pages.login(path.startswith('/admin'), config)
            if path.startswith('/api/'):
                return JSONResponse({'detail': '登录已过期，请刷新并重新登录'}, 401)
            return pages.notice('请重新登录。', 401)
        member = user['slot']
        admin = member == accounts.ADMIN
        home = '/admin' if admin else '/member'
        if method == 'POST' and path == '/logout':
            await run_in_threadpool(accounts.sign_out, member, token)
            response = session_response('', cookie, state.secure, '/admin' if admin else '/')
            response.headers['Clear-Site-Data'] = '"cache", "storage"'
            return response
        if method == 'POST' and path == '/password':
            after_change = home
            try:
                form = await read_form(request)
                if admin and user['temporary'] and form.get('return_to') == '/admin/plans':
                    after_change = '/admin/plans'
                token = await run_in_threadpool(accounts.change_password, member, token,
                                                form.get('password', ''), form.get('confirm', ''), form.get('current', ''))
            except accounts.Denied as exc:
                return pages.account(user, await run_in_threadpool(config.with_current_plans), error=str(exc),
                                     return_to=after_change)
            return session_response(token, cookie, state.secure, after_change)
        if method in SAFE and path in ('/', '/login', '/plans'):
            return redirect(home)
        needs_password = user['temporary'] and (path == home or (admin and path == '/admin/plans'))
        if method in SAFE and (path == '/account' or needs_password):
            return pages.account(user, await run_in_threadpool(config.with_current_plans), return_to=path)
        if user['temporary']:
            return pages.notice('请先修改临时密码。', 403)
        if admin:
            return await admin_portal(request, user, token)
        return await member_portal(request, user, token)
    except plan_catalog.PlanConflict as exc:
        return pages.notice(str(exc), 409)
    except accounts.Denied as exc:
        return pages.notice(str(exc), 400)


REQUEST_HEADERS = {'accept', 'accept-language', 'content-type', 'content-length', 'range',
                   'if-modified-since', 'if-unmodified-since', 'if-range', 'if-none-match', 'if-match',
                   'x-creatorhub-admin-token'}
RESPONSE_HEADERS = {'content-type', 'content-length', 'content-range', 'accept-ranges', 'content-disposition',
                    'cache-control', 'last-modified', 'etag', 'x-accel-buffering', 'x-content-type-options',
                    'x-frame-options', 'x-request-id', 'referrer-policy', 'content-encoding', 'retry-after'}


async def proxy(request: Request, slot: str, user, view: str, token: str):
    # Destination is entirely operator-defined. A user-supplied URL, Host,
    # Authorization, forwarding headers and cookies can never select another tenant.
    try:
        path = b'/' if request.scope['path'] == '/workspace' else request.scope['raw_path']
        if request.scope['query_string']:
            path += b'?' + request.scope['query_string']
        url = httpx.URL(scheme='http', host=slot, port=8000, raw_path=path)
        headers = {k: v for k, v in request.headers.items() if k in REQUEST_HEADERS}
        headers.update(service_headers(slot, user['binding']))
        if request.scope['path'] == '/workspace':
            headers['x-jhub-role'] = 'owner'
            headers['x-jhub-identity'] = quote(user['login'], safe='')
        headers['x-jhub-view'] = view
        upstream = httpx.Request(request.method, url, headers=headers,
                                 content=request.stream() if request.method not in SAFE else None,
                                 extensions={'timeout': {'connect': 8, 'pool': 10, 'write': 300, 'read': None}})
        result = await request.app.state.transport.handle_async_request(upstream)
    except (OSError, httpx.HTTPError, ValueError):
        return JSONResponse({'detail': '工作区暂时不可用，请稍后重试'}, 503)
    headers = {k: v for k, v in result.headers.items() if k in RESPONSE_HEADERS}
    if not request.scope['path'].startswith('/static/'):
        headers['cache-control'] = 'no-store'
    if request.scope['path'].startswith('/api/'):
        # Untrusted attachments must not turn into same-origin executable documents.
        headers['content-security-policy'] = "sandbox; default-src 'none'; frame-ancestors 'none'"
    # Preserve streaming uploads, event streams and partial media responses.
    async def stream():
        try:
            check_at = anyio.current_time() + 10
            async for chunk in result.aiter_raw():
                if anyio.current_time() >= check_at:
                    if not await run_in_threadpool(accounts.session_user, token):
                        break
                    check_at = anyio.current_time() + 10
                yield chunk
        finally:
            with anyio.CancelScope(shield=True):
                await result.aclose()
    return StreamingResponse(stream(), status_code=result.status_code, headers=headers)


app = Starlette(routes=[Route('/{path:path}', dispatch, methods=METHODS)], lifespan=lifespan)
