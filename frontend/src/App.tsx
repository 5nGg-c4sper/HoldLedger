import { LoginScreen } from "./components/LoginScreen";
import { Workspace } from "./components/Workspace";
import { useAuthSession } from "./hooks/useAuthSession";

export function App() {
  const session = useAuthSession();

  if (session.status === "loading") {
    return (
      <main className="app-boot">
        <div className="brand-mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <p>正在恢复安全会话</p>
        <i />
      </main>
    );
  }

  if (session.status === "anonymous") {
    return <LoginScreen onLogin={session.login} />;
  }

  return <Workspace user={session.user} onLogout={session.logout} />;
}

