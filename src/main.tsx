  import { createRoot } from "react-dom/client";
  import App from "./app/App.tsx";
  import "./styles/index.css";
  import { installVitePreloadErrorHandler } from "./app/utils/lazyWithRetry";

  installVitePreloadErrorHandler();

  createRoot(document.getElementById("root")!).render(<App />);