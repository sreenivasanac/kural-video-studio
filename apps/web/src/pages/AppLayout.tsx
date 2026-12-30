import { Tip } from "@lucid/companion-ui";
import { CarFront, Clapperboard, House, Settings as Cog } from "lucide-react";
import { lazy, useEffect } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useMatch } from "react-router-dom";
import { ModelPicker } from "../components/ModelPicker";
import { ThemeToggle } from "../components/ThemeToggle";
import { UploadTray } from "../components/UploadTray";
import { UrlBar } from "../components/UrlBar";
import { JobsProvider } from "../lib/jobs";
import { ModelsProvider } from "../lib/models";
import { useModules } from "../lib/modules";
import { startOffline } from "../lib/offline-audio";
import { PaidProvider } from "../lib/paid";
import { useSession } from "../lib/session";
import { UploadProvider } from "../lib/upload-state";

const CarListen = lazy(() => import("./CarListen"));
const PLACES = [
  { to: "/app", label: "Library", icon: Clapperboard },
  { to: "/app/car", label: "Car Listen", icon: CarFront },
  { to: "/app/settings", label: "Settings", icon: Cog },
];

export default function AppLayout() {
  const { state } = useSession();
  const location = useLocation();
  const inCar = useMatch("/app/car");
  useEffect(() => {
    // Without it Lucid works as before, only not offline.
    startOffline().catch((problem) => console.warn("Lucid can't work offline here:", problem));
  }, []);
  if (state.status === "loading") return <div className="app-wait" role="status"><span className="vh">Loading</span></div>;
  if (state.status === "error") {
    return (
      <main className="app-wait">
        <p>{state.message}</p>
        <button className="btn" onClick={() => window.location.reload()}>Try again</button>
      </main>
    );
  }
  if (state.status === "out") {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (state.status === "offline") {
    return inCar ? (
      <div className="app app-car">
        <Rail car />
        <div className="app-main"><CarListen cutOff /></div>
      </div>
    ) : (
      <main className="app-wait">
        <h1>You're offline</h1>
        <p>The episodes you saved still play in Car Listen.</p>
        <div className="row-acts">
          <Link className="btn" to="/app/car">Open Car Listen</Link>
          <button className="btn" onClick={() => window.location.reload()}>Try again</button>
        </div>
      </main>
    );
  }
  return (
    <ModelsProvider>
      <JobsProvider>
        <PaidProvider>
          <UploadProvider>
            <div className={inCar ? "app app-car" : "app"}>
              <OnlineRail />
              {/* Nothing to paste or pick while driving. */}
              {!inCar && (
                <header className="sbar">
                  <UrlBar />
                  <ModelPicker />
                </header>
              )}
              <div className="app-main">
                <UploadTray />
                <Outlet />
              </div>
            </div>
          </UploadProvider>
        </PaidProvider>
      </JobsProvider>
    </ModelsProvider>
  );
}

const OnlineRail = () => <Rail car={useModules().car} />;

function Rail({ car }: { car: boolean }) {
  const inSettings = useMatch("/app/settings");
  const inCar = useMatch("/app/car");
  // A video belongs to the library, so Library stays lit there.
  const here = inSettings ? "/app/settings" : inCar ? "/app/car" : "/app";
  return (
    <nav className="rail" aria-label="Lucid">
      <Tip text="Home" side="right">
        <Link to="/" aria-label="Home"><House size={18} strokeWidth={1.75} aria-hidden /></Link>
      </Tip>
      {PLACES.filter(({ to }) => car || to !== "/app/car").map(({ to, label, icon: Icon }) => (
        <Tip key={to} text={label} side="right">
          <NavLink
            to={to}
            end={to !== "/app"}
            aria-label={label}
            className={() => (to === here ? "here" : "")}
            aria-current={to === here ? "page" : undefined}
          >
            <Icon size={18} strokeWidth={1.75} aria-hidden />
          </NavLink>
        </Tip>
      ))}
      <ThemeToggle className="rail-end" side="right" />
    </nav>
  );
}
