import {useSyncExternalStore} from 'react';

export interface Route {
  shipId?: string;
  /** Highlighted cabin categories, in the order they were picked. */
  categories?: string[];
}

const subscribe = (onChange: () => void) => {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
};

const getHash = () => window.location.hash;

const parse = (hash: string): Route => {
  const [shipId, categories] = hash.replace(/^#\/?/, '').split('/');
  return {
    shipId: shipId ? decodeURIComponent(shipId) : undefined,
    categories: categories ? categories.split(',').filter(Boolean).map(decodeURIComponent) : [],
  };
};

export const routeHref = ({shipId, categories = []}: Route) =>
  shipId
    ? `#/${encodeURIComponent(shipId)}${categories.length ? `/${categories.map(encodeURIComponent).join(',')}` : ''}`
    : '#/';

/**
 * Reads the ship and cabin category from the URL hash (#/hal-ko/VD,VE), so highlighted categories
 * can be shared as a link, the Back button works, and static hosting never sees an unknown path.
 */
export const useHashRoute = (): Route => parse(useSyncExternalStore(subscribe, getHash));

/** Changes the categories without adding a history entry for every pick. */
export const replaceRoute = (route: Route) => {
  window.history.replaceState(null, '', routeHref(route));
  // replaceState doesn't fire hashchange on its own.
  window.dispatchEvent(new HashChangeEvent('hashchange'));
};
