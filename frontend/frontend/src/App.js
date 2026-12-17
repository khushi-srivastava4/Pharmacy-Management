import React, { useState } from "react";

import api from "./api";
import "./App.css";
import Dashboard from "./pages/Dashboard";
import Inventory from "./pages/Inventory";


function App() {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("pharmacy_user");
    return saved ? JSON.parse(saved) : null;
  });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [activeTab, setActiveTab] = useState("dashboard");
  const [refreshFlag, setRefreshFlag] = useState(false);

  const refreshDashboard = () => setRefreshFlag((value) => !value);

  const handleLogin = async (event) => {
    event.preventDefault();
    setLoggingIn(true);
    setLoginError("");
    try {
      const response = await api.post("/auth/login", { email, password });
      localStorage.setItem("pharmacy_access_token", response.data.access_token);
      const nextUser = {
        role: response.data.role,
        full_name: response.data.full_name,
      };
      localStorage.setItem("pharmacy_user", JSON.stringify(nextUser));
      setUser(nextUser);
    } catch (error) {
      setLoginError(error.response?.data?.detail || "Login failed");
    } finally {
      setLoggingIn(false);
    }
  };

  const logout = () => {
    localStorage.removeItem("pharmacy_access_token");
    localStorage.removeItem("pharmacy_user");
    setUser(null);
  };

  if (!user) {
    return (
      <div className="app-container">
        <div className="app-header">
          <div>
            <h1>Pharmacy Management</h1>
            <div className="app-header-subtitle">Secure operations dashboard</div>
          </div>
        </div>
        <div className="form-container" style={{ maxWidth: "440px", margin: "60px auto" }}>
          <h2 className="form-title">Sign in</h2>
          {loginError && <div className="error">{loginError}</div>}
          <form onSubmit={handleLogin}>
            <div className="form-group">
              <label>Email</label>
              <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
            </div>
            <div className="form-group">
              <label>Password</label>
              <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required />
            </div>
            <button className="btn btn-primary" type="submit" disabled={loggingIn}>
              {loggingIn ? "Signing in..." : "Sign in"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const canManageInventory = user.role === "Admin" || user.role === "Inventory Manager";

  return (
    <div className="app-container">
      <div className="app-header">
        <div>
          <h1>Pharmacy Management</h1>
          <div className="app-header-subtitle">{user.full_name} · {user.role}</div>
        </div>
        <button className="btn btn-secondary" onClick={logout}>Sign out</button>
      </div>

      <div className="nav-tabs">
        <button
          className={activeTab === "dashboard" ? "nav-tab active" : "nav-tab"}
          onClick={() => setActiveTab("dashboard")}
        >
          Dashboard
        </button>
        {canManageInventory && (
          <button
            className={activeTab === "inventory" ? "nav-tab active" : "nav-tab"}
            onClick={() => setActiveTab("inventory")}
          >
            Inventory
          </button>
        )}
      </div>

      {activeTab === "dashboard" && <Dashboard refreshFlag={refreshFlag} role={user.role} />}
      {activeTab === "inventory" && canManageInventory && (
        <Inventory
          refreshFlag={refreshFlag}
          refreshDashboard={refreshDashboard}
        />
      )}
    </div>
  );
}

export default App;
