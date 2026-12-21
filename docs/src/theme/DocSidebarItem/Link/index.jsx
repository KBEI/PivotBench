import React from 'react';
import VersionBadge from '@site/src/components/VersionBadge';
import LinkItem from '@theme-original/DocSidebarItem/Link';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import useBaseUrl from '@docusaurus/useBaseUrl';
import styles from './styles.module.css';

function CollectionHeader({entry, item, onItemClick, ...props}) {
  const zh = useDocusaurusContext().i18n.currentLocale === 'zh-Hans';
  const logo = useBaseUrl('/img/mark.svg');
  const name = zh && entry.nameZh ? entry.nameZh : entry.name;
  const official = entry.source === 'official';
  const back = {...item, label: zh ? '返回场景集目录' : 'Back to catalog', className: styles.back};
  return (
    <>
      <LinkItem {...props} item={back} onItemClick={onItemClick}/>
      <li className={styles.identity}>
        {official
          ? <img src={logo} alt="" width="32" height="32"/>
          : <span className={styles.initial} aria-hidden="true">{name.slice(0, 1)}</span>}
        <div>
          <strong>{name}</strong>
          <div className={styles.meta}>
            <VersionBadge name={name} version={entry.version} to={entry.changelog}
              onClick={() => onItemClick?.({...item, href: entry.changelog})}/>
            <span className={styles.badge}>{official ? (zh ? '官方' : 'Official') : (zh ? '社区' : 'Community')}</span>
          </div>
        </div>
      </li>
    </>
  );
}

export default function DocSidebarItemLink(props) {
  const {collections} = useDocusaurusContext().siteConfig.customFields;
  const id = props.item.customProps?.collectionId;
  if (!id) return <LinkItem {...props}/>;
  const entry = collections.find(collection => collection.id === id);
  return <CollectionHeader {...props} entry={entry}/>;
}
