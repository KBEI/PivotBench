import React, {useEffect, useRef, useState} from 'react';
import Layout from '@theme/Layout';
import Link from '@docusaurus/Link';
import Tabs from '@theme/Tabs';
import TabItem from '@theme/TabItem';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import useBaseUrl from '@docusaurus/useBaseUrl';
import styles from './index.module.css';
import Examples from '../components/Examples';
import RegimeLabel from '../components/RegimeLabel';
import {regime, settings} from '../components/Examples/replay';
import UseCases from '../components/UseCases';

const contactEmail = 'wmjm@std.uestc.edu.cn';

const icons = {
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  expand: 'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5',
  close: 'M5 5l14 14M5 19 19 5',
  copy: 'M8 8h12v13H8zM4 16V3h12',
  tick: 'M4 12l5 5L20 6',
  terminal: 'm4 5 7 7-7 7m9 0h7',
};

function Icon({name, size = 19}) {
  return <svg viewBox="0 0 24 24" width={size} height={size} fill="none" aria-hidden="true"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={icons[name]} />
  </svg>;
}

function PaperFigure({zh}) {
  const dialog = useRef(null);
  const [zoomed, setZoomed] = useState(false);
  const src = useBaseUrl('/img/figure-2.png');
  const alt = zh
    ? '场景与资源输入、任务编译、执行与验证、事件匹配计分和过程诊断'
    : 'Inputs, task compilation, execution and validation, event matching, and diagnostics';
  const caption = zh ? '图 1　PivotBench 评测流程' : 'Figure 1. The PivotBench evaluation workflow';
  const expand = zh ? '放大查看' : 'Enlarge figure';
  const openFigure = () => dialog.current.showModal();
  return (
    <figure className={styles.figure}>
      <button type="button" className={styles.preview} onClick={openFigure} aria-haspopup="dialog" title={expand}>
        <img src={src} width="3200" height="1033" alt={alt} />
      </button>
      <dialog ref={dialog} className={styles.lightbox} aria-label={caption}
        onClick={e => {if (e.target === e.currentTarget) dialog.current.close();}}
        onClose={() => setZoomed(false)}>
        <div className={styles.toolbar}>
          <strong>{caption}</strong>
          <button onClick={() => setZoomed(!zoomed)}>{zoomed ? (zh ? '适应窗口' : 'Fit') : '100%'}</button>
          <button aria-label={zh ? '关闭' : 'Close'} onClick={() => dialog.current.close()}><Icon name="close" /></button>
        </div>
        <div className={styles.canvas}>
          <img src={src} alt={alt} className={zoomed ? styles.full : undefined} />
        </div>
      </dialog>
      <figcaption>
        <button type="button" onClick={openFigure} aria-haspopup="dialog" title={expand} aria-label={caption + ' · ' + expand}>
          {caption}<Icon name="expand" size={15}/>
        </button>
      </figcaption>
    </figure>
  );
}

function Snippet({zh, label, children}) {
  const [status, setStatus] = useState('idle');
  const timeout = useRef();
  const code = useRef(null);
  useEffect(() => () => clearTimeout(timeout.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(children);
      setStatus('copied');
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code.current);
      setStatus('manual');
    }
    clearTimeout(timeout.current);
    timeout.current = setTimeout(() => setStatus('idle'), 2800);
  }
  const messages = zh
    ? {idle: '复制', copied: '已复制', manual: '已选中，请手动复制'}
    : {idle: 'Copy', copied: 'Copied', manual: 'Selected — copy manually'};
  return (
    <div className={styles.snippet}>
      <div className={styles.codeBar}>
        <span><Icon name="terminal" size={17} />{label}</span>
        <button onClick={copy} aria-live="polite">
          <Icon name={status === 'copied' ? 'tick' : 'copy'} size={16} />{messages[status]}
        </button>
      </div>
      <pre tabIndex={0} aria-label={label}><code ref={code}>{children}</code></pre>
    </div>
  );
}

