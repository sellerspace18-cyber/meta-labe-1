"use client";

import { useState, type FormEvent } from "react";

import { useAuth } from "./AuthProvider";

export function LoginFeature() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await login(username, password);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-title">
        <div className="login-brand"><span className="brand-mark">M</span><span>META<span>LAB</span></span></div>
        <p className="eyebrow">PERFORMANCE WORKSPACE</p>
        <h1 id="login-title">Welcome back</h1>
        <p className="login-description">Sign in to continue to your Meta Lab dashboard.</p>
        {error && <p className="error-message" role="alert">{error}</p>}
        <form className="login-form" onSubmit={(event) => void submit(event)}>
          <label className="field">
            <span>Username</span>
            <input
              autoComplete="username"
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              autoComplete="current-password"
              required
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <button className="button button-primary login-submit" type="submit" disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="login-footnote">Your session is protected with a secure HttpOnly cookie.</p>
      </section>
    </main>
  );
}
