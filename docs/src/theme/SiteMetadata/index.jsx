import React from 'react';
import {useLocation} from '@docusaurus/router';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import SiteMetadata from '@theme-original/SiteMetadata';

export default function Metadata(props) {
  const {pathname} = useLocation();
  const {siteConfig: {baseUrl}} = useDocusaurusContext();
  // The generated error file is not a content route. With trailing slashes,
  // the theme otherwise advertises non-existent /404.html/ language variants.
  if (pathname === baseUrl + '404.html') return null;
  return <SiteMetadata {...props}/>;
}
