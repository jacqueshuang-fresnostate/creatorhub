import React, { useState, useEffect, useRef, useCallback } from "react";
import { ActivityChart, FirstAccount, PlatformMark } from "./overview-widgets";
import { Icon } from "../ui/primitives";
import {
  PF_MAP,
  matrixApi,
  fmtCount,
  fmtDelta,
  fmtShortTime,
  safeThumb,
  syncHeaderPlatformBadges,
} from "./constants";

const PUB_STATUS_LABELS = {
  draft: { text: "待确认预约", cls: "warn" },
  pending: { text: "排队待发", cls: "info" },
  publishing: { text: "正在发布", cls: "info" },
  uncertain: { text: "待人工核对", cls: "warn" },
  done: { text: "已发布", cls: "ok" },
  failed: { text: "发布失败", cls: "danger" },
  canceled: { text: "已取消", cls: "muted" },
};

export function MatrixOverviewCommand({ ctx }) {
  const [snapshot, setSnapshot] = useState(null);
  const generation = useRef(0);
  const [loading, setLoading] = useState(true);
  const [hideIdlePlatforms, setHideIdlePlatforms] = useState(() => {
    try { return localStorage.getItem("dym-hide-idle-pf") === "1"; } catch { return false; }
  });
  const bridge = window.CreatorHubBridge;
  const scope = ctx.globalMode ? "all" : ctx.platform;

  const data = snapshot?.scope === scope ? snapshot : null;
  const load = useCallback(async () => {
    const request = ++generation.current;
    try {
      const res = await matrixApi(`/api/matrix/overview?platform=${encodeURIComponent(scope)}`);
      if (request === generation.current) setSnapshot({ ...res, scope });
    } catch {
      // Retain the last successful snapshot of this scope, never another platform's data.
    } finally {
      if (request === generation.current) setLoading(false);
    }
  }, [scope]);

  useEffect(() => {
    setLoading(true);
    load();
    const timer = setInterval(() => {
      if (!document.hidden && ctx.tab === "overview") load();
    }, 10000);
    window.addEventListener("creatorhub:matrix:refresh", load);
    return () => {
      generation.current++;
      clearInterval(timer);
      window.removeEventListener("creatorhub:matrix:refresh", load);
    };
  }, [load, ctx.tab]);

  useEffect(() => {
    if (data?.platform_strip) {
      syncHeaderPlatformBadges(data.platform_strip, hideIdlePlatforms, scope);
    }
  }, [data, hideIdlePlatforms, scope]);

  // Hide superseded static stats/grid when Matrix Overview is mounted
  useEffect(() => {
    const panel = document.querySelector('[data-panel="overview"]');
    if (!panel) return;
    panel.classList.add("mx-overview-enhanced");
    return () => panel.classList.remove("mx-overview-enhanced");
  }, []);

  const toggleIdle = () => {
    const next = !hideIdlePlatforms;
    setHideIdlePlatforms(next);
    try { localStorage.setItem("dym-hide-idle-pf", next ? "1" : "0"); } catch {}
  };

  const jumpAccountFilter = filterKey => {
    window.__chAccountPresetFilter = filterKey;
    window.dispatchEvent(new CustomEvent("creatorhub:account-filter", { detail: filterKey }));
    bridge?.navigate?.("accounts", true);
  };

  const jumpMediaItem = item => {
    window.__chMediaPreset = { uid: item.uid, source_kind: item.source_kind, id: item.id };
    window.dispatchEvent(new CustomEvent("creatorhub:media-select", { detail: window.__chMediaPreset }));
    bridge?.navigate?.("media-hub", true);
  };

  const jumpHubMode = mode => {
    window.__chHubPresetMode = mode;
    window.dispatchEvent(new CustomEvent("creatorhub:hub-mode", { detail: { mode } }));
    bridge?.navigate?.("hub", true);
  };

  const jumpPublish = () => {
    bridge?.navigate?.("publish", true);
    setTimeout(() => window.CreatorHubWorkbench?.showSection?.("publish", ctx.globalMode ? "matrix" : "editor"), 0);
  };

  const pfMeta = PF_MAP[ctx.platform] || { name: ctx.platform || "当前平台", color: "#3b82f6" };
  const pfName = pfMeta.name;
  const alerts = data?.alerts || {};
  const totals = data?.totals || {};
  const strip = data?.platform_strip || [];
  const visibleStrip = hideIdlePlatforms
    ? strip.filter(p => p.accounts_total > 0 || p.monitors_enabled > 0 || p.today_contents > 0 || p.platform === scope)
    : strip;

  const alertPills = [
    alerts.invalid_accounts > 0 && {
      key: "invalid", tone: "danger", icon: "alert",
      label: `${alerts.invalid_accounts} 个账号登录失效`, sub: "点击连续扫码补登",
      onClick: () => jumpAccountFilter("invalid"),
    },
    alerts.proxy_issues > 0 && {
      key: "proxy", tone: "danger", icon: "network",
      label: `${alerts.proxy_issues} 个代理连接异常 / 指纹漂移`, sub: "检查节点状态或切回直连",
      onClick: () => jumpAccountFilter("proxy_issue"),
    },
    alerts.shared_proxy_accounts > 0 && {
      key: "sharedproxy", tone: "warn", icon: "network",
      label: `${alerts.shared_proxy_accounts} 个同平台账号共用代理 / IP`, sub: "不强拦 · 建议尽量一号一代理防关联",
      onClick: () => jumpAccountFilter("shared_proxy"),
    },
    alerts.risk_accounts > 0 && {
      key: "risk", tone: "warn", icon: "shield",
      label: `${alerts.risk_accounts} 个账号处于风控冷却`, sub: "查看冷却倒计时",
      onClick: () => bridge?.navigate?.("risk-control", true),
    },
    alerts.no_proxy_accounts > 0 && {
      key: "noproxy", tone: "warn", icon: "globe",
      label: `${alerts.no_proxy_accounts} 个账号使用本机直连（无代理）`, sub: "不强拦 · 多号或海外建议配代理",
      onClick: () => jumpAccountFilter("no_proxy"),
    },
    alerts.unread_dm > 0 && {
      key: "dm", tone: "accent", icon: "msg",
      label: `${alerts.unread_dm} 条未读私信待处理`, sub: ctx.globalMode ? "打开跨平台收件箱" : `打开 ${pfName} 私信收件箱`,
      onClick: () => jumpHubMode("inbox"),
    },
    alerts.abnormal_works > 0 && {
      key: "abn", tone: "warn", icon: "eye",
      label: `${alerts.abnormal_works} 篇自有作品 0播 / 状态预警`, sub: "定位异常作品",
      onClick: () => jumpHubMode("works_abnormal"),
    },
    alerts.failed_tasks > 0 && {
      key: "failed", tone: "danger", icon: "x",
      label: `${alerts.failed_tasks} 个任务执行失败`, sub: "查看队列原因",
      onClick: () => bridge?.openQueue?.("failed", ctx.globalMode),
    },
    alerts.pending_reviews > 0 && {
      key: "review", tone: "info", icon: "check",
      label: `${alerts.pending_reviews} 条自动互动草稿待审`, sub: "人工确认后发送",
      onClick: () => bridge?.openQueue?.("pending", ctx.globalMode),
    },
  ].filter(Boolean);

  const series = data?.series_7d || { days: [], contents: [], comments: [], publishes: [] };
  const go = tab => bridge?.navigate?.(tab, true);
  const accounts = () => {
    go("accounts");
    window.CreatorHubWorkbench?.showSection?.("accounts", "accounts");
  };
  const connected = strip.filter(p => p.accounts_total > 0).length;
  const metrics = [
    { name: "在线账号", icon: "users", value: totals.active_accounts, suffix: `/ ${totals.accounts || 0}`,
      note: ctx.globalMode ? `已接入 ${connected} 个平台` : `${pfName} · ${totals.accounts || 0} 个账号`, onClick: accounts },
    { name: "粉丝总数", icon: "heart", value: totals.followers, delta: totals.fans_delta,
      note: `已发布 ${fmtCount(totals.own_works_total)} 篇作品`, onClick: () => jumpHubMode("analytics") },
    { name: "采集作品", icon: "files", value: totals.contents_total, delta: totals.today_contents,
      note: `已下载 ${fmtCount(totals.downloaded_total)} · 监控中 ${totals.monitors || 0}`, onClick: () => go("media-hub") },
    { name: "累计评论", icon: "msg", value: totals.comments_total, delta: totals.today_comments,
      note: `${alerts.active_tasks || 0} 个任务运行中`, onClick: () => bridge?.openQueue?.("active", ctx.globalMode) },
  ];
  const shortcuts = [
    ["card", "管理账号", "登录与分组", accounts],
    ["image", "浏览素材", "汇总预览库", () => go("media-hub")],
    ["link", "链接下载", "解析分享链接", () => go("share-download")],
    ["download", "导出报表", "监控数据 · Excel", e => window.exportMonitorReport?.(e.currentTarget)],
  ];
  if (!data) return loading ? (
    <div className="jh-loading" role="status" aria-label="正在加载概览"><i/><i/><i/><i/></div>
  ) : (
    <div className="mx-empty-box" role="alert"><Icon name="offline"/><b>暂时无法读取概览</b>
      <button type="button" className="ghost" onClick={() => { setLoading(true); load(); }}>重新加载</button></div>
  );
  const isNew = !totals.accounts && !totals.contents_total && !totals.comments_total && !series.publishes?.some(Boolean);
  return (
    <div className="mx-overview wb-react-island">
      <div className="jh-metrics" data-glasswork="" role="group" aria-label="核心汇总指标">
        {metrics.map(({ name, value, icon, suffix, delta, note, onClick }) => (
          <button key={name} type="button" className="jh-metric" onClick={onClick}>
            <span className="jh-metric-label">{name}</span><span className="jh-icon"><Icon name={icon}/></span>
            <span className="jh-value">{fmtCount(value)}{suffix && <small>{suffix}</small>}</span>
            <span className="jh-note">{!!delta && <em className={delta > 0 ? "positive" : "negative"}>
              {icon !== "heart" && "今日 "}{fmtDelta(delta)}</em>}{note}</span>
          </button>
        ))}
      </div>

      {!!alertPills.length && <div className="jh-alerts" role="region" aria-label="待处理事项">
        {alertPills.map(item => <button key={item.key} type="button" className={`ghost tone-${item.tone}`} title={item.sub} onClick={item.onClick}>
          <Icon name={item.icon}/>{item.label}<Icon name="next"/>
        </button>)}
      </div>}

      <div className="jh-feature">
        {isNew ? <FirstAccount onConnect={accounts}/> : <ActivityChart key={scope} series={series}/>}
        <section className="mx-ov-card jh-shortcuts">
          <div className="mx-sec-head"><h3>快捷操作</h3></div>
          <div>{shortcuts.map(([icon, title, note, onClick]) => (
            <button key={icon} type="button" className="ghost" onClick={onClick}>
              <span className="jh-icon"><Icon name={icon}/></span>
              <span>{title}<small>{note}</small></span><Icon name="next"/>
            </button>
          ))}</div>
        </section>
      </div>

      {ctx.globalMode && (
        <section className="mx-pf-section" aria-label="平台概况">
          <div className="mx-sec-head">
            <h3>平台概况 <small>{connected} / {strip.length} 已接入</small></h3>
            <button type="button" className="ghost sm" aria-pressed={hideIdlePlatforms} onClick={toggleIdle}>
              <Icon name={hideIdlePlatforms ? "eye" : "eye-off"} />{hideIdlePlatforms ? "显示全部平台" : "隐藏空闲平台"}
            </button>
          </div>
          {!visibleStrip.length && <p className="mut">当前没有活跃平台。点击「显示全部平台」可浏览所有入口。</p>}
          <div className="mx-pf-grid">
            {visibleStrip.map(item => {
              const meta = PF_MAP[item.platform] || { name: item.platform, color: "#64748b" };
              const hasIssue = item.accounts_invalid > 0 || item.accounts_proxy_issue > 0;
              const hasWarn = !hasIssue && (item.accounts_risk > 0 || item.failed_tasks > 0);
              return (
                <button type="button"
                  key={item.platform}
                  className={`mx-pf-card ${hasIssue ? "is-danger" : hasWarn ? "is-warn" : item.accounts_total > 0 ? "is-ready" : "is-empty"}`}
                  onClick={() => bridge?.selectPlatform?.(item.platform)}
                  title={`切换到${meta.name}工作台`}
                >
                  <span className="mx-pf-card-top">
                    <PlatformMark platform={item.platform}/>
                    <strong>{meta.name}</strong>
                    <span className={`mx-pf-health ${hasIssue ? "danger" : hasWarn ? "warn" : item.accounts_total > 0 ? "ok" : "idle"}`}>
                      {item.accounts_total > 0 ? `${item.accounts_active}/${item.accounts_total} 在线` : "未接入"}
                    </span>
                  </span>
                  {!isNew && <span className="mx-pf-metrics">
                    <span>粉丝<b>{fmtCount(item.followers_total)}</b></span>
                    <span>监控<b>{item.monitors_enabled}</b></span>
                    <span>今日采集<b>+{item.today_contents}</b></span>
                  </span>}
                  {(item.accounts_invalid > 0 || item.accounts_shared_proxy > 0 || item.accounts_no_proxy > 0 || item.unread_dm > 0 || item.active_tasks > 0) && (
                    <span className="mx-pf-tags">
                      {item.accounts_invalid > 0 && <span className="mx-mini-tag danger">{item.accounts_invalid} 失效</span>}
                      {item.accounts_shared_proxy > 0 && <span className="mx-mini-tag warn" title="同平台多号共用代理提醒（不阻断任务）">{item.accounts_shared_proxy} 共用代理</span>}
                      {item.accounts_no_proxy > 0 && <span className="mx-mini-tag warn" title="本机直连提醒（不阻断任务）">{item.accounts_no_proxy} 直连</span>}
                      {item.unread_dm > 0 && <span className="mx-mini-tag accent">{item.unread_dm} 私信</span>}
                      {item.active_tasks > 0 && <span className="mx-mini-tag info">{item.active_tasks} 运行中</span>}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </section>
      )}


      <div className="mx-ov-columns">
        <section className="mx-ov-card mx-ov-feed">
          <div className="mx-sec-head">
            <h3><Icon name="film" />近期热门作品</h3>
            <button type="button" className="ghost sm" onClick={() => bridge?.navigate?.("media-hub", true)}>
              全部作品<Icon name="next" />
            </button>
          </div>
          {(data?.hot_contents || []).length > 0 ? (
            <div className="mx-mini-gallery">
              {data.hot_contents.map(item => {
                const pf = PF_MAP[item.platform] || { short: item.platform, color: "#64748b" };
                return (
                  <article
                    key={item.uid}
                    className="mx-mini-media"
                    onClick={() => jumpMediaItem(item)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={e => { if (["Enter", " "].includes(e.key)) { e.preventDefault(); jumpMediaItem(item); } }}
                  >
                    <div className="mx-mini-thumb">
                      {item.cover_url ? (
                        <>
                          <img
                            src={safeThumb(item.cover_url)}
                            alt=""
                            loading="lazy"
                            referrerPolicy="no-referrer"
                            onError={e => {
                              e.currentTarget.style.display = "none";
                              if (e.currentTarget.nextElementSibling) e.currentTarget.nextElementSibling.style.display = "";
                            }}
                          />
                          <div className="mx-mini-ph" style={{ display: "none" }}><Icon name={item.media_type === "images" ? "image" : "play"} /></div>
                        </>
                      ) : (
                        <div className="mx-mini-ph"><Icon name={item.media_type === "images" ? "image" : "play"} /></div>
                      )}
                      <span className="mx-mini-pf" style={{ "--pf-c": pf.color }}>{pf.short}</span>
                      <span className="mx-mini-kind">{(item.platform === "twitter" || item.platform === "facebook") && !item.cover_url && !item.local_ready && item.media_type !== "video" ? "纯文本" : (item.media_type === "images" ? "图文" : "视频")}</span>
                      {item.local_ready && <span className="mx-mini-local" title="已下载到本地">本地</span>}
                    </div>
                    <div className="mx-mini-body">
                      <p className="mx-mini-title">{item.desc}</p>
                      <div className="mx-mini-meta">
                        <span className="mx-mini-author" title={item.author_name}>{item.author_name}</span>
                        <span className="mx-mini-likes"><Icon name="heart" />{fmtCount(item.like_count)}</span>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="mx-empty-box">
              <Icon name="image" />
              <b>暂无作品</b>
              <span>开启主页监控或关键词采集后，可在这里预览最新作品。</span>
              <div className="mx-empty-actions">
                <button type="button" className="ghost sm" onClick={() => bridge?.navigate?.("monitors", true)}>添加主页监控</button>
                <button type="button" className="ghost sm" onClick={() => bridge?.navigate?.("collections", true)}>新建关键词采集</button>
              </div>
            </div>
          )}
        </section>

        <div className="mx-ov-side">
          <section className="mx-ov-card">
            <div className="mx-sec-head">
              <h3><Icon name="calendar" />发布排期</h3>
              <button type="button" className="ghost sm" onClick={jumpPublish}>
                <Icon name="plus" />{ctx.globalMode ? "群发" : "发布"}
              </button>
            </div>
            {(data?.schedule_items || []).length > 0 ? (
              <div className="mx-sched-list">
                {data.schedule_items.slice(0, 7).map(task => {
                  const pf = PF_MAP[task.platform] || { short: task.platform, color: "#64748b" };
                  const st = PUB_STATUS_LABELS[task.status] || { text: task.status, cls: "muted" };
                  return (
                    <div key={task.id} className="mx-sched-row" onClick={() => go("publish")} role="button" tabIndex={0} onKeyDown={e => { if (["Enter", " "].includes(e.key)) { e.preventDefault(); go("publish"); } }}>
                      <span className="mx-mini-pf inline" style={{ "--pf-c": pf.color }}>{pf.short}</span>
                      <div className="mx-sched-main">
                        <b>{task.title}</b>
                        <small>{task.account_name} · {task.scheduled_at ? fmtShortTime(task.scheduled_at) : "尽快发布"}</small>
                      </div>
                      <span className={`mx-st-pill ${st.cls}`}>{st.text}</span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="mx-empty-compact">
                <span>
                  {ctx.globalMode
                    ? "今天暂无排期，点击「群发」安排下一次发布。"
                    : `今日暂无待发排期，可前往「内容发布」创建 ${pfName} 发布任务。`}
                </span>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
