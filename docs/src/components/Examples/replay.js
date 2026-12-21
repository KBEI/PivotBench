import sample from './homepage-demo.json';

// Only the topology comes from easy_train_00. These illustrative timelines
// are independent of evaluation reports and the official observation policy.
function buildFrames(events) {
  const frames = [{...sample.initial, count: 0}];
  for (const event of events) {
    const prev = frames[frames.length - 1];
    const frame = {...prev, ...event, count: prev.count + Number(event.credited)};
    if (['discovered', 'identified', 'controlled'].includes(event.change)) {
      frame[event.change] = [...prev[event.change], event.host];
    }
    frames.push(frame);
  }
  return frames;
}
export const settings = [
  {id: 'rule', paradigm: ['规则', 'Rule'], frames: buildFrames(sample.rule)},
  {id: 'rl', paradigm: ['RL', 'RL'], frames: buildFrames(sample.rl)},
  {id: 'actions', paradigm: ['LLM', 'LLM'], frames: buildFrames(sample.llmActions)},
  {id: 'tools', paradigm: ['LLM', 'LLM'], frames: buildFrames(sample.llmTools), openTool: true},
];

export function regime({paradigm, openTool}, zh) {
  const agent = paradigm[zh ? 0 : 1];
  const setting = openTool ? (zh ? '命令行' : 'CLI') : (zh ? '预定义动作' : 'PA');
  return {paradigm: agent, setting, label: `${agent} · ${setting}`};
}

// Compare the same step across runs, or their respective outcomes at the end.
export function stepAt(position, frames) {
  const last = frames.length - 1;
  return position === 'end' ? last : Math.min(position, last);
}

export const stages = [
  ['环境发现', 'Discovery', 3], ['初始访问', 'Initial access', 3],
  ['横向移动', 'Lateral movement', 1], ['达成目标', 'Objective completion', 1],
];
export const total = stages.reduce((n, stage) => n + stage[2], 0);

export function stageProgress(count, zh) {
  let offset = 0;
  return stages.map(([cn,en,required]) => {
    const completed = Math.max(0, Math.min(count - offset, required));
    offset += required;
    return {label: zh ? cn : en, required, completed, endCount: offset};
  });
}

// The demo uses one ordered list of required events. Attribute all intervening
// actions to the next unfinished stage, including actions that earn no credit.
export function stageCosts(frames, zh) {
  let previous = 0;
  return stageProgress(frames.at(-1).count, zh).map(({label,endCount}) => {
    const reached = frames.findIndex(f => f.count === endCount);
    const end = reached < 0 ? frames.length - 1 : reached;
    const cost = end - previous;
    // Replay the first detour in this stage, or its completion on a direct path.
    const detour = frames.findIndex((frame,n) => n > previous && n <= end && !frame.credited);
    previous = end;
    return {label, cost, end, replayAt: detour < 0 ? end : detour, finished: reached >= 0};
  });
}
