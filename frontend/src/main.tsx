import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";
import { ensurePwaWorker } from './utils/pwa';

if (import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator) {
  void ensurePwaWorker().catch(() => { /* UI exposes setup errors when notifications are enabled. */ });
}

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);

