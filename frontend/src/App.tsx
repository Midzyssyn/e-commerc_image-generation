import { useEffect, useState } from "react";
import "./App.css";
import { setOperatorId } from "./api/client";
import { clearOperator, loadStoredOperator } from "./auth";
import Login from "./pages/Login";
import Workbench from "./pages/Workbench";

export default function App() {
  const [operatorId, setOp] = useState<string | null>(null);

  useEffect(() => {
    const stored = loadStoredOperator();
    if (stored) {
      setOperatorId(stored);
      setOp(stored);
    }
  }, []);

  if (!operatorId) {
    return <Login onLoggedIn={(id) => setOp(id)} />;
  }

  return (
    <Workbench
      operatorId={operatorId}
      onLogout={() => {
        clearOperator();
        setOp(null);
      }}
    />
  );
}
