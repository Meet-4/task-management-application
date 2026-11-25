import { useEffect } from 'react';

/**
 * Registers the TaskFlow service worker in production builds.
 *
 * Registration is deliberately gated on `import.meta.env.PROD` so neither the
 * dev server nor the Playwright e2e stack ever loads the service worker, and
 * on feature detection (`'serviceWorker' in navigator`) so older browsers and
 * restricted embeds silently skip it.
 */
export function useServiceWorker() {
  useEffect(() => {
    if (!import.meta.env.PROD) {
      return;
    }

    if (!('serviceWorker' in navigator)) {
      return;
    }

    const register = async () => {
      try {
        await navigator.serviceWorker.register('/sw.js', { scope: '/' });
      } catch (error) {
        console.warn('TaskFlow service worker registration failed.', error);
      }
    };

    void register();
  }, []);
}
