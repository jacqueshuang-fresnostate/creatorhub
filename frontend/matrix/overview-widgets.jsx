import React, { useId, useState } from "react";
import { Icon } from "../ui/primitives";
import { fmtCount } from "./constants";

// Local marks keep the platform directory usable without remote image requests.
function Note({ x = 0, y = 0, fill = "white" }) {
  return <path fill={fill} transform={`translate(${x} ${y})`} d="M17 6h4a7 7 0 0 0 6 6v4a12 12 0 0 1-6-2v6a7 7 0 1 1-8-7v4a3 3 0 1 0 4 3Z" />;
}

export function PlatformMark({ platform }) {
  const colors = { douyin: "#161823", tiktok: "#101118", xhs: "#ff2442", rednote: "#fa2049", kuaishou: "#ff6200", shipinhao: "#f5f6fa", bilibili: "#0babdf", facebook: "#1877f2", twitter: "#16171a", youtube: "#ff0033" };
  const gradient = useId();
  return <svg className="jh-platform-mark" viewBox="0 0 32 32" stroke="none" fill="white" aria-hidden="true">
    {platform === "instagram" && <defs><radialGradient id={gradient} cx="20%" cy="110%" r="120%"><stop stopColor="#ffdc64"/><stop offset=".45" stopColor="#ff4937"/><stop offset=".75" stopColor="#cb2395"/><stop offset="1" stopColor="#7044dc"/></radialGradient></defs>}
    <rect width="32" height="32" rx="9" fill={platform === "instagram" ? `url(#${gradient})` : colors[platform]} />
    {['douyin', 'tiktok'].includes(platform) && <><Note x={-1.2} y={-1} fill="#27f4ee"/><Note x={1.2} y={1} fill="#fe2c55"/><Note/></>}
    {platform === "xhs" && <text x="16" y="19.5" fontSize="9" fontWeight="900" textAnchor="middle">小红书</text>}
    {platform === "rednote" && <text x="16" y="20" fontSize="13" fontWeight="800" textAnchor="middle">red</text>}
    {platform === "kuaishou" && <><circle cx="11" cy="10" r="3"/><circle cx="20.5" cy="9.5" r="4"/><rect x="6" y="15" width="20" height="11" rx="4"/><circle cx="16" cy="20.5" r="3.3" fill={colors.kuaishou}/></>}
    {platform === "shipinhao" && <path d="M16 13C7 -6 -2 24 12 20c16-4 5-20 0-5-6 17 23 6 9 0C5 8 13 34 19 21" fill="none" stroke="#f78a14" strokeWidth="3.5" strokeLinecap="round"/>}
    {platform === "bilibili" && <g fill="none" stroke="white" strokeWidth="2.3" strokeLinecap="round"><rect x="5.8" y="10" width="20.4" height="15" rx="4"/><path d="m11 6 4 4m6-4-4 4m-6 6v3m10-3v3"/></g>}
    {platform === "instagram" && <><g stroke="white" fill="none" strokeWidth="2.2"><rect x="6" y="6" width="20" height="20" rx="6"/><circle cx="16" cy="16" r="4.8"/></g><circle cx="22" cy="10.4" r="1.4"/></>}
    {platform === "twitter" && <path fillRule="evenodd" d="M6 6h6.8l4.7 6.7L23 6h2.5l-6.9 8.2L27 26h-6.9L15 18.6 8.6 26H6l7.8-9L6 6Zm3.5 1.8 11.6 16.4h2.4L11.9 7.8Z"/>}
    {platform === "facebook" && <path d="M14 32V19h-4v-5h4v-3c0-5 2.6-7 7-7l4 .4v4.4h-3c-2.1 0-2.6 1-2.6 2.6V14h5.3l-.8 5h-4.5v13Z"/>}
    {platform === "youtube" && <><rect x="4" y="8" width="24" height="16" rx="5"/><path d="m14 12 7 4-7 4Z" fill={colors.youtube}/></>}
  </svg>;
}

const lines = [
  { key: "contents", label: "作品", color: "var(--jh-blue)" },
  { key: "comments", label: "评论", color: "var(--jh-teal)" },
  { key: "publishes", label: "发布任务", color: "var(--jh-amber)" },
];

