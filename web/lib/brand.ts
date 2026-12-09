/** The app's name and contact details, in one place. Renaming the app is a one-line change here. */
export const APP_NAME = "EpisodeOS";
export const APP_TAGLINE = "AI multicam editing for podcasts and TV shows.";
export const POWERED_BY = "Tubbs Marketing";
export const SUPPORT_EMAIL = "trinitytubbs2@gmail.com";

/** Where people choose a plan and pay (Stripe Checkout on the Tubbs Marketing site). */
export const PRICING_URL = "https://www.tubbsmarketing.com/video-editing#pricing";
/** Stripe's customer portal login link (Stripe dashboard → Settings → Billing → Customer portal). Optional. */
export const BILLING_PORTAL_URL = process.env.NEXT_PUBLIC_STRIPE_PORTAL_URL || "";
