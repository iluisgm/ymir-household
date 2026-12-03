import React from 'react';
import { createRoot } from 'react-dom/client';
import { MotionGlobalConfig } from 'framer-motion';
import './theme.css';
import './ui/ui.css';
import App from './App.jsx';

// ?still shows every animation at its end state: for screenshots, and for
// checking the layout in a tab the browser keeps in the background (a hidden
// tab gets so few frames that animations crawl).
if (new URLSearchParams(location.search).has('still')) {
  MotionGlobalConfig.skipAnimations = true;
  document.documentElement.classList.add('x-still');
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
