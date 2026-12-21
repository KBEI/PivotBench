import React from 'react';
import Paginator from '@theme-original/DocItem/Paginator';
import Footer from '@theme/Footer';

// This slot ends the article column even when a page has no adjacent docs.
export default function DocumentEnd(props) {
  return <>
    <Paginator {...props}/>
    <Footer/>
  </>;
}
