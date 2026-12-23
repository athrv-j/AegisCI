import type { Variants, Transition } from 'framer-motion'
import gsap from 'gsap'

/** Shared AegisCI easing & transition curves */
export const AEGIS_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1]

export const AEGIS_TRANSITION: Transition = {
  duration: 0.55,
  ease: AEGIS_EASE,
}

/** Reusable Framer Motion variants */
export const fadeUpVariants: Variants = {
  hidden: { opacity: 0, y: 18 },
  visible: {
    opacity: 1,
    y: 0,
    transition: AEGIS_TRANSITION,
  },
}

export const staggerContainerVariants: Variants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: {
      staggerChildren: 0.08,
    },
  },
}

/** Reusable GSAP entrance helper */
export function animateReveal(targets: gsap.TweenTarget, delay = 0) {
  return gsap.fromTo(
    targets,
    { opacity: 0, y: 20 },
    {
      opacity: 1,
      y: 0,
      duration: 0.65,
      delay,
      ease: 'power3.out',
      stagger: 0.08,
    }
  )
}
