import React, { useEffect, useRef, useState } from 'react';
import MarkdownMessage from './MarkdownMessage.jsx';
import {
  cancelOrder,
  clearCart,
  createEvalToken,
  getCart,
  getMe,
  getOrder,
  getPreferences,
  listOrders,
  login,
  placeOrder,
  previewOrder,
  setPreference,
  deletePreference,
  signup,
  streamAgentChat,
  streamOrderStatus,
  updateProfile,
} from './api.js';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const DIETS = ['veg', 'jain', 'eggetarian', 'nonveg'];
const PREF_KEYS = [
  'favorite_cuisine',
  'spice_preference',
  'preferred_budget',
  'max_eta_minutes',
  'disliked_ingredients',
];
const QUICK_PROMPTS = [
  'Suggest a good veg restaurant near me',
  'What should I eat right now?',
  'Bhai 300 ke andar kuch spicy veg bhejo, peanut mat daalna',
  'Show me the menu of Chaat Hub 1',
  'Add one safe dish under 250 to my cart',
  'Preview my order',
];

const ORDER_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];
const currency = (n) => `₹${Number(n || 0).toFixed(0)}`;
const timeLabel = (ts) => (ts ? new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '');
const UI_SESSION_KEY = 'twiggy_session_ui';

function loadSessionUi(tok) {
  if (!tok || typeof window === 'undefined') return { messages: [], trace: [], preview: null };
  try {
    const raw = sessionStorage.getItem(UI_SESSION_KEY);
    if (!raw) return { messages: [], trace: [], preview: null };
    const parsed = JSON.parse(raw);
    if (parsed?.token !== tok) return { messages: [], trace: [], preview: null };
    return {
      messages: Array.isArray(parsed.messages)
        ? parsed.messages.filter((m) => m?.content && String(m.content).trim())
        : [],
      trace: Array.isArray(parsed.trace) ? parsed.trace : [],
      preview: parsed.preview || null,
    };
  } catch {
    return { messages: [], trace: [], preview: null };
  }
}

