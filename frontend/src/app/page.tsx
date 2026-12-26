"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { signInWithEmail, signUpWithEmail, resetPassword } from "@/lib/firebase";
import styles from "./page.module.css";

export default function LandingPage() {
  const { firebaseUser, loading } = useAuth();
  const router = useRouter();

  const [isSignUp, setIsSignUp] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [resetSent, setResetSent] = useState(false);

  // Redirect if already logged in
  useEffect(() => {
    if (firebaseUser && !submitting) {
      router.replace("/dashboard");
    }
  }, [submitting, firebaseUser, router]);

  const handleReset = async () => {
    setError(null);
    setResetSent(false);
    if (!email.trim()) {
      setError("Enter your email address to reset your password.");
      return;
    }
    setSubmitting(true);
    try {
      await resetPassword(email.trim());
      setResetSent(true);
    } catch {
      setError("Could not request a reset. Check your email address and try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleEmailSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setResetSent(false);
    setError(null);
    setSubmitting(true);
    try {
      if (isSignUp) {
        if (!name.trim()) {
          setError("Please enter your name");
          return;
        }
        await signUpWithEmail(email.trim(), password, name.trim());
      } else {
        await signInWithEmail(email.trim(), password);
      }
    } catch (err) {
      const code = err instanceof Error && "code" in err ? err.code : "";
      if (code === "auth/invalid-credential") setError("Incorrect email or password.");
      else if (code === "auth/email-already-in-use") setError("Try signing in or resetting your password.");
      else if (code === "auth/weak-password") setError("Choose a stronger password.");
      else setError("Authentication failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  if (firebaseUser) {
    return (
      <div className="full-center">
        <div className="spinner" />
      </div>
    );
  }

  return (
    <main className={styles.page}>
      {/* Background effects */}
      <div className={styles.bgGlow1} />
      <div className={styles.bgGlow2} />
      <div className={styles.bgGrid} />

      <div className={styles.container}>
        {/* Hero */}
        <div className={styles.hero}>
          <div className={styles.badge}>
            <span>🎬</span> AI-Powered Filmmaking
          </div>

          <h1 className={styles.title}>
            Director <span className="text-gradient">AI</span>
          </h1>

          <p className={styles.tagline}>
            Your AI cinematography partner. Analyze scenes, plan shots, and get
            professional lighting & camera recommendations.
          </p>

          <div className={styles.features}>
            <div className={styles.feature}>
              <span className={styles.featureIcon}>📸</span>
              <span>Scene Analysis</span>
            </div>
            <div className={styles.feature}>
              <span className={styles.featureIcon}>💡</span>
              <span>Lighting Setup</span>
            </div>
            <div className={styles.feature}>
              <span className={styles.featureIcon}>🎥</span>
              <span>Shot Planning</span>
            </div>
          </div>
        </div>

        {/* Auth card */}
        <div className={`card ${styles.authCard}`}>
          <h3 className={styles.authTitle}>
            {isSignUp ? "Create Account" : "Welcome Back"}
          </h3>
          <p className={`text-secondary text-sm ${styles.authSubtitle}`}>
            {isSignUp
              ? "Start your filmmaking journey"
              : "Sign in to continue"}
          </p>

          <form
            onSubmit={handleEmailSubmit}
            className={styles.form}
          >
            {isSignUp && (
              <div className="form-group">
                <label htmlFor="name" className="form-label">Name</label>
                <input
                  id="name"
                  autoComplete="name"
                  type="text"
                  className="input"
                  placeholder="Your name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </div>
            )}
            <div className="form-group">
              <label htmlFor="email" className="form-label">Email</label>
              <input
                id="email"
                autoComplete="email"
                type="email"
                className="input"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label htmlFor="password" className="form-label">Password</label>
              <input
                id="password"
                autoComplete={isSignUp ? "new-password" : "current-password"}
                type="password"
                className="input"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={6}
              />
            </div>
            <button
              type="submit"
              className="btn btn-primary btn-lg"
              disabled={loading || submitting}
              style={{ width: "100%" }}
            >
              {submitting ? (
                <div className="spinner spinner-sm" />
              ) : isSignUp ? (
                "Create Account"
              ) : (
                "Sign In"
              )}
            </button>
          </form>

          {!isSignUp && (
            <button
              className={`text-sm mt-3 ${styles.toggleBtn}`}
              disabled={loading || submitting}
              onClick={handleReset}
            >
              Set or reset password
            </button>
          )}
          {resetSent && (
            <p role="status" className="text-sm mt-3">
              If an account exists, check your email for a password reset link.
            </p>
          )}
          {error && <p role="alert" className="form-error mt-3">{error}</p>}

          <p className={`text-sm text-center mt-4 ${styles.toggle}`}>
            {isSignUp ? "Already have an account?" : "Don't have an account?"}{" "}
            <button
              disabled={submitting}
              className={styles.toggleBtn}
              onClick={() => {
                setIsSignUp((v) => !v);
                setResetSent(false);
                setError(null);
              }}
            >
              {isSignUp ? "Sign In" : "Sign Up"}
            </button>
          </p>
        </div>
      </div>
    </main>
  );
}
