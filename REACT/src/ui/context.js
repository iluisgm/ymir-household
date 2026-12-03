/* What every view and component needs, handed down once by App.jsx:
   ui       -- the dashboard state (skin, theme, view, month, filters...)
   set      -- merge a patch into it
   vm       -- the shared core's computeVM() for this state
   data     -- the raw financial.json
   M        -- this skin's motion presets (motion.js)
   actions  -- navigation, theme and skin changes with their transitions */

import { createContext, useContext } from 'react';

export const UICtx = createContext(null);
export const useUI = () => useContext(UICtx);
