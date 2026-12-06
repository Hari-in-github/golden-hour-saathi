import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { DetailsProvider } from "./components/details";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <DetailsProvider>
      <App />
    </DetailsProvider>
  </StrictMode>
);
