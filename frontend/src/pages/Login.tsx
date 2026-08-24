import { useState } from "react";
import { login, setOperatorId } from "../api/client";
import { storeOperator } from "../auth";

type Props = {
  onLoggedIn: (operatorId: string) => void;
};

export default function Login({ onLoggedIn }: Props) {
  const [operatorId, setOp] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await login(operatorId.trim().toLowerCase(), password);
      setOperatorId(res.operator_id);
      storeOperator(res.operator_id);
      onLoggedIn(res.operator_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <h1>商品图工作台</h1>
        <p className="sub">与 Dashboard 相同：共享密码 + 运营码</p>
        <label>
          运营码
          <input
            value={operatorId}
            onChange={(e) => setOp(e.target.value)}
            placeholder="小写字母/数字/_/-"
            autoComplete="username"
            required
          />
        </label>
        <label>
          密码
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "登录中…" : "进入工作台"}
        </button>
      </form>
    </div>
  );
}
