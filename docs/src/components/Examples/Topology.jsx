import React, {useEffect, useState} from 'react';
import sample from './homepage-demo.json';
import s from './styles.module.css';

// Positions belong to the drawing. Subnet membership, directions and state come from the replay.
const positions = {gateway: [263, 171], web_decoy: [162, 139], app: [444, 182], cache: [548, 124], cache_decoy: [635, 205]};
const labelOffsets = {gateway: 'translate(9 0)', web_decoy: 'translate(0 -15)'};
const roles = {
  gateway: ['入口网关', 'Gateway'], web_decoy: ['Web 诱饵', 'Web decoy'],
  app: ['业务应用', 'Application'], cache: ['目标缓存', 'Target cache'],
  cache_decoy: ['缓存诱饵', 'Cache decoy'],
};
export const role = (id, zh) => roles[id][zh ? 0 : 1];
const stateName = (state,zh) => ({
  unknown: ['未发现','Undiscovered'], discovered: ['已发现','Discovered'], controlled: ['已控制','Controlled'],
  complete: ['目标达成','Goal achieved'],
})[state][zh ? 0 : 1];
const netName = (id, zh) => sample.nodes[id].network === 'dmz' ? 'DMZ' : (zh ? '内网' : 'Internal');
const hostIds = Object.keys(sample.nodes);
const subnetCount = new Set(hostIds.map(id => sample.nodes[id].network)).size;
const crossSubnetLinks = sample.links.filter(([from,to]) => sample.nodes[from].network !== sample.nodes[to].network);

function CurrentHostRing() {
  return <g stroke="var(--highlight)">
    <ellipse rx="54" ry="29" fill="var(--highlight)" fillOpacity=".08" strokeOpacity=".3"/>
    <ellipse rx="46" ry="24" fill="none" strokeWidth="2"/>
  </g>;
}

// The scenario places the attacker in the DMZ, separate from the five evaluated hosts.
function Attacker({zh, active}) {
  const location = zh ? '攻击者所在网段为 DMZ' : 'Attacker on the DMZ subnet';
  const label = active ? location + (zh ? ' · 当前主机' : ' · Current host') : location;
  return <g className={s.attacker} transform="translate(123 199)" role="img" aria-label={label} data-active={active}>
    <title>{label}</title>
    <ellipse cy="6" rx="36" ry="14" fill="#123860" opacity=".15" filter="url(#host-shadow)"/>
    {active && <CurrentHostRing/>}
    <g stroke="#12545d" strokeWidth="1.6">
      <path d="M-34-1 4-21 34-5V0L-4 20-34 4Z" fill="#7dc4c0"/>
      <path d="M-34-1 4-21 34-5-4 15Z" fill="#ddf7f4"/>
      <path d="M-34-1-39-35-1-55 4-21Z" fill="#155663"/>
      <path d="M-30-7-34-32-5-47-1-23Z" fill="#227d81" stroke="#7ee0d5"/>
      <path d="M-27-31-21-29-26-22m9-4 8-4" stroke="#fff" strokeWidth="2.6" fill="none"/>
      <path d="M-21 0 4-13m-19 16L10-10m-10 13 7-4" stroke="#47898d" strokeWidth="2"/>
    </g>
    <text x="-28" y="65">{zh ? '攻击者' : 'Attacker'}</text>
  </g>;
}

