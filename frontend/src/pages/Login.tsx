import { Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Alert, Button, Field, Input } from "../components/ui";
import { api, ApiError, login } from "../services/api";

export default function Login({ mode }: { mode: "login" | "register" }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({ email: "", password: "", full_name: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "register") await api.post("/auth/register", form);
      await login(form.email, form.password);
      navigate(mode === "register" ? "/profile?welcome=1" : "/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-brand-50 via-white to-slate-100 px-4 py-12">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex flex-col items-center gap-3 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-brand-600 text-white shadow-lg"><Search className="h-6 w-6" /></span>
          <h1 className="text-2xl font-semibold text-slate-900">{mode === "login" ? "Welcome back" : "Create your account"}</h1>
          <p className="text-sm text-slate-500">Find relevant jobs, review tailored applications and stay in control of every e-mail sent.</p>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          {error && <Alert tone="red">{error}</Alert>}
          {mode === "register" && (
            <Field label="Full name"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} autoComplete="name" /></Field>
          )}
          <Field label="E-mail"><Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="email" /></Field>
          <Field label="Password" hint={mode === "register" ? "At least 8 characters." : undefined}>
            <Input type="password" required minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete={mode === "login" ? "current-password" : "new-password"} />
          </Field>
          <Button type="submit" className="w-full" loading={busy}>{mode === "login" ? "Sign in" : "Create account"}</Button>
        </form>
        <p className="mt-4 text-center text-sm text-slate-500">
          {mode === "login" ? <>No account? <Link className="font-medium text-brand-700" to="/register">Create one</Link></> : <>Already registered? <Link className="font-medium text-brand-700" to="/login">Sign in</Link></>}
        </p>
      </div>
    </div>
  );
}
