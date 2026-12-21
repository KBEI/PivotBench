import {createContext} from 'react';

// A static host may serve the error page at any URL, including nested paths.
export const NotFoundContext = createContext(false);
