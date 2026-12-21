import React from 'react';
import {regime, settings, stageCosts, total} from './replay';
import s from './diagnostics.module.css';

function summarize(zh) {
  return settings.map(run => {
    const {frames} = run;
    const last = frames.at(-1);
    return {
      ...regime(run, zh),
      steps: frames.length - 1,
      success: last.change === 'complete',
      rate: 100 * last.count / total,
      stages: stageCosts(frames,zh),
    };
  });
}

const summaries = [summarize(true), summarize(false)];

export default function Diagnostics({zh, agent, onInspect}) {
  const runs = summaries[zh ? 0 : 1];
  const maxCost = Math.max(...runs.flatMap(run => run.stages.map(stage => stage.cost)));
  const [rule,rl] = runs;
  const lead = rule.stages[1].end - rl.stages[1].end;
  const title = zh ? '过程诊断' : 'Process diagnostics';
  return <div id="diagnostics" className={s.diagnostics} role="region" aria-label={title}>
    <div className={s.heading}>
      <h3>{title}</h3>
      <span>{zh ? '各阶段步数 · 点击数字回看操作' : 'Steps per stage · Select a count to replay the action'}</span>
    </div>
    <p className={s.insight}>
      {zh ? <>规则和 RL 都在第 <strong>{rule.steps} 步</strong>完成任务。RL 在前两个阶段共少用 {lead} 步，随后在横向移动时多花了 {lead} 步检查缓存诱饵。</>
        : <>Rule and RL both finished in <strong>{rule.steps} steps</strong>. RL saved {lead} steps across the first two stages, then spent {lead} extra steps checking the decoy cache during lateral movement.</>}
    </p>
    <table className={s.comparison} aria-label={zh ? '任务结果与各阶段步数' : 'Task outcomes and steps per stage'}>
      <colgroup span={1}/>
      <colgroup span={3}/>
      <colgroup span={1}/>
      <thead>
        <tr>
          <th scope="row">{zh ? '交互设置' : 'Interaction setting'}</th>
          <th scope="colgroup" colSpan={3} data-active={agent < 3}>{rule.setting}</th>
          <th scope="colgroup" data-active={agent === 3}>{runs[3].setting}</th>
        </tr>
        <tr>
          <th scope="row">{zh ? '智能体范式' : 'Agent paradigm'}</th>
          {runs.map((run,i) => <th key={run.label} scope="col" data-active={i === agent}>
            {run.paradigm}
          </th>)}
        </tr>
      </thead>
      <tbody>
        <tr>
          <th scope="row">{zh ? '任务结果' : 'Outcome'}</th>
          {runs.map(({label,steps,success}) => <td key={label}>
            <span className={s.outcome}>
              <b className={success ? s.pass : s.fail}>{success ? (zh ? '成功' : 'Success') : (zh ? '失败' : 'Failed')}</b>
              <span>{steps} {zh ? '步' : 'steps'}</span>
            </span>
          </td>)}
        </tr>
        <tr>
          <th scope="row">{zh ? '事件完成率' : 'Event completion'}</th>
          {runs.map(({label,rate}) => <td key={label}>{rate}%</td>)}
        </tr>
      </tbody>
      <tbody className={s.stages}>
        {rule.stages.map(({label},row) => <tr key={label}>
          <th scope="row">{label}</th>
          {runs.map((run,i) => {
            const {cost,finished,replayAt} = run.stages[row];
            const description = [run.label, label, zh ? `${cost} 步` : `${cost} step${cost === 1 ? '' : 's'}`,
              !finished && (zh ? '未完成' : 'Incomplete'),
              zh ? `回放第 ${replayAt} 步` : `Replay step ${replayAt}`].filter(Boolean).join(' · ');
            return <td key={run.label}>
              <button type="button" title={description} aria-label={description} data-finished={finished}
                onClick={e => onInspect(i,replayAt,e.currentTarget)}>
                <span className={s.bar} aria-hidden="true"><i style={{width: `${cost / maxCost * 100}%`}}/></span>
                <span>{cost}</span>
              </button>
            </td>;
          })}
        </tr>)}
      </tbody>
    </table>
  </div>;
}
