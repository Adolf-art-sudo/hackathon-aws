import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/atkinson-hyperlegible/400.css";
import "@fontsource/noto-nastaliq-urdu/400.css";
import "./styles.css";
import App from "./App.jsx";
import HelperScreen from "./pages/HelperScreen.jsx";
import LoginScreen from "./pages/LoginScreen.jsx";
import { getSession, toLogin } from "./session.js";

// Screen choice only: every API call is authorised server-side by role.
function route() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/login") return <LoginScreen />;
  const session = getSession();
  if (!session) {
    toLogin(path);
    return null;
  }
  if (path === "/helper") return <HelperScreen session={session} />;
  if (session.role !== "owner") {
    window.location.replace("/helper");
    return null;
  }
  return <App session={session} />;
}

createRoot(document.getElementById("root")).render(<StrictMode>{route()}</StrictMode>);
