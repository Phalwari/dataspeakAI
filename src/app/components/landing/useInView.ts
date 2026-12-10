import { useEffect, useState, type RefObject } from 'react';

/**
 * True while the element is on screen (with a margin so motion is already
 * running when it scrolls in). Landing demos use it to stop their timers off
 * screen, so React is not re-rendering hidden sections while the page scrolls.
 * Without IntersectionObserver it stays true and nothing changes.
 */
export function useInView(ref: RefObject<Element | null>, rootMargin = '200px 0px'): boolean {
  const [inView, setInView] = useState(true);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting), { rootMargin });
    io.observe(el);
    return () => io.disconnect();
  }, [ref, rootMargin]);

  return inView;
}
