import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import LandingPage from "./landing.jsx";
import Workspace from "./workspace.jsx";
import "./styles.css";

function routeFromLocation() {
  return window.location.pathname === "/workspace" ||
    window.location.hash === "#workspace"
    ? "workspace"
    : "landing";
}

function App() {
  const [route, setRoute] = useState(routeFromLocation);

  useEffect(() => {
    const syncRoute = () => {
      const nextRoute = routeFromLocation();
      const nextPath = nextRoute === "workspace" ? "/workspace" : "/";
      if (window.location.pathname !== nextPath || window.location.hash) {
        window.history.replaceState({}, "", nextPath);
      }
      setRoute(nextRoute);
    };

    syncRoute();
    window.addEventListener("popstate", syncRoute);
    window.addEventListener("hashchange", syncRoute);
    return () => {
      window.removeEventListener("popstate", syncRoute);
      window.removeEventListener("hashchange", syncRoute);
    };
  }, []);

  const navigate = (nextRoute) => {
    const nextPath = nextRoute === "workspace" ? "/workspace" : "/";
    if (window.location.pathname !== nextPath || window.location.hash) {
      window.history.pushState({}, "", nextPath);
    }
    setRoute(nextRoute);
  };

  return route === "workspace" ? (
    <Workspace onNavigateHome={() => navigate("landing")} />
  ) : (
    <LandingPage onStart={() => navigate("workspace")} />
  );
}

createRoot(document.getElementById("root")).render(<App />);