export default function App() {
  // Session / profile
  const [token, setToken] = useState(() => sessionStorage.getItem('twiggy_token') || '');
  const [profile, setProfile] = useState(null);
  const [diet, setDiet] = useState('veg');
  const [allergens, setAllergens] = useState('peanut');
  const [city, setCity] = useState('Bengaluru');
  const [budget, setBudget] = useState('500');
  const [starting, setStarting] = useState(false);

  // M1 real account + editable profile
  const [authMode, setAuthMode] = useState('eval'); // eval | signup | login
  const [authNotice, setAuthNotice] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [address, setAddress] = useState('');
  const [editingProfile, setEditingProfile] = useState(false);
  const [mobileTab, setMobileTab] = useState('chat'); // chat | cart | trace | prefs

  // Chat
  const [messages, setMessages] = useState(() => loadSessionUi(token).messages);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [statusText, setStatusText] = useState('');
  const [error, setError] = useState('');
  const abortRef = useRef(null);
  const chatEndRef = useRef(null);
  const traceSeq = useRef(
    loadSessionUi(token).trace.reduce((mx, t) => Math.max(mx, Number(t?.id) || 0), 0)
  );

  // Bonus: voice ordering (speech-in + speech-out, browser Web Speech API)
  const [listening, setListening] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const recognitionRef = useRef(null);
  const autoSpeakRef = useRef(false);
  const voiceSupported =
    typeof window !== 'undefined' &&
    ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window);
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;

  // Tools / cart / order
  const [trace, setTrace] = useState(() => loadSessionUi(token).trace);
  const [cart, setCart] = useState({ items: [], subtotal: 0 });
  const [preview, setPreview] = useState(() => loadSessionUi(token).preview);
  const [order, setOrder] = useState(null);
  const [orderLive, setOrderLive] = useState(false);
  const [cartBusy, setCartBusy] = useState(false);
  const orderStreamRef = useRef(null);

  // G2 preference memory
  const [preferences, setPreferences] = useState([]);
  const [prefKey, setPrefKey] = useState('favorite_cuisine');
  const [prefValue, setPrefValue] = useState('');
  const [prefBusy, setPrefBusy] = useState(false);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, busy]);

  // Persist active session chat/trace/preview across page refreshes in this tab.
  useEffect(() => {
    if (!token) return;
    try {
      const cleanMsgs = messages.filter((m) => m?.content && String(m.content).trim());
      sessionStorage.setItem(UI_SESSION_KEY, JSON.stringify({ token, messages: cleanMsgs, trace, preview }));
    } catch {
      /* ignore quota errors */
    }
  }, [token, messages, trace, preview]);

  // G3: live order status streaming.
  function stopOrderStream() {
    orderStreamRef.current?.abort();
    orderStreamRef.current = null;
    setOrderLive(false);
  }

  function startOrderStream(orderId, tok) {
    stopOrderStream();
    setOrderLive(true);
    orderStreamRef.current = streamOrderStatus({
      token: tok,
      orderId,
      onEvent: (ev) => {
        if (ev.type === 'order_status' && ev.order) {
          setOrder(ev.order);
        } else if (ev.type === 'done') {
          setOrderLive(false);
        } else if (ev.type === 'error') {
          setError(ev.message || 'Order tracking error');
          setOrderLive(false);
        }
      },
      onError: (err) => {
        setError(err.message);
        setOrderLive(false);
      },
    });
  }

  function applyOrderSnapshot(snapshot, tok) {
    if (!snapshot) return;
    setOrder(snapshot);
    if (snapshot.is_terminal || snapshot.status === 'CANCELLED' || snapshot.status === 'DELIVERED') {
      stopOrderStream();
    } else {
      startOrderStream(snapshot.id ?? snapshot.order_id, tok);
    }
  }

  useEffect(() => () => {
    orderStreamRef.current?.abort();
    recognitionRef.current?.abort?.();
    if (typeof window !== 'undefined' && window.speechSynthesis) window.speechSynthesis.cancel();
  }, []);

  // Restore an existing token in this browser tab.
  useEffect(() => {
    if (!token) {
      stopOrderStream();
      return;
    }
    stopOrderStream();
    (async () => {
      try {
        const p = await getMe(token);
        setProfile(p);
        setDiet(p.diet || 'veg');
        setAllergens((p.allergens || []).join(', '));
        setCity(p.city || 'Bengaluru');
        setBudget(p.default_budget ? String(p.default_budget) : '');
        setEmail(p.email || '');
        setAddress(p.address_text || '');
        setCart(await getCart(token));
        setPreferences((await getPreferences(token)).preferences || []);
        const orders = await listOrders(token);
        if (orders.length) applyOrderSnapshot(orders[0], token);
      } catch {
        sessionStorage.removeItem('twiggy_token');
        sessionStorage.removeItem(UI_SESSION_KEY);
        setToken('');
        setProfile(null);
      }
    })();
  }, [token]);

  async function startSession() {
    setError('');
    setAuthNotice('');
    setStarting(true);
    try {
      const allergenList = allergens
        .split(',')
        .map((a) => a.trim().toLowerCase())
        .filter(Boolean);
      const payload = {
        diet,
        allergens: allergenList,
        city,
        ...(budget ? { budget: Number(budget) } : {}),
      };
      const res = await createEvalToken(payload);
      sessionStorage.removeItem(UI_SESSION_KEY);
      sessionStorage.setItem('twiggy_token', res.token);
      setToken(res.token);
      setProfile(await getMe(res.token));
      setCart(await getCart(res.token));
      setPreferences((await getPreferences(res.token)).preferences || []);
      setMessages([]);
      setTrace([]);
      setPreview(null);
      stopOrderStream();
      setOrder(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setStarting(false);
    }
  }

  async function handleAuthSubmit(e) {
    e?.preventDefault();
    setError('');
    setAuthNotice('');
    setStarting(true);
    try {
      if (authMode === 'signup') {
        const allergenList = allergens.split(',').map((a) => a.trim().toLowerCase()).filter(Boolean);
        await signup({
          email: email.trim(),
          password,
          diet,
          allergens: allergenList,
          city,
          address_text: address.trim(),
          default_budget: Number(budget) || 500,
        });
        setPassword('');
        setAuthMode('login');
        setAuthNotice('Account created! Please log in with your email and password.');
        return;
      }
      const res = await login(email.trim(), password);
      sessionStorage.removeItem(UI_SESSION_KEY);
      sessionStorage.setItem('twiggy_token', res.token);
      setToken(res.token);
      setPassword('');
      setMessages([]);
      setTrace([]);
      setPreview(null);
      stopOrderStream();
      setOrder(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setStarting(false);
    }
  }

  async function saveProfile(e) {
    e?.preventDefault();
    if (!token) return;
    setCartBusy(true);
    setError('');
    try {
      const allergenList = allergens.split(',').map((a) => a.trim().toLowerCase()).filter(Boolean);
      const updated = await updateProfile(token, {
        diet,
        allergens: allergenList,
        city,
        address_text: address.trim(),
        ...(budget ? { default_budget: Number(budget) } : {}),
      });
      setProfile(updated);
      setCart(await getCart(token));
      setEditingProfile(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  function startNewSession() {
    stopOrderStream();
    sessionStorage.removeItem('twiggy_token');
    sessionStorage.removeItem(UI_SESSION_KEY);
    setToken('');
    setProfile(null);
    setMessages([]);
    setTrace([]);
    setPreview(null);
    setOrder(null);
    setCart({ items: [], subtotal: 0 });
    setPreferences([]);
    setEditingProfile(false);
    setPassword('');
    setError('');
  }

  function speakText(text) {
    if (!ttsSupported || !text) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      const hasHindi = /[\u0900-\u097F]/.test(text) || /\b(bhai|haan|nahi|karo|bhejo|mat|andar|kuch|abhi|khana)\b/i.test(text);
      utter.lang = hasHindi ? 'hi-IN' : 'en-IN';
      utter.rate = 1;
      window.speechSynthesis.speak(utter);
    } catch {
      /* speech synthesis unavailable */
    }
  }

  function stopListening() {
    recognitionRef.current?.abort?.();
    recognitionRef.current = null;
    setListening(false);
  }

  function toggleListening() {
    if (listening) {
      stopListening();
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setError('Voice input is not supported in this browser. Try Chrome or Edge.');
      return;
    }
    setError('');
    const recognition = new SR();
    recognition.lang = 'en-IN';
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      let transcript = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        transcript += event.results[i][0].transcript;
      }
      setDraft(transcript.trim());
      const last = event.results[event.results.length - 1];
      if (last?.isFinal) {
        const finalText = transcript.trim();
        setListening(false);
        recognitionRef.current = null;
        if (finalText) sendMessage(finalText);
      }
    };
    recognition.onerror = (event) => {
      if (event.error !== 'aborted' && event.error !== 'no-speech') {
        setError(`Voice input error: ${event.error}`);
      }
      setListening(false);
      recognitionRef.current = null;
    };
    recognition.onend = () => {
      setListening(false);
      recognitionRef.current = null;
    };
    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  }

  async function sendMessage(text) {
    const content = (text ?? draft).trim();
    if (!content || !token || busy) return;

    setError('');
    setDraft('');
    setBusy(true);
    setStatusText('Thinking...');

    const cleanHistory = messages
      .filter((m) => m.content && m.content.trim())
      .map(({ role, content: textContent }) => ({ role, content: textContent }));
    const history = [...cleanHistory, { role: 'user', content }];
    const assistantId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: 'user', content },
      { id: assistantId, role: 'assistant', content: '' },
    ]);

    const handleEvent = (ev) => {
      switch (ev.type) {
        case 'status':
          setStatusText(ev.message || 'Working...');
          break;
        case 'tool_call': {
          const id = ++traceSeq.current;
          setTrace((prev) => [
            ...prev,
            { id, name: ev.name, arguments: ev.arguments || {}, ok: null, result: null },
          ]);
          setStatusText(`Calling ${ev.name}...`);
          break;
        }
        case 'tool_result':
          setTrace((prev) => {
            const idx = [...prev].reverse().findIndex((t) => t.name === ev.name && t.ok === null);
            if (idx === -1) return prev;
            const realIdx = prev.length - 1 - idx;
            const copy = [...prev];
            copy[realIdx] = { ...copy[realIdx], ok: ev.ok, result: ev.result };
            return copy;
          });
          if (ev.name === 'preview_order' && ev.ok) setPreview(ev.result);
          if (['add_to_cart', 'update_cart_item', 'clear_cart'].includes(ev.name) && ev.ok) {
            setPreview(null);
          }
          if (['place_order', 'cancel_order', 'track_order'].includes(ev.name) && ev.ok && ev.result?.status) {
            applyOrderSnapshot(ev.result, token);
          }
          if (ev.name === 'place_order' && ev.ok) {
            setPreview(null);
            getPreferences(token).then((p) => setPreferences(p.preferences || [])).catch(() => {});
          }
          break;
        case 'order_status':
          if (ev.order) applyOrderSnapshot(ev.order, token);
          break;
        case 'preferences':
          setPreferences(ev.preferences || []);
          break;
        case 'assistant_delta':
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + (ev.delta || '') } : m))
          );
          break;
        case 'assistant_message':
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, content: ev.content || '' } : m))
          );
          if (autoSpeakRef.current && ev.content) speakText(ev.content);
          break;
        case 'cart':
          setCart(ev.cart);
          if (!ev.cart?.items?.length) setPreview(null);
          break;
        case 'error':
          setError(ev.message || 'Agent error');
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId && !m.content ? { ...m, content: `⚠️ ${ev.message}` } : m
            )
          );
          break;
        default:
          break;
      }
    };

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamAgentChat({
        token,
        messages: history,
        onEvent: handleEvent,
        signal: controller.signal,
      });
    } catch (e) {
      if (e.name !== 'AbortError') setError(e.message);
    } finally {
      setStatusText('');
      setBusy(false);
      abortRef.current = null;
    }
  }

  async function doPreview() {
    if (!token) return;
    setCartBusy(true);
    setError('');
    try {
      setPreview(await previewOrder(token));
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  async function doPlace() {
    if (!preview || !token) return;
    let budgetConfirmed = false;
    if (preview.requires_budget_confirmation) {
      budgetConfirmed = window.confirm(
        `This order is ${currency(preview.subtotal)}, above ₹2000. Confirm high-value order?`
      );
      if (!budgetConfirmed) return;
    }
    setCartBusy(true);
    setError('');
    try {
      const placed = await placeOrder(token, preview.confirmation_id, budgetConfirmed);
      applyOrderSnapshot(placed, token);
      setPreview(null);
      setCart(await getCart(token));
      setPreferences((await getPreferences(token)).preferences || []);
      const orderId = placed.id ?? placed.order_id;
      const restLabel = placed.restaurant_name ? ` from **${placed.restaurant_name}**` : '';
      const etaLabel = placed.eta_minutes != null ? `, ETA ~${placed.eta_minutes} min` : '';
      const confirmMsg = (
        `Order confirmed and placed! ✅\n`
        + `- Order ID: \`${orderId}\`\n`
        + `- Status: **${placed.status}**\n`
        + `- Total: ${currency(placed.total)}${etaLabel}${restLabel}`
      );
      const now = Date.now();
      setMessages((prev) => [
        ...prev,
        { id: `u-${now}`, role: 'user', content: 'Yes, I confirmed the order (Place Order button).' },
        { id: `a-${now + 1}`, role: 'assistant', content: confirmMsg },
      ]);
      if (autoSpeakRef.current) speakText(`Order confirmed and placed! Status is ${placed.status}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  async function doClearCart() {
    if (!token) return;
    setCartBusy(true);
    setError('');
    try {
      await clearCart(token);
      setCart(await getCart(token));
      setPreview(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  async function doTrack() {
    const orderId = order?.id ?? order?.order_id;
    if (!token || !orderId) return;
    setCartBusy(true);
    setError('');
    try {
      applyOrderSnapshot(await getOrder(token, orderId), token);
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  async function doCancel() {
    const orderId = order?.id ?? order?.order_id;
    if (!token || !orderId) return;
    setCartBusy(true);
    setError('');
    try {
      applyOrderSnapshot(await cancelOrder(token, orderId), token);
    } catch (e) {
      setError(e.message);
    } finally {
      setCartBusy(false);
    }
  }

  async function savePreference(e) {
    e.preventDefault();
    if (!token || !prefValue.trim()) return;
    let value;
    if (prefKey === 'preferred_budget' || prefKey === 'max_eta_minutes') {
      value = Number(prefValue);
    } else if (prefKey === 'disliked_ingredients') {
      value = prefValue.split(',').map((s) => s.trim()).filter(Boolean);
    } else {
      value = prefValue.trim();
    }
    setPrefBusy(true);
    setError('');
    try {
      await setPreference(token, prefKey, value);
      setPreferences((await getPreferences(token)).preferences || []);
      setPrefValue('');
    } catch (err) {
      setError(err.message);
    } finally {
      setPrefBusy(false);
    }
  }

  async function removePreference(key) {
    if (!token) return;
    setPrefBusy(true);
    setError('');
    try {
      await deletePreference(token, key);
      setPreferences((p) => p.filter((x) => x.key !== key));
    } catch (err) {
      setError(err.message);
    } finally {
      setPrefBusy(false);
    }
  }

  function stopStream() {
    abortRef.current?.abort();
  }

  return (
    <div className={`app ${token ? 'has-session' : ''}`}>
      <header className="topbar">
        <div className="brand">
          <span className="brand-icon">🧞</span>
          <div>
            <h1>Twiggy Genie</h1>
            <p>Order food from any AI assistant over MCP</p>
          </div>
        </div>
        <div className="topbar-actions">
          {token ? (
            <>
              <span className="badge badge-live">● Session active</span>
              <button className="btn btn-ghost" onClick={startNewSession}>
                New session
              </button>
            </>
          ) : (
            <span className="badge">No session yet</span>
          )}
        </div>
      </header>

      {!token ? (
        <main className="onboarding">
          <div className="card onboarding-card">
            <h2>Start your Genie session</h2>
            <div className="auth-tabs">
              {[
                ['eval', 'Quick eval'],
                ['signup', 'Sign up'],
                ['login', 'Log in'],
              ].map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  className={`auth-tab ${authMode === mode ? 'active' : ''}`}
                  onClick={() => { setAuthMode(mode); setError(''); setAuthNotice(''); }}
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="muted">
              {authMode === 'eval'
                ? 'We create a fresh eval user token with your diet, allergens, city and budget. All guardrails are enforced by the backend.'
                : authMode === 'signup'
                  ? 'Create an account with an editable profile and delivery address. Your password is hashed with bcrypt.'
                  : 'Log in with your account email and password to reuse your saved profile, cart, orders and preferences.'}
            </p>
            <form onSubmit={authMode === 'eval' ? (e) => { e.preventDefault(); startSession(); } : handleAuthSubmit}>
              {authMode !== 'eval' && (
                <div className="form-grid">
                  <label>
                    Email
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                    />
                  </label>
                  <label>
                    Password
                    <input
                      type="password"
                      required
                      minLength={authMode === 'signup' ? 6 : 1}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                    />
                  </label>
                  {authMode === 'signup' && (
                    <label className="full-span">
                      Delivery address
                      <input
                        required
                        minLength={3}
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                        placeholder="12 Baner Road, Pune"
                      />
                    </label>
                  )}
                </div>
              )}
              {authMode !== 'login' && (
                <div className="form-grid">
                  <label>
                    Diet
                    <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                      {DIETS.map((d) => (
                        <option key={d} value={d}>{d}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    City
                    <select value={city} onChange={(e) => setCity(e.target.value)}>
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Allergens <span className="muted">(comma separated)</span>
                    <input
                      value={allergens}
                      onChange={(e) => setAllergens(e.target.value)}
                      placeholder="peanut, gluten"
                    />
                  </label>
                  <label>
                    Budget (₹) <span className="muted">{authMode === 'signup' ? '(required)' : '(optional)'}</span>
                    <input
                      type="number"
                      min="1"
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      placeholder="500"
                    />
                  </label>
                </div>
              )}
              <button className="btn btn-primary btn-lg" type="submit" disabled={starting}>
                {starting
                  ? 'Working...'
                  : authMode === 'eval' ? 'Start Genie →' : authMode === 'signup' ? 'Create account →' : 'Log in →'}
              </button>
              {authNotice && <p className="success-box">{authNotice}</p>}
              {error && <p className="error-box">{error}</p>}
            </form>
          </div>
        </main>
      ) : (
        <main className="workspace">
          <aside className="profile-strip">
            {!editingProfile ? (
              <>
                <div className="profile-item"><strong>Account</strong><span>{profile?.email || 'Eval session'}</span></div>
                <div className="profile-item"><strong>Diet</strong><span>{profile?.diet}</span></div>
                <div className="profile-item"><strong>City</strong><span>{profile?.city}</span></div>
                <div className="profile-item"><strong>Address</strong><span>{profile?.address_text || 'City center'}</span></div>
                <div className="profile-item">
                  <strong>Allergens</strong>
                  <span>{profile?.allergens?.length ? profile.allergens.join(', ') : 'none'}</span>
                </div>
                <div className="profile-item">
                  <strong>Budget</strong>
                  <span>{profile?.default_budget ? currency(profile.default_budget) : '—'}</span>
                </div>
                <button type="button" className="btn btn-ghost small-btn" onClick={() => setEditingProfile(true)}>
                  Edit profile
                </button>
              </>
            ) : (
              <form className="profile-edit" onSubmit={saveProfile}>
                <label>
                  Diet
                  <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                    {DIETS.map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </label>
                <label>
                  City
                  <select value={city} onChange={(e) => setCity(e.target.value)}>
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </label>
                <label>
                  Allergens
                  <input value={allergens} onChange={(e) => setAllergens(e.target.value)} placeholder="peanut, gluten" />
                </label>
                <label>
                  Address
                  <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="12 Baner Road" />
                </label>
                <label>
                  Budget (₹)
                  <input type="number" min="1" value={budget} onChange={(e) => setBudget(e.target.value)} />
                </label>
                <div className="profile-edit-actions">
                  <button className="btn btn-primary small-btn" type="submit" disabled={cartBusy}>Save profile</button>
                  <button className="btn btn-ghost small-btn" type="button" onClick={() => setEditingProfile(false)}>Cancel</button>
                </div>
              </form>
            )}
          </aside>

          {error && <div className="error-banner">{error}</div>}

          <nav className="mobile-tabs" aria-label="Workspace panels">
            {[
              ['chat', '💬 Chat'],
              ['cart', `🛒 Cart${cart.item_count ? ` (${cart.item_count})` : order ? ' •' : ''}`],
              ['trace', `🔧 Tools (${trace.length})`],
              ['prefs', `🧠 Memory (${preferences.length})`],
            ].map(([tab, label]) => (
              <button
                key={tab}
                type="button"
                className={`mobile-tab ${mobileTab === tab ? 'active' : ''}`}
                onClick={() => setMobileTab(tab)}
              >
                {label}
              </button>
            ))}
          </nav>

          <div className={`columns mobile-tab-${mobileTab}`}>
            {/* Chat */}
            <section className="card chat-card">
              <div className="card-head">
                <h2>Genie chat</h2>
                <span className="muted small">SSE stream · tool calling · voice + Hinglish</span>
              </div>
              <div className="messages">
                {messages.length === 0 && (
                  <div className="empty-state">
                    <div className="empty-emoji">🍜</div>
                    <h3>What are you craving?</h3>
                    <p className="muted">Try one of these or type your own request.</p>
                    <div className="chips">
                      {QUICK_PROMPTS.map((q) => (
                        <button key={q} className="chip" onClick={() => sendMessage(q)}>
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {messages.map((m) => (
                  <div key={m.id} className={`msg msg-${m.role}`}>
                    <div className="msg-label">{m.role === 'user' ? 'You' : 'Genie'}</div>
                    <div className="msg-body">
                      {m.role === 'assistant'
                        ? (m.content ? <MarkdownMessage content={m.content} /> : (busy ? '…' : ''))
                        : m.content}
                    </div>
                  </div>
                ))}
                {busy && statusText && <div className="status-line">⏳ {statusText}</div>}
                <div ref={chatEndRef} />
              </div>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  sendMessage();
                }}
              >
                <textarea
                  rows="2"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      sendMessage();
                    }
                  }}
                  placeholder="Ask Genie to find food, add to cart, preview or place an order..."
                  disabled={busy}
                />
                <div className="composer-actions">
                  <span className="muted small">
                    {listening ? 'Listening… speak now' : 'Enter to send · Shift+Enter for newline'}
                  </span>
                  <div className="composer-buttons">
                    <button
                      type="button"
                      className={`btn btn-ghost small-btn ${autoSpeak ? 'btn-active' : ''}`}
                      onClick={() => {
                        const next = !autoSpeakRef.current;
                        autoSpeakRef.current = next;
                        setAutoSpeak(next);
                        if (!next && ttsSupported) window.speechSynthesis.cancel();
                      }}
                      title={ttsSupported ? 'Read Genie replies aloud' : 'Speech output not supported in this browser'}
                      disabled={!ttsSupported}
                    >
                      {autoSpeak ? '🔊 Voice on' : '🔇 Read aloud'}
                    </button>
                    <button
                      type="button"
                      className={`btn btn-ghost small-btn ${listening ? 'btn-active mic-live' : ''}`}
                      onClick={toggleListening}
                      title={voiceSupported ? 'Voice input' : 'Voice input not supported in this browser'}
                      disabled={busy || !voiceSupported}
                    >
                      {listening ? '⏹ Stop mic' : '🎙 Speak'}
                    </button>
                    {busy ? (
                      <button type="button" className="btn btn-ghost" onClick={stopStream}>
                        Stop
                      </button>
                    ) : (
                      <button type="submit" className="btn btn-primary" disabled={!draft.trim()}>
                        Send
                      </button>
                    )}
                  </div>
                </div>
              </form>
            </section>

            {/* Tool trace */}
            <section className="card trace-card">
              <div className="card-head">
                <h2>Tool-call trace</h2>
                <span className="muted small">{trace.length} calls</span>
              </div>
              <div className="trace-list">
                {trace.length === 0 ? (
                  <p className="muted empty-hint">
                    Every tool call Genie makes will appear here with arguments and results.
                  </p>
                ) : (
                  trace.map((t) => (
                    <details key={t.id} className="trace-item" open={t.ok === false}>
                      <summary>
                        <span className={`tool-badge ${t.ok === false ? 'tool-err' : t.ok ? 'tool-ok' : 'tool-run'}`}>
                          {t.ok === false ? '✗' : t.ok ? '✓' : '…'}
                        </span>
                        <code>{t.name}</code>
                      </summary>
                      <div className="trace-body">
                        <div className="trace-label">Arguments</div>
                        <pre>{JSON.stringify(t.arguments, null, 2)}</pre>
                        {t.result !== null && (
                          <>
                            <div className="trace-label">Result</div>
                            <pre>{JSON.stringify(t.result, null, 2)}</pre>
                          </>
                        )}
                      </div>
                    </details>
                  ))
                )}
              </div>
            </section>

            {/* Cart, orders & preference memory */}
            <div className="side-column">
            <section className="card cart-card">
              <div className="card-head">
                <h2>Live cart</h2>
                <button
                  className="btn btn-ghost small-btn"
                  onClick={doClearCart}
                  disabled={cartBusy || !cart.items?.length}
                >
                  Clear
                </button>
              </div>
              <div className="cart-items">
                {!cart.items?.length ? (
                  <p className="muted empty-hint">Your cart is empty. Ask Genie to add a dish.</p>
                ) : (
                  cart.items.map((item) => (
                    <div key={item.dish_id} className="cart-item">
                      <div>
                        <div className="cart-item-name">{item.dish_name}</div>
                        <div className="muted small">
                          {item.restaurant_name} · {item.quantity} × {currency(item.unit_price)}
                        </div>
                      </div>
                      <strong>{currency(item.line_total)}</strong>
                    </div>
                  ))
                )}
              </div>
              <div className="cart-total">
                <span>Subtotal</span>
                <strong>{currency(cart.subtotal)}</strong>
              </div>

              <div className="cart-actions">
                <button
                  className="btn btn-secondary"
                  onClick={doPreview}
                  disabled={cartBusy || !cart.items?.length}
                >
                  Preview order
                </button>
              </div>

              {preview && Boolean(cart.items?.length) && (
                <div className="preview-box">
                  <div className="preview-title">Order preview</div>
                  <div className="muted small">
                    {preview.restaurant_name} · ETA {preview.eta_minutes} min · {currency(preview.subtotal)}
                  </div>
                  <div className="muted small mono">confirmation: {preview.confirmation_id}</div>
                  {preview.budget_warning && <div className="warning-box">{preview.budget_warning}</div>}
                  <button className="btn btn-primary" onClick={doPlace} disabled={cartBusy}>
                    Yes, place order
                  </button>
                </div>
              )}

              {order && (
                <div className="order-box">
                  <div className="order-head">
                    <div className="preview-title">Order {order.id ?? order.order_id}</div>
                    {orderLive ? (
                      <span className="live-badge is-live">● Live tracking</span>
                    ) : (
                      <span className="live-badge">{order.status === 'CANCELLED' ? 'Cancelled' : 'Completed'}</span>
                    )}
                  </div>
                  <div className="order-status">
                    Status: <strong>{order.status}</strong>
                    {typeof order.status_progress === 'number' && ` · ${order.status_progress}%`}
                  </div>
                  <div className="muted small">
                    {order.restaurant_name ? `${order.restaurant_name} · ` : ''}
                    {order.remaining_eta_minutes != null && order.status !== 'CANCELLED'
                      ? `~${order.remaining_eta_minutes} min left`
                      : `ETA ${order.eta_minutes} min`}
                    {' · '}{currency(order.total)}
                  </div>

                  {order.status === 'CANCELLED' ? (
                    <div className="warning-box">This order was cancelled.</div>
                  ) : (
                    <div className="status-stepper">
                      {ORDER_STEPS.map((step, idx) => {
                        const currentIdx = ORDER_STEPS.indexOf(order.status);
                        const state = idx < currentIdx ? 'done' : idx === currentIdx ? 'current' : '';
                        return (
                          <div key={step} className={`step ${state}`}>
                            <span className="step-dot" />
                            <span>{step.replace('_', ' ')}</span>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {Array.isArray(order.events) && order.events.length > 0 && (
                    <div className="order-timeline">
                      {order.events.map((e, i) => (
                        <div key={`${e.status}-${i}`} className="timeline-item">
                          <span className="mono">{timeLabel(e.created_at)}</span>
                          <strong>{e.status}</strong>
                          <span className="muted">{e.note || ''}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="order-actions">
                    <button className="btn btn-ghost small-btn" onClick={doTrack} disabled={cartBusy}>
                      Refresh status
                    </button>
                    {order.status === 'PLACED' && (
                      <button className="btn btn-ghost small-btn" onClick={doCancel} disabled={cartBusy}>
                        Cancel order
                      </button>
                    )}
                  </div>
                </div>
              )}
            </section>

            <section className="card prefs-card">
              <div className="card-head">
                <h2>Preference memory</h2>
                <span className="muted small">G2 · persists across sessions</span>
              </div>
              <div className="prefs-list">
                {preferences.length === 0 ? (
                  <p className="muted empty-hint">
                    No saved preferences yet. Tell Genie what you like or add one below.
                  </p>
                ) : (
                  preferences.map((p) => (
                    <div key={p.key} className="pref-item">
                      <div>
                        <div className="pref-key">{p.key}</div>
                        <div className="muted small">{JSON.stringify(p.value)} · {p.source}</div>
                      </div>
                      <button
                        className="btn btn-ghost small-btn"
                        onClick={() => removePreference(p.key)}
                        disabled={prefBusy}
                      >
                        ✕
                      </button>
                    </div>
                  ))
                )}
              </div>
              <form className="pref-form" onSubmit={savePreference}>
                <select value={prefKey} onChange={(e) => setPrefKey(e.target.value)} disabled={prefBusy}>
                  {PREF_KEYS.map((k) => (
                    <option key={k} value={k}>{k}</option>
                  ))}
                </select>
                <input
                  value={prefValue}
                  onChange={(e) => setPrefValue(e.target.value)}
                  placeholder={
                    prefKey === 'favorite_cuisine' ? 'Biryani' :
                    prefKey === 'spice_preference' ? 'mild / medium / spicy' :
                    prefKey === 'disliked_ingredients' ? 'coriander, onion' : '300'
                  }
                  disabled={prefBusy}
                />
                <button type="submit" className="btn btn-secondary small-btn" disabled={prefBusy || !prefValue.trim()}>
                  Save
                </button>
              </form>
            </section>
            </div>
          </div>
        </main>
      )}
      {token && <div className="footer-note">API: {import.meta.env.VITE_API_BASE || 'http://localhost:8000'}</div>}
    </div>
  );
}
