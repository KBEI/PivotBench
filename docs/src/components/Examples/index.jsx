import React, {useEffect, useRef, useState} from 'react';
import sample from './homepage-demo.json';
import Topology from './Topology';
import Diagnostics from './Diagnostics';
import RegimeLabel from '../RegimeLabel';
import {regime, settings, stageProgress, stepAt, total} from './replay';
import s from './styles.module.css';

const shapes = {
  check: 'M5 12l5 5L20 7',
  play: 'M6 4v16l13-8z',
  pause: 'M8 5v14m8-14v14',
  next: 'M5 12h14m-6-6 6 6-6 6',
  previous: 'M6 5v14M18 5v14L8 12Z',
  forward: 'M18 5v14M6 5v14l10-7Z',
  reset: 'M3 11a9 9 0 1 1 2 7M3 5v6h6',
};
function Glyph({name, size = 18}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={shapes[name]}/>
  </svg>;
}

function stepDescription(frame, zh) {
  if (!frame.change) return zh ? '已发现 1 台主机，服务未知' : 'One host visible · Service unknown';
  if (frame.change === 'complete') return zh ? '已读取目标 Flag，任务完成' : 'Target flag read · Task complete';
  if (frame.change === 'mismatch') return zh ? '误读诱饵 Flag，任务未完成' : 'Decoy flag read · Task incomplete';
  const changes = {
    discovered: frame.credited ? ['发现新主机', 'Host discovered'] : ['发现额外主机', 'Extra host found'],
    identified: ['识别出服务', 'Service identified'],
    controlled: ['已控制主机', 'Host controlled'],
  };
  const change = changes[frame.change][zh ? 0 : 1];
  const credit = frame.credited ? (zh ? '新增 1 个计分事件' : '+1 event') : (zh ? '无新增计分' : 'No new credit');
  return `${change} · ${credit}`;
}