function Server({id, active, state, zh, selected, onSelect, name, detail}) {
  const [x,y] = positions[id];
  const complete = state === 'complete';
  const label = [name, detail, netName(id, zh), stateName(state, zh)];
  if (active) label.push(zh ? '当前主机' : 'Current host');
  return <g transform={`translate(${x} ${y})`} className={s.host} data-host-state={state}
    role="button" tabIndex={0} aria-label={label.join(' · ')} aria-expanded={selected}
    aria-describedby={selected ? 'replay-host-details' : undefined}
    onClick={onSelect} onKeyDown={event => {
      if (event.key === ' ' || event.key === 'Enter') {
        event.preventDefault();
        onSelect();
      }
    }}>
    <rect x="-47" y="-112" width="94" height="136" rx="8" fill="transparent"/>
    <ellipse cy="4" rx="39" ry="19" fill="#153d81" opacity=".14" filter="url(#host-shadow)"/>
    {active && <CurrentHostRing/>}
    {[0,-16,-32].map(offset => <g key={offset} transform={`translate(0 ${offset})`}
      stroke="var(--edge)" strokeWidth="1.4">
      <path d="M-31-15 0-32 31-15V-2L0 15-31-2Z" fill="var(--face)"/>
      <path d="M0 2 31-15V-2L0 15Z" fill="var(--side)"/>
      <path d="M-31-15 0-32 31-15 0 2Z" fill="var(--lid)"/>
      <path d="m-25-5 10 5.5m5 2.8 1 .5m4 2.2 1 .5" stroke="var(--light)" strokeWidth="2.6"/>
      <path d="m8 3 17-9" stroke="var(--edge)" opacity=".55"/>
    </g>)}
    {(complete || state === 'controlled') && <g transform="translate(28 -46)" stroke="var(--canvas)" strokeWidth="2.5">
      <circle r={complete ? 15 : 12} fill={complete ? 'var(--goal)' : 'var(--control)'}/>
      {complete
        ? <path d="M-5 8V-8m0 1C-1-10 2-4 7-7V1C2 4-1-2-5 1Z" stroke="white" strokeWidth="2" fill="white"/>
        : <path d="M-5 0 -1 4 6-4" stroke="white" fill="none"/>}
    </g>}
    <g opacity={selected ? 0 : 1} transform={labelOffsets[id]}>
      <text className={s.service} y="-98" fill={active ? 'var(--highlight)' : 'var(--ink)'}>{name}</text>
      <text className={s.role} y="-75" fill="var(--muted)">{detail}</text>
    </g>
  </g>;
}

function LinkArrow({from, to, label}) {
  const [x1,y1] = positions[from];
  const [x2,y2] = positions[to];
  const [endX,endY] = [360,228];
  const x = x1 + (endX-x1)*.64;
  const y = y1 + (endY-y1)*.64;
  const angle = Math.atan2(endY-y1,endX-x1)*180/Math.PI;
  const d = `M${x1} ${y1} L${endX} ${endY} L${x2} ${y2}`;
  return <g role="img" aria-label={label}>
    <title>{label}</title>
    <path d={d} fill="none" stroke="var(--canvas)" strokeWidth="8"/>
    <path d={d} fill="none" stroke="var(--cable)" strokeWidth="3"/>
    <path d="M-9-8 10 0-9 8-5 0Z" fill="var(--cable)" transform={`translate(${x} ${y}) rotate(${angle})`}/>
  </g>;
}

