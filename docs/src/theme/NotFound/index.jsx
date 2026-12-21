import React from 'react';
import NotFound from '@theme-original/NotFound';
import {NotFoundContext} from '@site/src/notFound';

export default function MissingPage(props) {
  return (
    <NotFoundContext.Provider value={true}>
      <NotFound {...props}/>
    </NotFoundContext.Provider>
  );
}
