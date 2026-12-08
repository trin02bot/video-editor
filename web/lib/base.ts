/** EpisodeOS lives at tubbsmarketing.com/studio (the Tubbs Marketing site forwards /studio here). Keep in step with next.config.mjs. */
export const BASE = "/studio";
/** An in-app path for plain <a href> and location changes (next/link and the router add the base themselves). */
export const here = (path: string) => `${BASE}${path}`;
/** A full link to share outside the app (review links, invites, email redirects). */
export const abs = (path: string) => `${location.origin}${BASE}${path}`;