function Features({zh}) {
  const items = [
    ['interfaces', zh ? '统一评测' : 'Unified evaluation',
      zh ? '智能体可以选择预定义动作，也可以使用命令行。两种设置都按同一套事件匹配规则计分。'
        : 'Agents can use predefined actions (PA) or the command line (CLI). Both settings use the same event matching rules.'],
    ['evaluation', zh ? '过程诊断' : 'Process diagnostics',
      zh ? '即使两个智能体都未完成任务，也能从事件记录中看出它们在哪一步出现分歧。'
        : 'Even when two agents fail the same task, comparing event traces stage by stage reveals where their behavior first diverged.'],
    ['scenarios', zh ? '场景扩展' : 'Scenario design',
      zh ? <>浏览<Link to="/docs/collections/enterprise-network-example/">企业网络示例场景集</Link>，或自定义拓扑、交互方式和计分规则，<Link to="/docs/collections/design/">构建新场景集</Link>。</>
        : <>Explore the <Link to="/docs/collections/enterprise-network-example/">Enterprise Network Example Scenarios</Link> or <Link to="/docs/collections/design/">define your own</Link> topology, interactions and scoring rules.</>],
  ];
  return (
    <div className={styles.features} role="group" aria-label={zh ? '核心特性' : 'Key features'}>
      {items.map(([path, title, text]) => (
        <div className={styles.feature} key={path}>
          <h3><Link to={'/docs/' + path + '/'}>{title}</Link></h3>
          <p>{text}</p>
        </div>
      ))}
    </div>
  );
}

function Quickstart({zh}) {
  const examples = {
    rule: ['gym', ['rule.py'],
      zh ? '用五个随机种子运行规则智能体，查看成功率和平均事件完成率。'
        : 'Run the rule-based agent across five seeds and review its success rate and mean event completion.'],
    rl: ['rl', ['train_ppo.py --timesteps 200000 --seed 0', 'eval_ppo.py --model runs/quickstart/ppo/model.zip'],
      zh ? '训练并保存强化学习模型，再用五个随机种子评测模型的表现。'
        : 'Train and save a reinforcement learning model, then evaluate it across five seeds.'],
    actions: ['llm', ['llm_closed_action.py --seeds 42 --max-steps 5'],
      zh ? '设置 OPENAI_MODEL 和 OPENAI_API_KEY 后，最多试跑 5 步预定义动作。'
        : 'Set OPENAI_MODEL and OPENAI_API_KEY to try up to five predefined actions.'],
    tools: ['llm', ['llm_open_tool.py --seeds 42 --max-steps 5'],
      zh ? '设置 OPENAI_MODEL 和 OPENAI_API_KEY 后，最多试跑 5 步模拟工具交互。'
        : 'Set OPENAI_MODEL and OPENAI_API_KEY to try up to five simulated tool interactions.'],
  };
  return (
    <section className={styles.start} id="quickstart" aria-labelledby="start-title">
      <div className={styles.wrap}>
        <div className={styles.startHeading}>
          <h2 id="start-title">{zh ? '快速开始' : 'Quick start'}</h2>
          <Link className={styles.more} to="/docs/quickstart/">
            <span>{zh ? '查看完整快速开始指南' : 'Read the full quick start guide'}</span>
            <span className={styles.shortGuide}>{zh ? '完整指南' : 'Full guide'}</span>
            <Icon name="arrow" />
          </Link>
        </div>
        <p>{zh
          ? '请前往 Releases 下载最新版并解压，在源码根目录运行以下命令，评测示例场景中的智能体。四种模式默认使用模拟后端。'
          : 'Go to Releases to download the latest version and extract it. Run these commands from the project root to evaluate an agent in the example scenario. All four examples use simulated feedback by default.'}</p>
        <Tabs className={styles.tabs}>
          {settings.map(run => {
            const {id} = run;
            const [extra, scripts, description] = examples[id];
            return (
              <TabItem key={id} value={id} label={<RegimeLabel label={regime(run, zh).label}/>}>
                <p className={styles.description}>{description}</p>
                <Snippet zh={zh} label={zh ? '安装与运行' : 'Install and run'}>
                  {['python -m pip install ".[' + extra + ']"',
                    ...scripts.map(script => 'python examples/quickstart/' + script)].join('\n')}
                </Snippet>
              </TabItem>
            );
          })}
        </Tabs>
      </div>
    </section>
  );
}

