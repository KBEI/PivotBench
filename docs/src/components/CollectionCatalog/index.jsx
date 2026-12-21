import React, {useState} from 'react';
import Link from '@docusaurus/Link';
import useBaseUrl from '@docusaurus/useBaseUrl';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import VersionBadge from '../VersionBadge';
import styles from './styles.module.css';

const icons = {
  search: <><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></>,
  arrow: <path d="M4 12h16m-7-7 7 7-7 7"/>,
  plus: <path d="M5 12h14M12 5v14"/>,
  box: <path d="M3 7 12 2l9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10"/>,
  layers: <path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>,
  instances: <path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>,
  check: <><circle cx="12" cy="12" r="10" fill="currentColor" stroke="none"/><path d="m7 12 3 3 7-7" stroke="var(--ifm-background-surface-color)"/></>,
};

function Icon({name}) {
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{icons[name]}</svg>;
}

function Collection({item, zh}) {
  const logo = useBaseUrl('/img/mark.svg');
  const official = item.source === 'official';
  const name = zh && item.nameZh ? item.nameZh : item.name;
  return (
    <div className={styles.card}>
      <div className={styles.identity}>
        {official ? <img width="38" height="38" src={logo} alt="" /> : <Icon name="box"/>}
        <div>
          <strong>
            <Link className={styles.details} to={item.path}>{name}</Link>
            {official && <Icon name="check"/>}
          </strong>
          <div className={styles.id}>
            {item.id}
            <VersionBadge name={name} version={item.version} to={item.changelog}/>
          </div>
        </div>
        <span className={styles.badge}>{official ? (zh ? '官方' : 'Official') : (zh ? '社区' : 'Community')}</span>
      </div>
      <div className={styles.summary}>{item.summary[zh ? 'zh' : 'en']}</div>
      <div className={styles.tags}>{item.tags.map(tag => <span key={tag}>{tag}</span>)}</div>
      <div className={styles.stats}>
        <span><Icon name="box"/><b>{item.scenarios}</b>{zh ? '场景' : 'scenarios'}</span>
        <span><Icon name="layers"/><b>{item.suites}</b>{zh ? '套件' : 'suites'}</span>
        <span><Icon name="instances"/><b>{item.instances}</b>{zh ? '任务实例' : 'instances'}</span>
        <span className={styles.more}>{zh ? '查看详情' : 'View details'}<Icon name="arrow"/></span>
      </div>
    </div>
  );
}

export default function CollectionCatalog() {
  const {i18n, siteConfig: {customFields: {collections}}} = useDocusaurusContext();
  const zh = i18n.currentLocale === 'zh-Hans';
  const [query, setQuery] = useState('');
  const [source, setSource] = useState('all');
  const filters = {all: zh ? '全部' : 'All', official: zh ? '官方' : 'Official', community: zh ? '社区' : 'Community'};
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches = collections.filter(item => {
    const text = [item.id, item.name, item.nameZh, item.source, filters[item.source], 'v' + item.version, ...item.tags, ...Object.values(item.summary)].join(' ').toLowerCase();
    return terms.every(term => text.includes(term));
  });
  const bySource = key => matches.filter(item => key === 'all' || item.source === key);
  const results = bySource(source);
  const placeholder = zh ? '搜索名称、标签或版本' : 'Search by name, tag or version';
  const noCommunity = source === 'community' && !collections.some(item => item.source === 'community');
  return (
    <div className={styles.catalog}>
      <p>
        {zh ? '从下方选择场景集查看任务和套件。已有本地副本时，可以直接' : 'Choose a collection below to explore its tasks and suites. With a local copy, you can '}
        <Link to="/docs/collections/loading/">{zh ? '加载场景集' : 'load a collection'}</Link>
        {zh ? '。准备设计新任务时，先看' : '. For a new task, start with '}
        <Link to="/docs/collections/design/">{zh ? '场景集设计' : 'collection design'}</Link>{zh ? '。' : '.'}
      </p>
      <div className={styles.top}>
        <label className={styles.search}>
          <Icon name="search"/>
          <input type="search" value={query} aria-label={placeholder} placeholder={placeholder}
            onChange={e => setQuery(e.target.value)}/>
        </label>
        <Link className={styles.publish} to="/docs/collections/design/">
          <Icon name="plus"/>{zh ? '创建场景集' : 'Create a collection'}
        </Link>
      </div>
      <div className={styles.filters} role="group" aria-label={zh ? '场景集来源' : 'Collection source'}>
        {Object.entries(filters).map(([key, label]) =>
          <button key={key} type="button" aria-pressed={source === key} onClick={() => setSource(key)}>
            {label} <span>{bySource(key).length}</span>
          </button>)}
      </div>
      <div aria-live="polite">
        {results.map(item => <Collection key={item.id} item={item} zh={zh}/>)}
        {!results.length && <div className={styles.empty}>
          <Icon name={noCommunity ? 'layers' : 'search'}/>
          <strong>{noCommunity ? (zh ? '暂未收录社区场景集' : 'No community collections yet')
            : (zh ? '没有符合条件的场景集' : 'No matching collections')}</strong>
          {noCommunity && <Link to="/docs/collections/contribute/">{zh ? '了解如何收录' : 'Read the listing criteria'}</Link>}
          <button type="button" onClick={() => {setQuery(''); setSource('all');}}>
            {zh ? '显示全部场景集' : 'Show all collections'}
          </button>
        </div>}
      </div>
      <Link to="/docs/collections/contribute/">{zh ? '贡献已有场景集' : 'Contribute an existing collection'}</Link>
    </div>
  );
}
