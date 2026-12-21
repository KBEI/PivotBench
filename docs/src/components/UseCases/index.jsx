import React from 'react';
import Link from '@docusaurus/Link';
import useCases from './useCases.json';
import s from './styles.module.css';

function Arrow() {
  return <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 12h16m-7-7 7 7-7 7"/>
  </svg>;
}

function Rack({x, y, units = 2}) {
  return (
    <g transform={`translate(${x} ${y})`}>
      {Array.from({length: units}, (_, i) => (
        <g key={i} transform={`translate(0 ${-14 * i})`}>
          <path d="M-23-12 0-25 23-12V0L0 13-23 0Z" fill="var(--paper)"/>
          <path d="M0 1 23-12V0L0 13Z" fill="var(--side)"/>
          <path d="M-23-12 0 1"/>
          <path d="m-19-4 8 4.5" className={s.route}/>
          <circle cx="-5" cy="4" r="1.25" fill="currentColor" stroke="none"/>
          <path d="m4 3 15-8.5M4 7l15-8.5" className={s.detail}/>
        </g>
      ))}
      <path d="m-11 0 11-6 11 6-11 6Z" transform={`translate(0 ${2 - 14 * units})`} className={s.detail}/>
    </g>
  );
}

function Console({x, y}) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path d="M-15-10-18-43-15-45 23-23 26 10 23 12Z" fill="var(--side)"/>
      <path d="M-15-10-18-43 20-21 23 12Z" fill="var(--paper)"/>
      <path d="M-11-12-13-35 16-18 18 5Z" className={s.detail}/>
      <path d="m-7-24 5 7-5 1m9 4 8 4.5" className={s.route}/>
      <path d="M-30-1-15-10 23 12V16L8 25-30 3Z" fill="var(--side)"/>
      <path d="M-30-1-15-10 23 12 8 21Z" fill="var(--paper)"/>
      <path d="M8 21v4m-30-27 7-4 28 16-7 4Zm7 4 7-4m1 9 7-4m1 9 7-4" className={s.detail}/>
    </g>
  );
}

function TaskSketch({kind}) {
  return (
    <div className={s.art}>
      <svg viewBox="0 0 200 110" fill="none" aria-hidden="true" stroke="currentColor"
        strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round">
        {kind === 'network' && <>
          <path d="M9 70 100 18 191 70 130 105M9 70l61 35M100 4v100" className={s.guide}/>
          <path d="M42 73 100 40 161 75" className={s.route}/>
          <path d="M46 70 100 101 156 69" className={s.detail} strokeDasharray="4 4"/>
          <ellipse cx="100" cy="101" rx="4" ry="2.4" fill="var(--paper)"/>
          <Console x={43} y={73}/>
          <Rack x={100} y={46}/>
          <Rack x={160} y={78}/>
        </>}
        {kind === 'diagnosis' && <>
          <path d="m12 68 74-42 67 38-74 42Zm12 24 126-72M49 11v83" className={s.guide}/>
          <path d="M49 62 96 89 148 59" className={s.detail}/>
          <ellipse cx="96" cy="89" rx="4" ry="2.4" fill="var(--paper)"/>
          <Rack x={49} y={68} units={3}/>
          <g transform="translate(124 46)">
            <path d="m21 21 12 12"/>
            <path d="m34 27 22 22-7 7-22-22Z" fill="var(--side)"/>
            <path d="m34 33 17 17" className={s.detail}/>
            <circle r="32" fill="var(--paper)"/>
            <circle r="27" className={s.detail}/>
            <path d="M-32 0h6M0-32v6M32 0h-6M0 32v-6M-21 0h42M0-21v42" className={s.guide}/>
            <path d="M-21 3h8l5-8 6 19 6-29 6 18h11" className={s.route}/>
          </g>
        </>}
        {kind === 'routing' && <>
          <path d="M8 53 100 1 192 53 100 105ZM100 1v104M7 53h186" className={s.guide}/>
          <path d="M40 53 100 19 160 53" className={s.detail} strokeDasharray="4 4"/>
          <path d="M40 53 100 87 160 53" className={s.route}/>
          <ellipse cx="100" cy="19" rx="4" ry="2.4" fill="var(--paper)"/>
          <Rack x={40} y={54}/>
          <Rack x={160} y={54}/>
          <g transform="translate(100 69)">
            <path d="M-32 0 0-18 32 0v15L0 33-32 15Z" fill="var(--paper)"/>
            <path d="M0 18 32 0v15L0 33Z" fill="var(--side)"/>
            <path d="M-32 0 0 18"/>
            <path d="m-27 7 5 3v5l-5-3Zm9 5 5 3v5l-5-3Zm9 5 5 3v5l-5-3ZM6 20l20-11M6 25l20-11" className={s.detail}/>
            <path d="M-15-1 1-10h-6M15 1-1 10h6" className={s.route}/>
          </g>
        </>}
        {kind === 'access' && <>
          <path d="M9 74 100 22 191 74M39 88l19 11m84 0 19-11M100 4v102" className={s.guide}/>
          <path d="M40 74 100 40 160 74" className={s.detail}/>
          <path d="M43 73 100 105 157 73" className={s.detail} strokeDasharray="4 4"/>
          <Console x={40} y={72}/>
          <Rack x={160} y={76}/>
          <g transform="translate(100 46)">
            <path d="M0-34q12 10 26 11V-3Q26 21 0 35-26 21-26-3v-20Q-12-24 0-34Z" fill="var(--paper)"/>
            <path d="M0-27Q9-20 20-18V-3Q20 16 0 28-20 16-20-3v-15Q-9-20 0-27Z" className={s.detail}/>
            <path d="m-11-1 8 8 15-17" stroke="var(--route)" strokeWidth="3"/>
          </g>
        </>}
      </svg>
    </div>
  );
}

export default function UseCases({zh}) {
  const lang = zh ? 'zh' : 'en';
  return (
    <section className={s.useCases} id="use-cases" aria-labelledby="use-cases-title">
      <div className={s.heading}>
        <h2 id="use-cases-title">{zh ? '应用场景' : 'Use Cases'}</h2>
        <div className={s.links}>
          <Link to="/docs/scenarios/">{zh ? '浏览场景集' : 'Browse collections'}<Arrow/></Link>
          <Link to="/docs/collections/design/">{zh ? '创建场景集' : 'Create a collection'}<Arrow/></Link>
        </div>
      </div>
      <div className={s.tasks}>
        {useCases.map(item => (
          <div key={item.kind} className={s.task}>
            <TaskSketch kind={item.kind}/>
            <h3>{item[lang][0]}</h3>
            <p>{item[lang][1]}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
