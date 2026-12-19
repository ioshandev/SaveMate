import { FormEvent, useCallback, useEffect, useState } from 'react';
import { api, ApiError, getPassword, setPassword } from './api';

type Health = { bot_token: boolean; admin_password: boolean; database: boolean };
type Stats = {
  users: number; active_7d: number; processed: number; favorites: number;
  daily: { date: string; count: number }[];
  platforms: { platform: string; count: number }[];
};
type BotInfo = { username: string; webhook_url: string; pending: number; last_error: string | null };
type User = {
  id: number; username: string | null; first_name: string | null; last_name: string | null;
  language: string; total_processed: number; registered_at: string; last_activity: string | null;
};
type Entry = {
  id: number; user_id: number; platform: string | null; file_name: string | null;
  original_url: string | null; result_status: string; created_at: string;
};

const TABS = ['Overview', 'Users', 'Activity'] as const;

// SQLite returns UTC without a zone, PostgreSQL includes one.
const date = (value: string | null) =>
  value ? new Date(/[Z+]/.test(value) ? value : `${value.replace(' ', 'T')}Z`).toLocaleString() : '–';

function useLoad<T>(path: string, onExpired: () => void) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const reload = useCallback(() => {
    setError('');
    api<T>(path).then(setData).catch((e: ApiError) => (e.status === 401 ? onExpired() : setError(e.message)));
  }, [path, onExpired]);
  useEffect(reload, [reload]);
  return { data, error, reload };
}

function Status({ error, loading }: { error: string; loading: boolean }) {
  if (error) return <p className="alert" role="alert">{error}</p>;
  return loading ? <p className="muted">Loading…</p> : null;
}

function Login({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api<Health>('health').then(setHealth).catch((e: ApiError) => setError(e.message));
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api('stats', 'GET', value);
      setPassword(value);
      onDone();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>SaveMate</h1>
      <p className="muted">Sign in with your admin password.</p>
      {health && !health.admin_password && (
        <p className="alert">
          No password is set yet. In Vercel, open Settings → Environment Variables, add
          <code> ADMIN_PASSWORD</code>, then redeploy.
        </p>
      )}
      <form onSubmit={submit}>
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" required
          value={value} onChange={(e) => setValue(e.target.value)} />
        <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      {error && <p className="alert" role="alert">{error}</p>}
    </main>
  );
}

