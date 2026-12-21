import React, {useContext} from 'react';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import Dropdown from '@theme-original/NavbarItem/DropdownNavbarItem';
import {NotFoundContext} from '@site/src/notFound';

export default function DropdownNavbarItem({items, ...props}) {
  const missing = useContext(NotFoundContext);
  const {i18n: {localeConfigs}, siteConfig} = useDocusaurusContext();
  if (!missing) return <Dropdown {...props} items={items}/>;

  // Keep the theme's labels, active locale and mobile menu. An unknown path
  // has no translation, so each language leads to its own configured home.
  const links = items.map(item => {
    const locale = Object.values(localeConfigs).find(c => c.htmlLang === item.lang);
    if (!locale) return item;
    const prefix = locale.url === siteConfig.url ? 'pathname://' : locale.url;
    return {...item, to: prefix + locale.baseUrl, autoAddBaseUrl: false};
  });
  return <Dropdown {...props} items={links}/>;
}
