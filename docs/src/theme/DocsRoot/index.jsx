import React from 'react';
import renderRoutes from '@docusaurus/renderRoutes';
import {useActiveDocContext} from '@docusaurus/plugin-content-docs/client';
import {HtmlClassNameProvider, ThemeClassNames} from '@docusaurus/theme-common';
import Layout from '@theme/Layout';
import NotFound from '@theme/NotFound';

export default function DocsRoot({route}) {
  // The docs router also matches unknown descendants. Use the same error
  // layout and language menu as a missing URL outside the documentation.
  const {activeDoc} = useActiveDocContext();
  if (!activeDoc) return <NotFound/>;

  return (
    <HtmlClassNameProvider className={ThemeClassNames.wrapper.docsPages}>
      <Layout noFooter>{renderRoutes(route.routes)}</Layout>
    </HtmlClassNameProvider>
  );
}