function BotPanel({ onExpired }: { onExpired: () => void }) {
  const { data, error, reload } = useLoad<BotInfo>('bot', onExpired);
  const [message, setMessage] = useState('');
  const connected = data?.webhook_url === `${location.origin}/api/webhook`;

  async function connect() {
    setMessage('Connecting…');
    try {
      await api('setup-webhook', 'POST');
      setMessage('Bot connected. Send /start to it in Telegram.');
      reload();
    } catch (e) {
      setMessage((e as ApiError).message);
    }
  }

  return (
    <section>
      <h2>Telegram bot</h2>
      <Status error={error} loading={!data} />
      {data && (
        <>
          <p>
            <a href={`https://t.me/${data.username}`} target="_blank" rel="noreferrer">@{data.username}</a>{' '}
            {connected ? 'is connected to this site.' : 'is not connected to this site yet.'}
          </p>
          {data.last_error && <p className="alert">Last Telegram error: {data.last_error}</p>}
          <button onClick={connect}>{connected ? 'Reconnect bot' : 'Connect bot'}</button>
        </>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

function Overview({ onExpired }: { onExpired: () => void }) {
  const { data, error } = useLoad<Stats>('stats', onExpired);
  const { data: health } = useLoad<Health>('health', onExpired);
  const max = Math.max(1, ...(data?.daily.map((d) => d.count) ?? []));

  return (
    <>
      {health && !health.database && (
        <p className="alert">
          No database is configured, so data will be lost. Add <code>DATABASE_URL</code> in Vercel and redeploy.
        </p>
      )}
      <BotPanel onExpired={onExpired} />
      <Status error={error} loading={!data} />
      {data && (
        <>
          <dl className="totals">
            {([['Users', data.users], ['Active in 7 days', data.active_7d],
              ['Links processed', data.processed], ['Favorites', data.favorites]] as const).map(([label, n]) => (
              <div key={label}><dt>{label}</dt><dd>{n.toLocaleString()}</dd></div>
            ))}
          </dl>
          <section>
            <h2>Links in the last 14 days</h2>
            <div className="bars">
              {data.daily.map((d) => (
                <div key={d.date} title={`${d.date}: ${d.count}`}>
                  <span style={{ height: `${(d.count / max) * 100}%` }} />
                  <small>{d.date.slice(8)}</small>
                </div>
              ))}
            </div>
          </section>
          <section>
            <h2>Platforms</h2>
            {data.platforms.length === 0 && <p className="muted">No links yet.</p>}
            <ul>
              {data.platforms.map((p) => <li key={p.platform}><span>{p.platform}</span><b>{p.count}</b></li>)}
            </ul>
          </section>
        </>
      )}
    </>
  );
}

function Users({ onExpired }: { onExpired: () => void }) {
  const [page, setPage] = useState(0);
  const { data, error } = useLoad<{ total: number; items: User[] }>(`users?page=${page}`, onExpired);
  return (
    <section>
      <h2>Users {data && `(${data.total})`}</h2>
      <Status error={error} loading={!data} />
      {data && (data.total === 0 ? <p className="muted">No one has started the bot yet.</p> : (
        <>
          <div className="scroll">
            <table>
              <thead><tr><th>Name</th><th>Telegram ID</th><th>Language</th><th>Links</th><th>Joined</th><th>Last seen</th></tr></thead>
              <tbody>
                {data.items.map((u) => (
                  <tr key={u.id}>
                    <td>{[u.first_name, u.last_name].filter(Boolean).join(' ') || '–'} {u.username && <span className="muted">@{u.username}</span>}</td>
                    <td>{u.id}</td><td>{u.language}</td><td>{u.total_processed}</td>
                    <td>{date(u.registered_at)}</td><td>{date(u.last_activity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span>Page {page + 1} of {Math.ceil(data.total / 20)}</span>
            <button disabled={(page + 1) * 20 >= data.total} onClick={() => setPage(page + 1)}>Next</button>
          </p>
        </>
      ))}
    </section>
  );
}

function Activity({ onExpired }: { onExpired: () => void }) {
  const { data, error, reload } = useLoad<Entry[]>('history', onExpired);
  return (
    <section>
      <h2>Recent activity</h2>
      <button onClick={reload}>Refresh</button>
      <Status error={error} loading={!data} />
      {data && (data.length === 0 ? <p className="muted">No activity yet.</p> : (
        <div className="scroll">
          <table>
            <thead><tr><th>Time</th><th>User</th><th>Platform</th><th>Title</th><th>Status</th></tr></thead>
            <tbody>
              {data.map((e) => (
                <tr key={e.id}>
                  <td>{date(e.created_at)}</td><td>{e.user_id}</td><td>{e.platform ?? '–'}</td>
                  <td>{e.original_url?.startsWith('http')
                    ? <a href={e.original_url} target="_blank" rel="noreferrer">{e.file_name || e.original_url}</a>
                    : e.file_name ?? '–'}</td>
                  <td>{e.result_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

export default function App() {
  const [signedIn, setSignedIn] = useState(() => Boolean(getPassword()));
  const [tab, setTab] = useState<(typeof TABS)[number]>('Overview');
  const signOut = useCallback(() => {
    setPassword('');
    setSignedIn(false);
  }, []);

  if (!signedIn) return <Login onDone={() => setSignedIn(true)} />;

  const Page = { Overview, Users, Activity }[tab];
  return (
    <>
      <header>
        <strong>SaveMate</strong>
        <nav>
          {TABS.map((t) => (
            <button key={t} aria-current={t === tab ? 'page' : undefined} onClick={() => setTab(t)}>{t}</button>
          ))}
        </nav>
        <button onClick={signOut}>Sign out</button>
      </header>
      <main><Page onExpired={signOut} /></main>
    </>
  );
}