export default function Examples({zh}) {
  const replayRef = useRef(null);
  const [returnTarget, setReturnTarget] = useState(null);
  const [position, setPosition] = useState(3);
  const [playing, setPlaying] = useState(false);
  const [agent, setAgent] = useState(0);
  const [agentView,setAgentView] = useState(false);
  const {frames: trace, openTool} = settings[agent];
  const step = stepAt(position, trace);
  const current = trace[step];
  const {count} = current;
  const ended = step === trace.length - 1;
  const shortMode = regime(settings[agent], zh).setting;
  const mode = zh ? shortMode : (openTool ? 'Command-line (CLI)' : 'Predefined-action (PA)');
  const hostName = !current.host ? (zh ? '攻击者' : 'Attacker')
    : agentView && !current.identified.includes(current.host) ? '' : sample.nodes[current.host].service;
  const progress = stageProgress(count, zh);
  useEffect(() => {
    if (!playing || ended) return;
    const timer = setTimeout(() => {
      const last = step + 1 === trace.length - 1;
      setPosition(last ? 'end' : step + 1);
      if (last) setPlaying(false);
    }, 2400);
    return () => clearTimeout(timer);
  }, [playing, step, ended, trace.length]);

  function go(n, frames = trace) {
    setPlaying(false);
    setPosition(n === frames.length - 1 ? 'end' : n);
  }
  function changeAgent(i) {
    if (i === agent) return;
    setAgent(i);
    setPlaying(false);
  }
  function inspect(i, n, source) {
    changeAgent(i);
    go(n, settings[i].frames);
    setReturnTarget(source);
    requestAnimationFrame(() => {
      replayRef.current?.querySelector('[aria-current="step"]')?.focus({preventScroll: true});
      replayRef.current?.scrollIntoView({block: 'start'});
    });
  }
  function play() {
    if (ended) setPosition(0);
    setPlaying(!playing);
  }
  const toggleLabel = playing ? (zh ? '暂停' : 'Pause') : ended ? (zh ? '重新播放' : 'Replay') : (zh ? '自动播放' : 'Play');
  const previous = zh ? '上一步' : 'Previous step';
  const next = zh ? '下一步' : 'Next step';
  const result = stepDescription(current, zh);
  const stepLabel = n => zh ? `第 ${n} 步` : `Step ${n}`;
  const activeStage = progress.find(stage => stage.completed < stage.required);
  const firstStep = zh ? '从头播放' : 'Play from start';
  return (
    <section id="examples" className={s.example} aria-labelledby="training-title">
      <h2 id="training-title">{zh ? '评测诊断示例' : 'Evaluation and diagnostics example'}</h2>
      <p>{zh ? '以企业网络示例场景集为例，先比较规则、RL 和 LLM 智能体在预定义动作设置下的表现，再看 LLM 改用命令行后，任务进展有何变化。'
        : 'Using the Enterprise Network Example Scenarios, compare rule-based, RL-based and LLM-based agents using predefined actions (PA). Then see how the LLM agent progresses in the command-line (CLI) setting.'}</p>
      <div className={s.replay} ref={replayRef}>
        <Topology zh={zh} frame={current} onInspect={() => setPlaying(false)}
          agentView={agentView} setAgentView={setAgentView}/>
        <div className={s.trace}>
          <div className={s.agents} role="group" aria-label={zh ? '选择评测模式' : 'Select evaluation regime'}>
            {settings.map((run,i) => {
              const {id, frames} = run;
              const n = stepAt(position, frames);
              const score = frames[n].count;
              const {label} = regime(run, zh);
              const title = zh ? `${label} · ${n}/${frames.length-1} 步 · ${score}/${total} 事件`
                : `${label} · ${n}/${frames.length-1} steps · ${score}/${total} events`;
              return <button key={id} type="button" aria-pressed={agent === i} title={title} aria-label={title}
                onClick={() => changeAgent(i)}>
                <RegimeLabel label={label}/>
                <small>{score}/{total}</small>
              </button>;
            })}
          </div>
          <div className={s.score}>
            <span>{zh ? '已计分事件' : 'Events credited'}</span>
            <span><b>{count}</b> / {total}</span>
          </div>
          {progress.map(stage => {
            const {label,completed,required} = stage;
            const done = completed === required;
            const state = stage === activeStage ? (ended ? 'incomplete' : 'current') : (done ? 'done' : 'pending');
            return <div key={label} className={s.stage} data-state={state}>
              <span className={s.marker} aria-hidden="true">{done && <Glyph name="check" size={13}/>}</span>
              <span>{label}</span>
              <span>{completed} / {required}</span>
            </div>;
          })}
          <div className={s.result} aria-live="polite" aria-atomic="true">
            <div className={s.stepInfo}>
              <b>{stepLabel(`${step}/${trace.length-1}`)}{hostName && ` · ${hostName}`}</b>
              <span className={s.fullMode}>{mode}</span>
              <span className={s.shortMode} title={mode}>{shortMode}</span>
            </div>
            <span className={ended && count < total ? s.fail : undefined} title={result}>{result}</span>
          </div>
        </div>
        <div className={s.player}>
          <div className={s.controls}>
            <button type="button" aria-label={previous} title={previous} disabled={!step} onClick={() => go(step-1)}><Glyph name="previous" size={21}/></button>
            <button type="button" className={s.play} aria-label={toggleLabel} title={toggleLabel} onClick={play}>
              <Glyph name={playing ? 'pause' : 'play'} size={22}/>
            </button>
            <button type="button" aria-label={next} title={next} disabled={ended} onClick={() => go(step+1)}><Glyph name="forward" size={21}/></button>
          </div>
          <div role="group" aria-label={zh ? '跳转到指定步骤' : 'Jump to step'} className={s.steps}>
            {trace.map((frame,i) => {
              const label = i ? stepLabel(i) : (zh ? '初始状态' : 'Initial state');
              return <button type="button" key={i} aria-current={step === i ? 'step' : undefined}
                className={i <= step ? (!i || frame.credited ? s.done : s.skipped) : ''}
                aria-label={label} title={label}
                onClick={() => go(i)}><span/>{i}</button>;
            })}
          </div>
          <button type="button" className={s.restart} onClick={() => { setPosition(0); setPlaying(true); }}>
            <Glyph name="reset"/>{firstStep}
          </button>
        </div>
      </div>
      {returnTarget && <div className={s.guides}>
        <button type="button" onClick={() => {
          returnTarget.focus({preventScroll: true});
          document.getElementById('diagnostics').scrollIntoView({block: 'start'});
          setReturnTarget(null);
        }}>{zh ? '返回诊断' : 'Back to diagnostics'}<Glyph name="next" size={16}/></button>
      </div>}
      <Diagnostics zh={zh} agent={agent} onInspect={inspect}/>
    </section>
  );
}