export default function Home() {
  const {i18n, siteConfig: {customFields: {bibtex}}} = useDocusaurusContext();
  const zh = i18n.currentLocale === 'zh-Hans';
  const emailLink = <a href={`mailto:${contactEmail}`}>{contactEmail}</a>;
  const network = useBaseUrl('/img/network.svg');
  const headline = zh ? '面向网络环境的智能体跨模式评测与诊断框架'
    : 'A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments';
  return (
    <Layout title={zh ? '项目主页' : 'Project home'} description={headline}>
      <main className={styles.home}>
        <header className={styles.hero}>
          <div className={styles.wrap}>
            <div className={styles.copy}>
              <h1>Pivot<span>Bench</span></h1>
              <p>{zh ? <><span>面向网络环境的智能体</span><span>跨模式评测与诊断框架</span></> : headline}</p>
              <div className={styles.actions}>
                <Link to="/docs/quickstart/" className={styles.primary}>
                  {zh ? '快速开始' : 'Quick start'}<Icon name="arrow" size={18} />
                </Link>
                <Link to="/docs/benchmark/" className={styles.secondary}>
                  {zh ? '查看文档' : 'View docs'}
                </Link>
              </div>
            </div>
            <img className={styles.network} src={network} width="576" height="408" alt="" />
          </div>
        </header>
        <div className={`${styles.wrap} ${styles.sections}`}>
          <section className={styles.news} aria-labelledby="news-title">
            <h2 id="news-title">{zh ? '新闻' : 'News'}</h2>
            <div className={styles.newsItem}>
              <time dateTime="2026-12-01">2026.12.01</time>
              <p>{zh ? <>PivotBench 论文获 <strong>AAAI 2027 主技术赛道</strong> 录用。</>
                : <>The PivotBench paper was accepted to the <strong>AAAI 2027 Main Technical Track</strong>.</>}</p>
            </div>
          </section>
          <section id="overview" aria-labelledby="overview-title">
            <h2 id="overview-title">{zh ? '概述' : 'Overview'}</h2>
            {zh ? (
              <p><strong>PivotBench</strong> 是一个面向网络环境的智能体跨模式评测与诊断框架，源于对渗透测试智能体的研究。研究者可以在同一网络任务中比较不同范式的智能体，也可以考察交互方式对同一模型行为的影响。框架记录任务执行过程，支持从任务、阶段和事件三个层次分析智能体的表现。</p>
            ) : (
              <p><strong>PivotBench</strong> is a framework for cross-regime agent evaluation and diagnostics in network environments. It grew out of research on penetration testing agents. Researchers can compare agents from different paradigms on the same network task or study how the interaction setting affects a single model. PivotBench records each run for analysis at the task, stage and event levels.</p>
            )}
            <Features zh={zh} />
            <PaperFigure zh={zh} />
          </section>
          <UseCases zh={zh} />
          <Examples zh={zh} />
        </div>
        <Quickstart zh={zh} />
        <section className={styles.citation} id="citation" aria-labelledby="citation-title">
          <div className={styles.wrap}>
            <h2 id="citation-title">{zh ? '引用与联系' : 'Citation and Contact'}</h2>
            {zh ? (
              <p>在研究中使用 PivotBench 时，请引用相应的软件版本。如有问题或建议，欢迎联系 Mojieming Wei（{emailLink}）。</p>
            ) : (
              <p>If you use PivotBench in your research, please cite the version you used. For questions or feedback, contact Mojieming Wei ({emailLink}).</p>
            )}
            <Snippet zh={zh} label="BibTeX">{bibtex}</Snippet>
          </div>
        </section>
      </main>
    </Layout>
  );
}
