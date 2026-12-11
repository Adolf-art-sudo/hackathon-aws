import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/atkinson-hyperlegible/400.css";
import "@fontsource/noto-nastaliq-urdu/400.css";
import "./styles.css";
import App from "./App.jsx";
import HelperScreen from "./pages/HelperScreen.jsx";

const isHelper = window.location.pathname.replace(/\/+$/, "") === "/helper";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    {isHelper ? <HelperScreen /> : <App />}
  </StrictMode>,
);