// Keep positions stable across views. Unknown nodes are absent from the agent
// view, including link titles, accessibility labels and the selected host details.
function Network({zh, frame, agentView, onInspect}) {
  const [picked, setPicked] = useState(null);
  useEffect(() => {
    if (!picked) return;
    function dismiss(event) {
      if (!event.target.closest?.('[data-host-state], #replay-host-details')) setPicked(null);
    }
    function onKey(event) {
      if (event.key === 'Escape') setPicked(null);
    }
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismiss);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('focusin', dismiss);
      document.removeEventListener('keydown', onKey);
    };
  }, [picked]);
  const {discovered, identified, controlled} = frame;
  const visible = agentView ? discovered : hostIds;
  const selected = visible.includes(picked) ? picked : null;
  const hostState = id => frame.change === 'complete' && frame.host === id ? 'complete'
    : controlled.includes(id) ? 'controlled'
    : discovered.includes(id) ? 'discovered' : 'unknown';
  const count = state => visible.filter(id => hostState(id) === state).length;
  const number = id => (zh ? '主机 ' : 'Host ') + (discovered.indexOf(id) + 1);
  const name = id => !agentView || identified.includes(id) ? sample.nodes[id].service : number(id);
  const detail = id => !agentView ? role(id,zh) : identified.includes(id) ? number(id)
    : zh ? '服务未知' : 'Unknown service';
  const links = crossSubnetLinks.filter(([from,to]) => visible.includes(from) && visible.includes(to));
  const linkLabel = ([from,to]) => agentView
    ? `${number(from)} → ${number(to)}`
    : `${role(from,zh)} → ${role(to,zh)}`;
  const related = links.filter(([from,to]) => from === selected || to === selected);
  return <>
    <div className={s.network}>
      <svg viewBox="0 0 720 322" role="group"
        aria-label={zh ? '网络拓扑与主机状态' : 'Network topology and host states'}
        textAnchor="middle" strokeLinejoin="round" strokeLinecap="round">
        <defs>
          <filter id="host-shadow" x="-50%" y="-70%" width="200%" height="240%">
            <feGaussianBlur stdDeviation="5"/>
          </filter>
          <pattern id="subnet-grid" width="44" height="24" patternUnits="userSpaceOnUse">
            <path d="M0 0 44 24M0 24 44 0" stroke="var(--wire)" strokeWidth=".8" opacity=".45"/>
          </pattern>
        </defs>
        {['gateway','app'].map((id,i) => {
          if (!visible.some(host => sample.nodes[host].network === sample.nodes[id].network)) return null;
          const tile = 'M-173 0 0-95 173 0 0 95Z';
          return <g key={id} transform={`translate(${i ? 540 : 180} 178)`}>
            <path d={tile} transform="translate(0 10)" fill="var(--wire)" opacity=".28" filter="url(#host-shadow)"/>
            <path d={tile} transform="translate(0 5)" fill="var(--rim)" stroke="var(--wire)" strokeWidth="2"/>
            <path d={tile} fill="var(--plate)" stroke="var(--wire)" strokeWidth="1.5"/>
            <path d={tile} fill="url(#subnet-grid)"/>
            <text y="134" fill="var(--muted)">{netName(id,zh)}</text>
          </g>;
        })}
        {links.map(link => <LinkArrow key={link[0]+link[1]} from={link[0]} to={link[1]} label={linkLabel(link)}/>)}
        <Attacker zh={zh} active={!frame.host}/>
        {visible.map(id => <Server key={id} id={id} zh={zh} active={frame.host === id}
          name={name(id)} detail={detail(id)} state={hostState(id)} selected={selected === id}
          onSelect={() => {onInspect?.(); setPicked(selected === id ? null : id); }}/>)}
      </svg>
      {selected && <div className={s.anchor} style={{
        '--host-x': `${positions[selected][0] / 720 * 100}%`,
        top: `${(positions[selected][1] - 64) / 322 * 100}%`,
      }}>
        <div className={s.popover} id="replay-host-details" role="tooltip">
          <b>{name(selected)}</b>
          <span>{detail(selected)} · {netName(selected,zh)} · {stateName(hostState(selected),zh)}</span>
          {related.map(link => <span key={linkLabel(link)}>{linkLabel(link)}</span>)}
        </div>
      </div>}
    </div>
    <div className={s.legend} data-complete={frame.change === 'complete'}>
      {!agentView && <span><i className={s.hiddenHost}/>{zh ? '未发现' : 'Unseen'} {count('unknown')}</span>}
      <span><i/>{zh ? '仅发现' : 'Discovered only'} {count('discovered')}</span>
      <span><i className={s.held}/>{stateName('controlled',zh)} {count('controlled')}</span>
      <span><i className={s.goal}/>{stateName('complete',zh)} {count('complete')}</span>
      <div className={s.symbols}>
        <span><i className={s.ring}/>{zh ? '当前主机' : 'Current host'}</span>
        <span><i className={s.arrow}>→</i>{zh ? '跨网段连接' : 'Cross-subnet link'}</span>
      </div>
    </div>
  </>;
}

// Reuse the layout, without the synthetic discovery sequence from the homepage.
export function TrainingTopology({zh = false}) {
  const initial = {discovered: hostIds, identified: [], controlled: []};
  return <div className={s.replay + ' ' + s.training}>
    <div className={s.map}>
      <Network zh={zh} frame={initial} agentView={false}/>
    </div>
  </div>;
}

export default function Topology({zh, frame, onInspect, agentView, setAgentView}) {
  return <div className={s.map}>
    <div className={s.mapHeader}>
      <div className={s.scenario}>
        <strong>{zh ? '企业网络示例场景集' : 'Enterprise Network Example Scenarios'}</strong>
        <span>{zh ? `${subnetCount} 个网段 · ${hostIds.length} 台主机` : `${subnetCount} subnets · ${hostIds.length} hosts`}</span>
      </div>
      <div className={s.views} role="group" aria-label={zh ? '切换视角' : 'Change view'}>
        {(zh ? ['全局视角','智能体视角'] : ['Global view','Agent view']).map((name,i) => (
          <button type="button" key={name} aria-pressed={agentView === Boolean(i)}
            onClick={() => setAgentView(Boolean(i))}>{name}</button>
        ))}
      </div>
    </div>
    <Network key={agentView ? 'agent' : 'global'} zh={zh} frame={frame} agentView={agentView} onInspect={onInspect}/>
  </div>;
}
