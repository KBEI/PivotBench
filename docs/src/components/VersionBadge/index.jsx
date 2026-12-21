import React from 'react';
import Link from '@docusaurus/Link';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import styles from './styles.module.css';

export default function VersionBadge({name, version, to, className = '', onClick}) {
  const zh = useDocusaurusContext().i18n.currentLocale === 'zh-Hans';
  const text = `v${version}`;
  const classes = `${styles.badge} ${className}`.trim();
  if (!to) return <span className={classes}>{text}</span>;
  const label = `${name} ${text} ${zh ? '更新日志' : 'changelog'}`;
  return <Link className={classes} to={to} title={label} aria-label={label} onClick={onClick}>{text}</Link>;
}
