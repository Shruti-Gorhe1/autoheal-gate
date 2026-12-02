import React, { useEffect, useState, useCallback } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ShieldCheck,
  LayoutList,
  GitBranch,
  Key,
  FlaskConical,
  Activity,
  LogOut,
  Github,
  Mail,
  Building2,
  Cloud,
  LayoutDashboard,
  PackageCheck,
} from 'lucide-react';
import './styles.css';
import { api } from './api.js';
import {
  Dashboard,
  Runs,
  Approvals,
  RunDetail,
  Repositories,
  Settings,
  Demo,
  SystemStatus,
} from './pages.jsx';

// A tiny hash router. The dashboard has five screens; a routing library
// would be pure overhead here.
function useRoute() {
  const [route, setRoute] = useState(window.location.hash.slice(1) || '/');

  useEffect(() => {
    const onChange = () => setRoute(window.location.hash.slice(1) || '/');
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);

  const navigate = useCallback((path) => {
    window.location.hash = path;
  }, []);

  return [route, navigate];
}

const PROVIDER_BUTTONS = [
  { key: 'github', label: 'Continue with GitHub', icon: Github },
  { key: 'google', label: 'Continue with Google', icon: Mail },
  { key: 'microsoft', label: 'Continue with Microsoft', icon: Building2 },
  { key: 'cognito', label: 'Continue with AWS', icon: Cloud },
];

function LoginScreen({ providers }) {
  const redirectTo = window.location.origin + window.location.pathname;
  const configured = PROVIDER_BUTTONS.filter((p) => providers?.[p.key]?.configured);

  return (
    <div className="login-screen">
      <div className="panel login-card">
        <div className="login-signal" />
        <h1 className="login-title">AutoHeal Gate</h1>
        <div className="login-copy">
          Sign in to diagnose failing pipelines, review proposed fixes, and govern what gets
          released.
        </div>

        {configured.length > 0 ? (
          <div className="login-providers">
            {configured.map(({ key, label, icon: Icon }) => (
              <a key={key} className="btn btn-provider" href={api.loginUrl(redirectTo, key)}>
                <Icon size={16} />
                {label}
              </a>
            ))}
          </div>
        ) : (
          <div className="login-copy">
            No sign-in provider is configured yet. Set at least one of
            GITHUB_CLIENT_ID/SECRET, GOOGLE_CLIENT_ID/SECRET, MICROSOFT_CLIENT_ID/SECRET, or
            COGNITO_DOMAIN/CLIENT_ID in backend/.env and restart the backend.
          </div>
        )}
      </div>
    </div>
  );
}

const NAV_ITEMS = [
  { path: '/', label: 'Overview', icon: LayoutDashboard },
  { path: '/runs', label: 'Gate Runs', icon: LayoutList },
  { path: '/repositories', label: 'Repositories', icon: GitBranch },
  { path: '/approvals', label: 'Approvals', icon: PackageCheck },
  { path: '/demo', label: 'Gate Simulator', icon: FlaskConical },
  { path: '/settings', label: 'Credentials', icon: Key },
  { path: '/system', label: 'System', icon: Activity },
];

const PROVIDER_LABEL = { github: 'GitHub', google: 'Google', microsoft: 'Microsoft', cognito: 'AWS' };

function Sidebar({ route, navigate, user, provider, onLogout }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">
          <ShieldCheck size={17} />
        </div>
        <div>
          <div className="brand-name">AutoHeal Gate</div>
          <div className="brand-sub">Release governance</div>
        </div>
      </div>

      <nav className="nav">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = route === item.path || (item.path !== '/' && route.startsWith(item.path));
          return (
            <button
              key={item.path}
              className={`nav-item ${active ? 'active' : ''}`}
              onClick={() => navigate(item.path)}
            >
              <Icon size={16} />
              {item.label}
            </button>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        {user ? (
          <>
            <div className="user-chip">
              {user.avatar_url ? <img src={user.avatar_url} alt="" /> : null}
              <span className="login">@{user.login}</span>
              {provider ? <span className="provider-badge">{PROVIDER_LABEL[provider] || provider}</span> : null}
            </div>
            <button className="nav-item" onClick={onLogout}>
              <LogOut size={16} /> Sign out
            </button>
          </>
        ) : null}
      </div>
    </aside>
  );
}

function App() {
  const [route, navigate] = useRoute();
  const [session, setSession] = useState(null); // null = loading

  useEffect(() => {
    api
      .session()
      .then((result) => setSession(result.body))
      .catch(() => setSession({ authenticated: false }));
  }, []);

  async function logout() {
    await api.logout();
    setSession({ authenticated: false });
  }

  if (session === null) {
    return <div className="empty">Loading…</div>;
  }

  if (!session.authenticated) {
    return <LoginScreen providers={session.providers} />;
  }

  let page;
  if (route === '/' || route === '') {
    page = <Dashboard navigate={navigate} />;
  } else if (route === '/runs') {
    page = <Runs navigate={navigate} />;
  } else if (route === '/approvals') {
    page = <Approvals navigate={navigate} />;
  } else if (route.startsWith('/runs/')) {
    page = <RunDetail runId={route.slice('/runs/'.length)} navigate={navigate} />;
  } else if (route === '/repositories') {
    page = <Repositories />;
  } else if (route === '/settings') {
    page = <Settings />;
  } else if (route === '/demo') {
    page = <Demo />;
  } else if (route === '/system') {
    page = <SystemStatus />;
  } else {
    page = <Dashboard navigate={navigate} />;
  }

  return (
    <div className="app-shell">
      <Sidebar
        route={route}
        navigate={navigate}
        user={session.user}
        provider={session.provider}
        onLogout={logout}
      />
      <main className="content">{page}</main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
