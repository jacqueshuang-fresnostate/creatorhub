"""The owner's delegation screen and the member's account-scoped workbench."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from .pages import form_error, icon, metrics, page, stamp

PLATFORMS = {
    'douyin': '抖音', 'xhs': '小红书', 'rednote': '小红书国际版', 'kuaishou': '快手',
    'shipinhao': '视频号', 'channels': '视频号', 'tiktok': 'TikTok', 'youtube': 'YouTube',
    'instagram': 'Instagram', 'bilibili': '哔哩哔哩', 'twitter': 'X', 'facebook': 'Facebook',
}
MESSAGES = {'disable': '子账户已暂停，原有授权保留。', 'enable': '子账户已启用。',
            'assign': '账号授权已更新。', 'remove': '子账户已移除，平台账号及作品保留。'}


def _hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value)}">'


def _platform(row):
    return escape(PLATFORMS.get(row['platform'], row['platform']))


def _account_title(row):
    return escape(row['nickname'] or row['handle'] or f"账号 #{row['number']}")


def _subtitle(row):
    parts = [_platform(row), f"#{row['number']}"]
    parts += [escape(value) for value in (row['handle'], row['alias'], row['group']) if value]
    return ' · '.join(parts)


def _state(member):
    if not member['active']:
        return '已暂停'
    if not member['allowed']:
        return '等待名额'
    return '待改密' if member['temporary'] else '正常'


def _filter(hint):
    return f'''<label class="team-search" hidden>{icon('magnify')}
    <input type="search" placeholder="{hint}" aria-label="{hint}" autocomplete="off"></label>'''


def _picker(directory, keys):
    if directory is None:
        return '<small>工作台暂不可用，稍后可分配平台账号。</small>'
    selected = set(keys)
    stale = len(selected.difference(row['key'] for row in directory))
    notice = f'<p class="note">{stale} 个账号已失效。保存授权时会一并移除。</p>' if stale else ''
    if not directory:
        return notice + '<small>还没有平台账号。可先创建成员，再到<a href="/workspace">工作台</a>绑定账号。</small>'
    options = ''.join(f'''<label data-match><input type="checkbox" name="account" value="{row['key']}"
        {'checked' if row['key'] in selected else ''}>
        <span><b>{_account_title(row)}</b><small>{_subtitle(row)}</small></span></label>''' for row in directory)
    return f'''<fieldset class="team-picker" data-filter><legend>分配平台账号 <output aria-live="polite"></output></legend>
      {_filter("搜索平台、昵称、备注或分组")}<div class="team-options">{options}</div>
      <small class="no-match" hidden>没有匹配的账号。</small>{notice}</fieldset>'''


def _editor(selected, directory, submission, free, result):
    fields = _hidden('submission', submission)
    if not selected:
        if not free:
            return '''<h2>暂时没有可用名额</h2><p>套餐生效后可创建子账户并为每个人指定账号。</p>
                      <a href="/member#plans">查看会员方案</a>'''
        return f'''<h2>新建子账户</h2>
          <form method="post" action="/member/team" class="team-form">{fields}
          <div class="team-fields"><label>成员名称<input name="label" maxlength="48" required
          value="{escape(result.get('label', ''))}" placeholder="例如，内容运营"></label>
          <label>登录账号<input name="username" maxlength="80" minlength="3" required
          value="{escape(result.get('username', ''))}" autocomplete="off" autocapitalize="none"
          spellcheck="false" placeholder="3–80 位英文、数字或邮箱"></label></div>
          {_picker(directory, [])}
          <small>未勾选时，新成员登录后看不到任何平台账号。</small>
          <div class="team-save">{_current()}<button name="action" value="create">创建子账户</button></div></form>'''
    fields += _hidden('member', selected['slot']) + _hidden('version', selected['version'])
    name = escape(selected['label'])
    toggle = '<button class="subtle" name="action" value="disable">暂停登录</button>' if selected['active'] else (
        '<button class="subtle" name="action" value="enable">恢复登录</button>' if free else '<small>名额不足，暂不能恢复</small>')
    save = '<button name="action" value="assign">保存授权</button>' if directory is not None else ''
    return f'''<div class="line"><h2>{name}</h2><span class="status">{_state(selected)}</span></div>
      <small>{escape(selected['login'])}</small>
      <form method="post" action="/member/team" class="team-form" data-member="{name}">{fields}
      {_picker(directory, selected['account_keys'])}
      <small>只允许管理勾选的账号。取消所有选择并保存，即可收回全部权限。</small>
      <div class="team-save">{_current()}{save}</div>
      <div class="actions team-actions">{toggle}<button class="subtle" name="action" value="reset">重置密码</button>
      <button class="subtle remove" name="action" value="remove">移除成员</button></div></form>'''


def _current():
    return '''<label>主账号密码<input name="current" type="password" maxlength="128" required
              autocomplete="current-password" placeholder="输入密码确认操作"></label>'''


def _banner(result, selected):
    if result.get('error'):
        return f'<div id="result">{form_error(result["error"])}</div>'
    if result.get('temporary') and (not selected or selected['slot'] != result['member']):
        return '<aside id="result">该子账户已被移除。</aside>'
    if result.get('temporary'):
        return f'''<aside role="status" id="result"><b>临时密码仅显示一次</b>
        <code>{escape(result['temporary'])}</code>请私下交给 {escape(selected['login'])}，首次登录时必须改密。
        <a href="/member/team?edit={selected['slot']}">完成</a></aside>'''
    message = MESSAGES.get(result.get('action'))
    return f'<aside role="status" id="result">{message}</aside>' if message else ''


def roster(owner, seats, members, directory, edit, submission, result):
    result = result or {}
    active = sum(bool(m['active']) for m in members)
    free = max(0, seats - active)
    added = result.get('member') or edit
    selected = next((m for m in members if m['slot'] == added), None)
    if not selected and members and (not free or (edit != 'new' and result.get('action') != 'create')):
        selected = members[0]
    add = (f'<a href="/member/team?edit=new#editor" class="primary">{icon("plus")}新建子账户</a>'
           if free else '<a class="primary" href="/member#plans">查看会员方案</a>')
    notice = ''
    if not owner['workspace']:
        notice = '<aside>工作台分配完成后即可管理团队。</aside>'
    elif active > seats:
        notice = f'<aside>有 {active - seats} 人等待名额。系统优先保留较早创建的成员，暂停已启用成员后将按顺序补位。</aside>'
    elif not free and seats:
        notice = '<aside>名额已用完。暂停一位成员即可释放名额，原有授权会保留。</aside>'
    lookup = {row['key'] for row in directory or []}
    links = []
    for m in members:
        current = ' aria-current="true"' if m == selected else ''
        count = len(lookup.intersection(m['account_keys'])) if directory is not None else '—'
        links.append(f'''<a data-match href="/member/team?edit={quote(m['slot'])}#editor"{current}>
        <span><b>{escape(m['label'])}</b><small>{escape(m['login'])}</small></span>
        <span>{_state(m)}<small>{count} 个账号</small></span></a>''')
    if not links:
        links.append('<p class="team-empty">还没有子账户</p>')
    count = f'{min(active, seats)} / {seats}'
    return page('团队成员', f'''<div class="line greeting"><div><h1>团队成员</h1>
    <p>{escape(owner['label'])} · 主账号</p></div>{add}</div>
    <p>成员独立登录，可以修改已授权账号的备注和标签、同步作品、查看作品数据。</p>
    {_banner(result, selected)}{notice}
    <div class="team-grid"><section class="team-list" data-glasswork data-filter>
      <div class="line"><h2>子账户</h2><small>已用 {count} 个名额</small></div>
      {_filter("搜索成员名称或登录账号")}<div class="team-rows">{''.join(links)}</div>
      <small class="no-match" hidden>没有匹配的成员。</small>
    </section><section class="team-editor" data-glasswork id="editor">
      {_editor(selected, directory, submission, free, result)}
    </section></div>
    <dialog class="confirm-action" data-glasswork aria-labelledby="confirm-title" aria-describedby="confirm-copy">
      <h2 id="confirm-title"></h2><p id="confirm-copy"></p>
      <form method="dialog" class="actions"><button class="subtle" value="cancel" autofocus>取消</button>
      <button value="ok">确认</button></form></dialog>''', wide=True)


def _account_editor(row, recent, submission):
    hidden = _hidden('submission', submission) + _hidden('target', row['key'])
    works = ''.join(f'''<li><div><b>{escape(item['title'] or '未命名作品')}</b>
        <small>{stamp(item['created']) if 0 < item['created'] < 253402185600 else '发布时间未知'}</small></div>
        <small>播放 {item['plays']:,} · 赞 {item['likes']:,} · 评论 {item['comments']:,}</small></li>''' for item in recent)
    if not works:
        works = '<li><small>还没有同步过作品。</small></li>'
    return f'''<section data-glasswork class="team-editor" id="editor">
      <div class="line"><h2>{_account_title(row)}</h2><span class="status">{'正常' if row['active'] else '需主账号重新登录'}</span></div>
      <small>{_subtitle(row)}</small>
      <form class="team-form" method="post" action="/workspace">{hidden}
        <div class="team-fields"><label>内部备注<input name="alias" maxlength="60" value="{escape(row['alias'])}"></label>
        <label>标签<input name="tags" maxlength="320" value="{escape(', '.join(row['tags']))}" placeholder="多个标签用逗号分隔"></label></div>
        <button name="action" value="edit">保存备注与标签</button>
      </form>
      <div class="line recent-header"><h2>最近作品</h2><form method="post" action="/workspace">{hidden}
        <button class="subtle" name="action" value="sync" {'' if row['active'] else 'disabled'}>同步作品</button>
      </form></div><ul class="team-works">{works}</ul></section>'''


def workspace(user, info, target, submission, status):
    rows = info['accounts']
    selected = next((row for row in rows if row['key'] == target), None)
    if not target and rows:
        selected = rows[0]
    links = []
    for row in rows:
        current = ' aria-current="true"' if selected == row else ''
        links.append(f'''<a data-match href="/workspace?account={row['key']}#editor"{current}>
        <span><b>{_account_title(row)}</b><small>{_subtitle(row)}</small></span>{icon("next")}</a>''')
    content = '<section class="team-editor" data-glasswork><h2>暂无授权账号</h2><p>请联系主账号，在「团队成员」中为你分配平台账号。</p></section>'
    if status and not rows:
        content = '<a href="/workspace" class="primary">重新打开工作台</a>'
    if selected:
        figures = metrics([('card', '已授权账号', len(rows)), ('user', '该账号粉丝', f"{selected['followers']:,}"),
                           ('order', '作品', f"{selected['works']:,}"), ('spark', '累计获赞', f"{selected['likes']:,}")])
        content = f'''{figures}<div class="team-grid"><section class="team-list" data-glasswork data-filter>
          <h2>我的平台账号</h2>{_filter("搜索平台、昵称或备注")}
          <div class="team-rows">{''.join(links)}</div><small class="no-match" hidden>没有匹配的账号。</small>
          </section>{_account_editor(selected, info['recent'], submission)}</div>'''
    banner = f'<aside role="status" id="result">{escape(status)}</aside>' if status else ''
    return page('工作台', f'''<h1>工作台</h1><p>{escape(user['label'])} · 团队子账户</p>
                {banner}{content}''', wide=True, child=True)