// Horizontal tangents at the samples keep curves inside their data range.
function curve(values, limit) {
  const step = 600 / Math.max(1, values.length - 1);
  const y = i => 160 - (values[i] || 0) * 160 / limit;
  return values.map((_, i) => !i ? `M0 ${y(i)}` :
    `C${step * (i - .55)} ${y(i-1)} ${step * (i - .45)} ${y(i)} ${step * i} ${y(i)}`).join(" ");
}

export function ActivityChart({ series }) {
  const [hover, setHover] = useState(null);
  const [hidden, setHidden] = useState(["publishes"]);
  const visible = lines.filter(line => !hidden.includes(line.key));
  const max = Math.max(1, ...visible.flatMap(({ key }) => series[key] || []));
  const scale = Math.max(1, 10 ** Math.floor(Math.log10(max / 4)));
  const limit = 4 * Math.max(1, Math.ceil(max / (4 * scale)) * scale);
  const days = series.days || [];
  const x = i => `${i * 100 / Math.max(1, days.length - 1)}%`;
  const show = i => { if (hover !== i) setHover(i); };
  return <section className="mx-ov-card jh-trend" aria-label="近 7 日趋势">
    <div className="mx-sec-head">
      <h3>数据趋势 <small>近 7 日</small></h3>
      <div className="jh-legend">{lines.map(({ key, label, color }) => {
        const active = !hidden.includes(key);
        return <button key={key} className="ghost" type="button" aria-pressed={active}
          title={`${active ? '隐藏' : '显示'}${label}`} disabled={active && visible.length === 1}
          onClick={() => setHidden(active ? [...hidden, key] : hidden.filter(k => k !== key))}>
          <i style={{ background: color }} />{label}</button>;
      })}</div>
    </div>
    <div className="jh-plot" onPointerLeave={() => show(null)}>
      {[0, 1, 2, 3, 4].map(i => <div key={i} className="jh-gridline" style={{ bottom: `${i * 25}%` }}><span>{fmtCount(i * limit / 4)}</span></div>)}
      <svg aria-hidden="true" viewBox="0 0 600 160" preserveAspectRatio="none">
        {visible.map(({ key, color }) => {
          const d = curve(series[key] || [], limit);
          return d && <path key={key} d={d} fill="none" stroke={color} strokeWidth="2.5" vectorEffect="non-scaling-stroke"/>;
        })}
      </svg>
      {days.map((day, i) => <button type="button" className="ghost jh-day" key={day} style={{ left: x(i), width: `${100 / Math.max(1, days.length-1)}%` }}
        aria-label={`${day} ${visible.map(l => `${l.label} ${series[l.key]?.[i] || 0}`).join('，')}`}
        onFocus={() => show(i)} onBlur={() => show(null)} onPointerEnter={() => show(i)} onClick={() => show(i)}>
        <span>{day.slice(5).replace('-', '/')}</span>
        {visible.map(l => <i key={l.key} style={{ color: l.color, bottom: `${(series[l.key]?.[i] || 0) * 100 / limit}%` }}/>) }
      </button>)}
      {days[hover] && <div className="jh-tooltip" data-glasswork="" style={{ left: x(hover), transform: hover > days.length / 2 ? 'translateX(calc(-100% - 10px))' : 'translateX(10px)' }}>
        <b>{days[hover]}</b>{visible.map(l => <span key={l.key}><i style={{background:l.color}}/>{l.label} <strong>{series[l.key]?.[hover] || 0}</strong></span>)}
      </div>}
    </div>
  </section>;
}

export function FirstAccount({ onConnect }) {
  return <section className="mx-ov-card jh-start">
    <div>
      <h3>连接第一个平台账号</h3>
      <p>在账号矩阵选择平台并登录，随后就能在这里查看作品、评论和发布趋势。</p>
      <button type="button" onClick={onConnect}><Icon name="plus"/>添加账号</button>
    </div>
    <div className="jh-start-art" aria-hidden="true" />
  </section>;
}
