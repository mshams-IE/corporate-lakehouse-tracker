import {useReducedMotion as useFramerReducedMotion} from 'framer-motion';

export function useReducedMotion(): boolean {
  return useFramerReducedMotion() ?? false;
}

export const motionStagger = 0.04;
export const motionDuration = 0.2;