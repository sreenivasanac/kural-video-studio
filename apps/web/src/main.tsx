import "@fontsource-variable/sora/wght.css";
import "@fontsource-variable/public-sans/wght.css";
import "@fontsource/fira-code/latin-400.css";
import "@fontsource/noto-sans-tamil/tamil-400.css";
import "@fontsource/noto-sans-tamil/tamil-600.css";
import "@fontsource/noto-sans-devanagari/devanagari-400.css";
import "@fontsource/noto-sans-devanagari/devanagari-600.css";
import "./app.css";
import { TipProvider } from "@lucid/companion-ui";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { SessionProvider } from "./lib/session";
import { ToastProvider } from "./lib/toast";
import Home from "./pages/Home";
import Login from "./pages/Login";

// Visitors to the homepage don't download the signed-in app.
const AppLayout = lazy(() => import("./pages/AppLayout"));
const Library = lazy(() => import("./pages/Library"));
const VideoPage = lazy(() => import("./pages/VideoPage"));
const Settings = lazy(() => import("./pages/Settings"));

const wait = <div className="app-wait" role="status"><span className="vh">Loading</span></div>;

function NotFound() {
  return (
    <main className="app-wait">
      <h1>That page doesn't exist</h1>
      <Link className="btn" to="/">Go to the homepage</Link>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Search boxes and filters live in the address, so the address must update as fast as a person types. */}
    <BrowserRouter useTransitions={false}>
      <SessionProvider>
        <ToastProvider>
          <TipProvider>
            <Suspense fallback={wait}>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/login" element={<Login />} />
                <Route path="/app" element={<AppLayout />}>
                  <Route index element={<Library />} />
                  <Route path="v/:id" element={<VideoPage />} />
                  <Route path="settings" element={<Settings />} />
                </Route>
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </TipProvider>
        </ToastProvider>
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
);
