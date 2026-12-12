import { useEffect, useState } from "react";
import {
  LayoutDashboard, Package, Bell, Tags, QrCode, BarChart3,
  Settings, Plus, Search, RefreshCw, AlertTriangle,
  CheckCircle2, Clock, XCircle, Boxes, TrendingUp,
  ArrowUpRight, Menu, X, Trash2, Eye,
  ShoppingCart, ShieldCheck, CalendarDays, UserRound,
  ScanLine, Tag
} from "lucide-react";

import {
  ResponsiveContainer, PieChart, Pie, Cell, Tooltip,
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
  LineChart, Line, Legend
} from "recharts";

import { Html5QrcodeScanner } from "html5-qrcode";
import "./App.css";

const API = (
  import.meta.env.VITE_API_URL || "http://localhost:5000/api"
).replace(/\/+$/, "");

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.error || "Something went wrong");
  }

  return data;
}

async function fetchAdminData() {
  const [
    dashboardData,
    productData,
    batchData,
    alertData,
    discountData,
    analyticsData,
    wastageHistoryData,
    settingsData,
  ] = await Promise.all([
    api("/dashboard"),
    api("/products"),
    api("/batches"),
    api("/alerts"),
    api("/discounts"),
    api("/analytics/wastage"),
    api("/wastage"),
    api("/settings"),
  ]);

  return {
    dashboardData,
    productData,
    batchData,
    alertData,
    discountData,
    analyticsData,
    wastageHistoryData,
    settingsData,
  };
}

function applyAdminData(data, setters) {
  setters.setStats(data.dashboardData);
  setters.setProducts(data.productData);
  setters.setBatches(data.batchData);
  setters.setAlerts(data.alertData);
  setters.setDiscounts(data.discountData);
  setters.setAnalytics(data.analyticsData);
  setters.setWastageHistory(data.wastageHistoryData);
  setters.setSettings(data.settingsData);
}

function qrCodeUrl(batchId) {
  return `${API}/qr/${batchId}?frontend=${encodeURIComponent(window.location.origin)}`;
}

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "inventory", label: "Inventory", icon: Package },
  { id: "alerts", label: "Expiry Alerts", icon: Bell },
  { id: "discounts", label: "Smart Discounts", icon: Tags },
  { id: "scanner", label: "QR Scanner", icon: QrCode },
  { id: "customer", label: "Customer View", icon: UserRound },
  { id: "analytics", label: "Analytics", icon: BarChart3 },
  { id: "settings", label: "Settings", icon: Settings },
];

const statusClass = {
  Safe: "safe",
  "Near Expiry": "near",
  Urgent: "urgent",
  Expired: "expired",
};

function App() {
  const [page, setPage] = useState("overview");
  const [stats, setStats] = useState({});
  const [products, setProducts] = useState([]);
  const [batches, setBatches] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [discounts, setDiscounts] = useState([]);
  const [analytics, setAnalytics] = useState({});
  const [wastageHistory, setWastageHistory] = useState([]);
  const [settings, setSettings] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [showBatchForm, setShowBatchForm] = useState(false);
  const [showProductForm, setShowProductForm] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);

  const [productForm, setProductForm] = useState({
    name: "",
    category: "",
  });

  const [batchForm, setBatchForm] = useState({
    product_id: "",
    batch_number: "",
    quantity: "",
    price: "",
    expiry_date: "",
  });

  async function loadData({ background = false } = {}) {
    if (!background) {
      setLoading(true);
      setError("");
    }

    try {
      applyAdminData(await fetchAdminData(), {
        setStats,
        setProducts,
        setBatches,
        setAlerts,
        setDiscounts,
        setAnalytics,
        setWastageHistory,
        setSettings,
      });
    } catch (err) {
      setError(err.message);
    } finally {
      if (!background) setLoading(false);
    }
  }

  useEffect(() => {
    if (window.location.pathname.startsWith("/customer/")) return;

    let cancelled = false;
    async function loadInitialData() {
      try {
        const data = await fetchAdminData();
        if (!cancelled) applyAdminData(data, {
          setStats,
          setProducts,
          setBatches,
          setAlerts,
          setDiscounts,
          setAnalytics,
          setWastageHistory,
          setSettings,
        });
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadInitialData();
    return () => {
      cancelled = true;
    };
  }, []);

  // Customer QR page
  const customerMatch = window.location.pathname.match(/^\/customer\/([^/]+)$/);

  if (customerMatch) {
    return <CustomerPage token={customerMatch[1]} />;
  }

  async function createProduct(event) {
    event.preventDefault();

    try {
      await api("/products", {
        method: "POST",
        body: JSON.stringify(productForm),
      });

      setProductForm({ name: "", category: "" });
      setShowProductForm(false);
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function createBatch(event) {
    event.preventDefault();

    try {
      await api("/batches", {
        method: "POST",
        body: JSON.stringify({
          ...batchForm,
          product_id: Number(batchForm.product_id),
          quantity: Number(batchForm.quantity),
          price: Number(batchForm.price),
        }),
      });

      setBatchForm({
        product_id: "",
        batch_number: "",
        quantity: "",
        price: "",
        expiry_date: "",
      });

      setShowBatchForm(false);
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function recordWastage(wastage) {
    await api("/wastage", {
      method: "POST",
      body: JSON.stringify(wastage),
    });
    await loadData({ background: true });
  }

  async function deleteBatch(id) {
    if (!window.confirm("Delete this batch?")) return;

    try {
      await api(`/batches/${id}`, { method: "DELETE" });
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function saveSettings(event) {
    event.preventDefault();

    try {
      await api("/settings", {
        method: "PUT",
        body: JSON.stringify(settings),
      });

      alert("Settings saved successfully!");
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  }

  const filteredBatches = batches.filter((batch) =>
    [
      batch.name,
      batch.category,
      batch.batch_number,
      batch.status,
    ]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase())
  );

  const statusData = [
    { name: "Safe", value: stats.safe || 0, color: "#16a779" },
    { name: "Near Expiry", value: stats.near_expiry || 0, color: "#e6a23c" },
    { name: "Urgent", value: stats.urgent || 0, color: "#ed7b35" },
    { name: "Expired", value: stats.expired || 0, color: "#e05260" },
  ];

  const titles = {
    overview: ["Overview", "Monitor your inventory and expiry health."],
    inventory: ["Batch Inventory", "Manage products and their individual batches."],
    alerts: ["Expiry Alerts", "Identify batches that need attention."],
    discounts: ["Smart Discounts", "Recommended offers based on expiry dates."],
    scanner: ["QR Scanner", "Scan a batch QR code to view product information."],
    customer: ["Customer View", "Preview the public information customers see from each batch QR code."],
    analytics: ["Wastage Analytics", "Record inventory loss and review actual wastage trends."],
    settings: ["Store Settings", "Configure expiry thresholds."],
  };

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileMenu ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><ShieldCheck size={25} /></div>
          <div>
            <h2>ExpiryGuard</h2>
            <span>SMART INVENTORY</span>
          </div>
          <button className="mobile-close" onClick={() => setMobileMenu(false)}>
            <X size={20} />
          </button>
        </div>

        <div className="nav-caption">WORKSPACE</div>

        <nav className="navigation">
          {navigation.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`nav-item ${page === item.id ? "active" : ""}`}
                onClick={() => {
                  setPage(item.id);
                  setMobileMenu(false);
                }}
              >
                <Icon size={19} />
                <span>{item.label}</span>
                {item.id === "alerts" && alerts.length > 0 && (
                  <span className="nav-count">{alerts.length}</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="system-card">
            <span className="online-dot" />
            <div>
              <strong>System operational</strong>
              <small>Connected to local database</small>
            </div>
          </div>
          <div className="profile">
            <div className="avatar">EG</div>
            <div>
              <strong>Store Admin</strong>
              <small>Administrator</small>
            </div>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMobileMenu(true)}>
            <Menu />
          </button>

          <div className="page-title">
            <div className="breadcrumb">Workspace / <span>{titles[page][0]}</span></div>
            <h1>{titles[page][0]}</h1>
            <p>{titles[page][1]}</p>
          </div>

          <div className="top-actions">
            <button className="icon-button" onClick={loadData} title="Refresh">
              <RefreshCw size={18} />
            </button>
            <button className="top-alert" onClick={() => setPage("alerts")}>
              <Bell size={18} />
              {alerts.length > 0 && <span />}
            </button>
            <div className="top-avatar">EG</div>
          </div>
        </header>

        {error && (
          <div className="error-banner">
            <AlertTriangle size={18} />
            <span>{error}</span>
            <button onClick={() => setError("")}><X size={17} /></button>
          </div>
        )}

        {loading ? (
          <div className="loading-state">
            <RefreshCw className="spin" size={28} />
            <p>Loading your inventory...</p>
          </div>
        ) : (
          <>
            {page === "overview" && (
              <Overview
                stats={stats}
                batches={batches}
                statusData={statusData}
                setPage={setPage}
              />
            )}

            {page === "inventory" && (
              <Inventory
                batches={filteredBatches}
                products={products}
                search={search}
                setSearch={setSearch}
                onAddProduct={() => setShowProductForm(true)}
                onAddBatch={() => setShowBatchForm(true)}
                onDelete={deleteBatch}
              />
            )}

            {page === "alerts" && <Alerts batches={alerts} />}

            {page === "discounts" && <Discounts discounts={discounts} />}

            {page === "scanner" && <Scanner />}

            {page === "customer" && <CustomerView batches={batches} />}

            {page === "analytics" && (
              <Analytics
                analytics={analytics}
                batches={batches}
                products={products}
                wastageHistory={wastageHistory}
                onRecordWastage={recordWastage}
              />
            )}

            {page === "settings" && (
              <SettingsPage
                settings={settings}
                setSettings={setSettings}
                onSave={saveSettings}
              />
            )}
          </>
        )}

        <footer className="app-footer">
          <span>ExpiryGuard © 2026</span>
          <span>Smart inventory. Less waste. Better decisions.</span>
        </footer>
      </main>

      {showProductForm && (
        <Modal title="Add New Product" onClose={() => setShowProductForm(false)}>
          <form onSubmit={createProduct} className="form-grid">
            <Field label="Product Name">
              <input
                required
                value={productForm.name}
                onChange={(e) => setProductForm({ ...productForm, name: e.target.value })}
                placeholder="e.g. Amul Butter"
              />
            </Field>
            <Field label="Category">
              <input
                required
                value={productForm.category}
                onChange={(e) => setProductForm({ ...productForm, category: e.target.value })}
                placeholder="e.g. Dairy"
              />
            </Field>
            <button className="primary-btn full-width" type="submit">
              Create Product
            </button>
          </form>
        </Modal>
      )}

      {showBatchForm && (
        <Modal title="Add Product Batch" onClose={() => setShowBatchForm(false)}>
          <form onSubmit={createBatch} className="form-grid">
            <Field label="Select Product">
              <select
                required
                value={batchForm.product_id}
                onChange={(e) => setBatchForm({ ...batchForm, product_id: e.target.value })}
              >
                <option value="">Choose product</option>
                {products.map((p) => (
                  <option value={p.id} key={p.id}>{p.name}</option>
                ))}
              </select>
            </Field>
            <Field label="Batch Number">
              <input required value={batchForm.batch_number}
                onChange={(e) => setBatchForm({ ...batchForm, batch_number: e.target.value })}
                placeholder="e.g. AM002" />
            </Field>
            <Field label="Quantity">
              <input required type="number" min="0" value={batchForm.quantity}
                onChange={(e) => setBatchForm({ ...batchForm, quantity: e.target.value })} />
            </Field>
            <Field label="Unit Price (₹)">
              <input required type="number" min="0" step="0.01" value={batchForm.price}
                onChange={(e) => setBatchForm({ ...batchForm, price: e.target.value })} />
            </Field>
            <Field label="Expiry Date">
              <input required type="date" value={batchForm.expiry_date}
                onChange={(e) => setBatchForm({ ...batchForm, expiry_date: e.target.value })} />
            </Field>
            <button className="primary-btn full-width" type="submit">
              Save Batch
            </button>
          </form>
        </Modal>
      )}
    </div>
  );
}

// --------------------------------------------------
// OVERVIEW
// --------------------------------------------------

function Overview({ stats, batches, statusData, setPage }) {
  const cards = [
    { label: "Total Products", value: stats.total_products || 0, icon: Package, color: "blue" },
    { label: "Total Batches", value: stats.total_batches || 0, icon: Boxes, color: "purple" },
    { label: "Total Stock", value: stats.total_stock || 0, icon: ShoppingCart, color: "green" },
    { label: "Stock Value", value: `₹${Number(stats.stock_value || 0).toLocaleString("en-IN")}`, icon: TrendingUp, color: "orange" },
  ];

  const upcoming = [...batches]
    .filter((b) => b.status !== "Expired")
    .sort((a, b) => a.days_left - b.days_left)
    .slice(0, 5);

  return (
    <>
      <section className="welcome-banner">
        <div>
          <span className="eyebrow">INVENTORY OVERVIEW</span>
          <h2>Good day, Store Admin 👋</h2>
          <p>Here's what's happening with your inventory today.</p>
        </div>
        <div className="banner-icon"><Boxes size={55} /></div>
      </section>

      <section className="stats-grid">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <div className="stat-card" key={card.label}>
              <div className={`stat-icon ${card.color}`}><Icon size={21} /></div>
              <p>{card.label}</p>
              <h2>{card.value}</h2>
              <span className="stat-note">Live inventory data</span>
            </div>
          );
        })}
      </section>

      <section className="status-summary">
        {[
          ["Safe", stats.safe, "safe", CheckCircle2],
          ["Near Expiry", stats.near_expiry, "near", Clock],
          ["Urgent", stats.urgent, "urgent", AlertTriangle],
          ["Expired", stats.expired, "expired", XCircle],
        ].map(([label, value, color, Icon]) => (
          <div className="status-tile" key={label}>
            <div className={`status-icon ${color}`}><Icon size={19} /></div>
            <div><span>{label}</span><strong>{value || 0}</strong></div>
          </div>
        ))}
      </section>

      <div className="dashboard-grid">
        <section className="panel">
          <PanelHeading title="Expiry Distribution" subtitle="Batch classification across your store" />
          {batches.length ? (
            <div className="chart-layout">
              <div className="donut-chart">
                <ResponsiveContainer width="100%" height={230}>
                  <PieChart>
                    <Pie data={statusData} dataKey="value" nameKey="name"
                      innerRadius={65} outerRadius={90} paddingAngle={4}>
                      {statusData.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="chart-legend">
                {statusData.map((item) => (
                  <div key={item.name}>
                    <span style={{ background: item.color }} />
                    {item.name}
                    <strong>{item.value}</strong>
                  </div>
                ))}
              </div>
            </div>
          ) : <Empty text="No batches available yet." />}
        </section>

        <section className="panel">
          <PanelHeading title="Upcoming Expiries" subtitle="Batches requiring attention soon" />
          {upcoming.length ? (
            <div className="upcoming-list">
              {upcoming.map((batch) => (
                <div className="upcoming-row" key={batch.id}>
                  <div className="product-avatar"><Package size={18} /></div>
                  <div className="upcoming-info">
                    <strong>{batch.name}</strong>
                    <small>{batch.batch_number} · {batch.expiry_date}</small>
                  </div>
                  <span className={`days-pill ${statusClass[batch.status]}`}>
                    {batch.days_left === 0 ? "Today" : `${batch.days_left} days`}
                  </span>
                </div>
              ))}
            </div>
          ) : <Empty text="No upcoming expiries." />}
          <button className="text-link" onClick={() => setPage("alerts")}>
            View expiry alerts <ArrowUpRight size={15} />
          </button>
        </section>
      </div>

      <section className="panel quick-actions">
        <PanelHeading title="Quick Actions" subtitle="Manage your inventory efficiently" />
        <div className="quick-grid">
          <button onClick={() => setPage("inventory")}><Plus />Manage Inventory</button>
          <button onClick={() => setPage("alerts")}><Bell />View Expiry Alerts</button>
          <button onClick={() => setPage("discounts")}><Tags />Review Discounts</button>
          <button onClick={() => setPage("scanner")}><QrCode />Scan QR Code</button>
        </div>
      </section>
    </>
  );
}

// --------------------------------------------------
// INVENTORY
// --------------------------------------------------

function Inventory({ batches, products, search, setSearch, onAddProduct, onAddBatch, onDelete }) {
  return (
    <section className="panel inventory-panel">
      <div className="inventory-toolbar">
        <PanelHeading title="Product & Batch Inventory"
          subtitle={`${products.length} products · ${batches.length} matching batches`} />
        <div className="toolbar-actions">
          <button className="secondary-btn" onClick={onAddProduct}><Plus size={16} /> Product</button>
          <button className="primary-btn" onClick={onAddBatch}><Plus size={16} /> Add Batch</button>
        </div>
      </div>

      <div className="search-box">
        <Search size={18} />
        <input value={search} onChange={(e) => setSearch(e.target.value)}
          placeholder="Search product, batch, category or status..." />
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Product</th>
              <th>Batch</th>
              <th>Quantity</th>
              <th>Price</th>
              <th>Expiry Date</th>
              <th>Days Left</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((batch) => (
              <tr key={batch.id}>
                <td><strong className="table-product">{batch.name}</strong><small>{batch.category}</small></td>
                <td>{batch.batch_number}</td>
                <td>{batch.quantity}</td>
                <td>₹{Number(batch.price).toFixed(2)}</td>
                <td>{batch.expiry_date}</td>
                <td>{batch.days_left}</td>
                <td><StatusBadge status={batch.status} /></td>
                <td>
                  <div className="table-actions">
                    <button title="View QR" onClick={() => window.open(qrCodeUrl(batch.id), "_blank", "noopener,noreferrer")}><QrCode size={16} /></button>
                    <button title="Delete batch" onClick={() => onDelete(batch.id)}><Trash2 size={16} /></button>
                  </div>
                </td>
              </tr>
            ))}
            {!batches.length && (
              <tr><td colSpan="8"><Empty text="No matching batches found." /></td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function CustomerView({ batches }) {
  return (
    <section className="customer-view">
      <div className="customer-view-intro">
        <div className="customer-view-icon"><ScanLine size={23} /></div>
        <div>
          <span className="eyebrow">CUSTOMER TRANSPARENCY</span>
          <h2>Share trusted product information</h2>
          <p>Each batch QR opens a separate public page with only its product, expiry and pricing details.</p>
        </div>
      </div>

      <div className="customer-view-grid">
        {batches.map((batch) => {
          const customerUrl = `${window.location.origin}/customer/${encodeURIComponent(batch.qr_token)}`;

          return (
            <article className="customer-view-card" key={batch.id}>
              <div className="customer-view-card-top">
                <div className="product-avatar"><Package size={18} /></div>
                <StatusBadge status={batch.status} />
              </div>
              <span className="customer-view-category">{batch.category}</span>
              <h3>{batch.name}</h3>
              <p>Batch {batch.batch_number}</p>
              <div className="customer-view-expiry">
                <CalendarDays size={16} />
                <span>Expires {batch.expiry_date}</span>
              </div>
              <div className="customer-view-actions">
                <a className="primary-btn" href={customerUrl} target="_blank" rel="noreferrer">
                  <Eye size={16} /> Preview
                </a>
                <a className="secondary-btn" href={qrCodeUrl(batch.id)} target="_blank" rel="noreferrer">
                  <QrCode size={16} /> QR Code
                </a>
              </div>
            </article>
          );
        })}
      </div>
      {!batches.length && <Empty text="Add a batch to create its customer information page and QR code." />}
    </section>
  );
}

// --------------------------------------------------
// ALERTS
// --------------------------------------------------

function Alerts({ batches }) {
  const groups = ["Urgent", "Near Expiry", "Expired"];

  return (
    <div className="content-stack">
      {groups.map((group) => {
        const items = batches.filter((b) => b.status === group);
        return (
          <section className="panel" key={group}>
            <PanelHeading title={`${group} Batches`} subtitle={`${items.length} batches`} />
            {items.length ? items.map((batch) => (
              <div className="alert-row" key={batch.id}>
                <div className={`alert-symbol ${statusClass[group]}`}>
                  <AlertTriangle size={20} />
                </div>
                <div className="alert-details">
                  <strong>{batch.name} · {batch.batch_number}</strong>
                  <small>{batch.quantity} units · Expires {batch.expiry_date}</small>
                </div>
                <StatusBadge status={group} />
                <strong className="alert-days">
                  {batch.days_left < 0 ? `${Math.abs(batch.days_left)} days ago` :
                    batch.days_left === 0 ? "Today" : `${batch.days_left} days left`}
                </strong>
              </div>
            )) : <Empty text={`No ${group.toLowerCase()} batches.`} />}
          </section>
        );
      })}
    </div>
  );
}

// --------------------------------------------------
// DISCOUNTS
// --------------------------------------------------

function Discounts({ discounts }) {
  return (
    <section className="panel">
      <PanelHeading title="Smart Discount Recommendations"
        subtitle="Suggested offers based on configured expiry rules" />
      <div className="discount-grid">
        {discounts.map((item) => (
          <div className="discount-card" key={item.id}>
            <div className="discount-top">
              <span className="discount-label">RECOMMENDED OFFER</span>
              <strong>{item.discount_percent}% OFF</strong>
            </div>
            <h3>{item.name}</h3>
            <p>Batch {item.batch_number} · {item.quantity} units</p>
            <div className="price-row">
              <span>₹{Number(item.original_price).toFixed(2)}</span>
              <strong>₹{Number(item.offer_price).toFixed(2)}</strong>
            </div>
            <div className="discount-footer">
              <span>{item.days_left} days remaining</span>
              <span>Potential value ₹{Number(item.potential_revenue).toFixed(2)}</span>
            </div>
          </div>
        ))}
      </div>
      {!discounts.length && <Empty text="No discount recommendations currently. Check your discount rules and expiry thresholds." />}
      <p className="info-note">
        These are rule-based recommendations. Review store policy before applying an offer.
      </p>
    </section>
  );
}

// --------------------------------------------------
// QR SCANNER
// --------------------------------------------------

function Scanner() {
  const [result, setResult] = useState("");
  const [customer, setCustomer] = useState(null);
  const [scanError, setScanError] = useState("");

  useEffect(() => {
    const scanner = new Html5QrcodeScanner(
      "expiryguard-qr-reader",
      { fps: 10, qrbox: { width: 230, height: 230 } },
      false
    );

    scanner.render(
      (decodedText) => {
        setResult(decodedText);
        setScanError("");
        scanner.clear().catch(() => {});
        const match = decodedText.match(/\/customer\/([A-Za-z0-9_-]{20,128})(?:[/?#]|$)/);

        if (match) {
          fetch(`${API}/public/batch/${encodeURIComponent(match[1])}`)
            .then(async (response) => {
              const data = await response.json();
              if (!response.ok) throw new Error(data.error || "Could not load batch information.");
              return data;
            })
            .then((data) => setCustomer(data))
            .catch((error) => setScanError(error.message));
        } else {
          setScanError("This QR code is not an ExpiryGuard batch QR.");
        }
      },
      () => {}
    );

    return () => scanner.clear().catch(() => {});
  }, []);

  return (
    <div className="scanner-layout">
      <section className="panel scanner-panel">
        <PanelHeading title="Scan Product QR Code"
          subtitle="Allow camera access to scan a batch QR code." />
        <div id="expiryguard-qr-reader" />
        {result && <p className="scan-success">QR code detected successfully.</p>}
        {scanError && <p className="error-text">{scanError}</p>}
      </section>

      {customer && (
        <section className="panel">
          <PanelHeading title="Scanned Product Information" subtitle="Customer batch details" />
          <h2>{customer.product_name}</h2>
          <p>Batch: {customer.batch_number}</p>
          <p>Expiry: {customer.expiry_date}</p>
          <StatusBadge status={customer.status} />
          {customer.eligible_discount && (
            <div className="offer-result">
              {customer.eligible_discount.discount_percent}% discount ·
              ₹{customer.eligible_discount.final_price}
            </div>
          )}
          <p>Original price: ₹{Number(customer.original_price).toFixed(2)}</p>
          {customer.status === "Expired" && <p className="error-text">EXPIRED – NOT FOR SALE</p>}
        </section>
      )}
    </div>
  );
}

// --------------------------------------------------
// ANALYTICS
// --------------------------------------------------

function Analytics({
  analytics,
  batches,
  products,
  wastageHistory,
  onRecordWastage,
}) {
  const [productId, setProductId] = useState("");
  const [batchId, setBatchId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState("");
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const [formSuccess, setFormSuccess] = useState("");

  const data = [
    { name: "At Risk", value: analytics.at_risk_units || 0 },
    { name: "Expired Stock", value: analytics.expired_stock_units || 0 },
    { name: "Recorded Wastage", value: analytics.recorded_wastage_units || 0 },
    { name: "Units Sold", value: analytics.total_units_sold || 0 },
  ];

  const cards = [
    ["At-risk stock", analytics.at_risk_units, "units"],
    ["At-risk value", `₹${Number(analytics.at_risk_value || 0).toLocaleString("en-IN")}`, "estimated"],
    ["Recorded wastage", analytics.recorded_wastage_units, "units"],
    ["Wastage value", `₹${Number(analytics.recorded_wastage_value || 0).toLocaleString("en-IN")}`, "recorded"],
  ];

  const productBatches = batches.filter(
    (batch) => String(batch.product_id) === productId
  );
  const availableBatches = productBatches.filter((batch) => batch.quantity > 0);
  const selectedBatch = productBatches.find(
    (batch) => String(batch.id) === batchId
  );
  const filteredHistory = wastageHistory.filter((record) =>
    [
      record.product_name,
      record.category,
      record.batch_number,
      record.reason,
      record.recorded_at,
    ]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase())
  );

  async function submitWastage(event) {
    event.preventDefault();
    setFormError("");
    setFormSuccess("");
    setSaving(true);

    try {
      await onRecordWastage({
        batch_id: Number(batchId),
        quantity: Number(quantity),
        reason,
      });
      setQuantity("");
      setReason("");
      setFormSuccess("Wastage recorded and inventory updated.");
    } catch (error) {
      setFormError(error.message);
    } finally {
      setSaving(false);
    }
  }

  function formatCurrency(value) {
    return `₹${Number(value || 0).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;
  }

  function formatMonth(value) {
    const [year, month] = value.split("-");
    return new Date(Number(year), Number(month) - 1, 1)
      .toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
  }

  return (
    <>
      <div className="analytics-cards">
        {cards.map(([label, value, note]) => (
          <div className="stat-card" key={label}>
            <p>{label}</p><h2>{value || 0}</h2><span className="stat-note">{note}</span>
          </div>
        ))}
      </div>

      <section className="panel">
        <PanelHeading
          title="Record Wastage"
          subtitle="Recording wastage reduces the selected batch's available stock."
        />
        <form className="settings-form wastage-form" onSubmit={submitWastage}>
          <Field label="Product">
            <select
              required
              value={productId}
              onChange={(event) => {
                setProductId(event.target.value);
                setBatchId("");
              }}
            >
              <option value="">Select a product</option>
              {products.map((product) => (
                <option key={product.id} value={product.id}>{product.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Batch">
            <select
              required
              value={batchId}
              onChange={(event) => setBatchId(event.target.value)}
              disabled={!productId}
            >
              <option value="">Select a batch</option>
              {productBatches.map((batch) => (
                <option
                  key={batch.id}
                  value={batch.id}
                  disabled={batch.quantity <= 0}
                >
                  {batch.batch_number} · {batch.quantity} units
                </option>
              ))}
            </select>
          </Field>
          <Field label="Quantity">
            <input
              required
              type="number"
              min="1"
              max={selectedBatch?.quantity ?? undefined}
              step="1"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
              disabled={!selectedBatch || selectedBatch.quantity <= 0}
            />
          </Field>
          <Field label="Reason">
            <input
              required
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="e.g. Spoiled or damaged"
            />
          </Field>
          <div className="wastage-form-footer">
            <span>
              {selectedBatch
                ? `${selectedBatch.quantity} units currently available`
                : productId && !availableBatches.length
                  ? "No stock is available for this product's batches."
                  : "Select a product and batch to continue."}
            </span>
            <button
              className="primary-btn"
              type="submit"
              disabled={saving || !selectedBatch || selectedBatch.quantity <= 0}
            >
              {saving ? <RefreshCw className="spin" size={15} /> : <Plus size={15} />}
              {saving ? "Recording..." : "Record Wastage"}
            </button>
          </div>
        </form>
        {formError && <p className="wastage-form-error" role="alert">{formError}</p>}
        {formSuccess && <p className="wastage-form-success" role="status">{formSuccess}</p>}
      </section>

      <section className="panel">
        <PanelHeading title="Inventory Performance"
          subtitle="Current stock risk and recorded activity" />
        <div className="large-chart">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="value" fill="#6575e8" radius={[7, 7, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="wastage-chart-grid">
        <section className="panel">
          <PanelHeading title="Wastage by Product" subtitle="Units discarded by product" />
          {analytics.product_wastage?.length ? (
            <div className="wastage-chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.product_wastage} margin={{ top: 8, right: 12, bottom: 8, left: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="product" tick={{ fontSize: 10 }} />
                  <YAxis allowDecimals={false} />
                  <Tooltip formatter={(value) => [`${value} units`, "Wasted"]} />
                  <Bar dataKey="wasted_units" name="Units wasted" fill="#6575e8" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty text="No wastage has been recorded yet." />}
        </section>

        <section className="panel">
          <PanelHeading title="Wastage by Reason" subtitle="Share of discarded units by reason" />
          {analytics.reason_wastage?.length ? (
            <div className="wastage-chart">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={analytics.reason_wastage}
                    dataKey="wasted_units"
                    nameKey="reason"
                    innerRadius={55}
                    outerRadius={88}
                    paddingAngle={3}
                  >
                    {analytics.reason_wastage.map((item, index) => (
                      <Cell
                        key={item.reason}
                        fill={["#6575e8", "#20a66d", "#e89a2b", "#df712b", "#d64c55", "#9258d8"][index % 6]}
                      />
                    ))}
                  </Pie>
                  <Tooltip formatter={(value) => [`${value} units`, "Wasted"]} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty text="No wastage has been recorded yet." />}
        </section>

        <section className="panel wastage-trend-panel">
          <PanelHeading title="Monthly Wastage Trend" subtitle="Recorded units and financial loss by month" />
          {analytics.monthly_wastage?.length ? (
            <div className="wastage-chart">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={analytics.monthly_wastage} margin={{ top: 8, right: 8, bottom: 4, left: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="month" tickFormatter={formatMonth} tick={{ fontSize: 10 }} />
                  <YAxis yAxisId="units" allowDecimals={false} />
                  <YAxis yAxisId="loss" orientation="right" tickFormatter={(value) => `₹${value}`} />
                  <Tooltip
                    labelFormatter={formatMonth}
                    formatter={(value, name) => [
                      name === "Financial loss" ? formatCurrency(value) : `${value} units`,
                      name,
                    ]}
                  />
                  <Legend />
                  <Line yAxisId="units" type="monotone" dataKey="wasted_units" name="Units wasted" stroke="#6575e8" strokeWidth={2} dot={{ r: 3 }} />
                  <Line yAxisId="loss" type="monotone" dataKey="financial_loss" name="Financial loss" stroke="#df712b" strokeWidth={2} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty text="Monthly trends will appear after wastage is recorded." />}
        </section>
      </div>

      <section className="panel">
        <div className="inventory-toolbar">
          <PanelHeading
            title="Wastage History"
            subtitle={`${wastageHistory.length} recorded entries`}
          />
        </div>
        <div className="search-box">
          <Search size={18} />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search product, batch, reason or date..."
          />
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Recorded</th>
                <th>Product / Batch</th>
                <th>Quantity</th>
                <th>Reason</th>
                <th>Unit Cost</th>
                <th>Financial Loss</th>
              </tr>
            </thead>
            <tbody>
              {filteredHistory.map((record) => (
                <tr key={record.id}>
                  <td>{record.recorded_at}</td>
                  <td>
                    <strong className="table-product">{record.product_name}</strong>
                    <small>{record.category} · Batch {record.batch_number}</small>
                  </td>
                  <td>{record.quantity}</td>
                  <td>{record.reason}</td>
                  <td>{formatCurrency(record.unit_price)}</td>
                  <td>{formatCurrency(record.financial_loss)}</td>
                </tr>
              ))}
              {!filteredHistory.length && (
                <tr>
                  <td colSpan="6">
                    <Empty text={wastageHistory.length ? "No records match your search." : "No wastage history has been recorded yet."} />
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <PanelHeading title="Batches at Risk" subtitle="Near-expiry and urgent inventory" />
        {batches.filter((b) => ["Near Expiry", "Urgent"].includes(b.status)).map((b) => (
          <div className="alert-row" key={b.id}>
            <div className="alert-details">
              <strong>{b.name} · {b.batch_number}</strong>
              <small>{b.quantity} units · {b.days_left} days remaining</small>
            </div>
            <StatusBadge status={b.status} />
          </div>
        ))}
      </section>
      <p className="info-note">
        Recorded wastage is based on entries submitted by the store. At-risk stock is an estimate from current batch quantities.
      </p>
    </>
  );
}

// --------------------------------------------------
// SETTINGS
// --------------------------------------------------

function SettingsPage({ settings, setSettings, onSave }) {
  function update(key, value) {
    setSettings((current) => ({ ...current, [key]: value }));
  }

  return (
    <section className="panel settings-panel">
      <PanelHeading title="Expiry Threshold Configuration"
        subtitle="Set the number of days used to classify batches." />
      <form onSubmit={onSave} className="settings-form">
        <Field label="Urgent threshold (days)">
          <input type="number" min="0" value={settings.urgent_days ?? 2}
            onChange={(e) => update("urgent_days", e.target.value)} />
        </Field>
        <Field label="Near-expiry starts at (days)">
          <input type="number" min="0" value={settings.near_expiry_min_days ?? 3}
            onChange={(e) => update("near_expiry_min_days", e.target.value)} />
        </Field>
        <Field label="Safe threshold (days)">
          <input type="number" min="0" value={settings.safe_days ?? 7}
            onChange={(e) => update("safe_days", e.target.value)} />
        </Field>
        <button className="primary-btn" type="submit">Save Settings</button>
      </form>
      <div className="info-note">
        Expired: past expiry date. Urgent: within urgent threshold.
        Near Expiry: above urgent and up to safe threshold.
        Safe: above safe threshold.
      </div>
    </section>
  );
}

// --------------------------------------------------
// CUSTOMER PAGE
// --------------------------------------------------

function CustomerPage({ token }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();

    async function loadCustomerBatch() {
      setLoading(true);
      setError("");

      try {
        const response = await fetch(
          `${API}/public/batch/${encodeURIComponent(token)}`,
          { signal: controller.signal }
        );
        const result = await response.json();

        if (!response.ok) {
          throw new Error(
            response.status === 404
              ? "This QR code is invalid or the batch is no longer available."
              : result.error || "Could not load product information."
          );
        }

        setData(result);
      } catch (requestError) {
        if (requestError.name !== "AbortError") {
          setError(requestError.message || "Could not load product information.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    loadCustomerBatch();
    return () => controller.abort();
  }, [token]);

  return (
    <div className="customer-page">
      <div className="customer-card" aria-live="polite">
        <div className="customer-brand">
          <div className="customer-brand-mark"><ShieldCheck size={25} /></div>
          <div><strong>ExpiryGuard</strong><small>PRODUCT TRANSPARENCY</small></div>
        </div>
        {loading && (
          <div className="customer-state">
            <RefreshCw className="spin" size={27} />
            <p>Verifying product information...</p>
          </div>
        )}
        {!loading && error && (
          <div className="customer-state customer-invalid">
            <div className="customer-state-icon"><AlertTriangle size={25} /></div>
            <h1>Product information unavailable</h1>
            <p>{error}</p>
            <span>Check that you scanned a valid ExpiryGuard batch QR code.</span>
          </div>
        )}
        {!loading && data && (
          <>
            <div className="customer-product-header">
              <span className="eyebrow">VERIFIED BATCH INFORMATION</span>
              <span className={`customer-status ${statusClass[data.status] || ""}`}>
                {data.status}
              </span>
              <h1>{data.product_name}</h1>
              <p>{data.category} <span aria-hidden="true">·</span> Batch {data.batch_number}</p>
            </div>
            <div className={`customer-expiry customer-expiry-${statusClass[data.status] || "safe"}`}>
              <div className="customer-expiry-icon"><CalendarDays size={21} /></div>
              <div className="customer-expiry-copy">
                <small>Best before</small>
                <strong>{data.expiry_date}</strong>
                <span>
                  {data.days_remaining < 0
                    ? `Expired ${Math.abs(data.days_remaining)} ${Math.abs(data.days_remaining) === 1 ? "day" : "days"} ago`
                    : data.days_remaining === 0
                      ? "Expires today"
                      : `${data.days_remaining} days remaining`}
                </span>
              </div>
            </div>
            <div className="customer-price-card">
              <div className="customer-price-heading">
                <Tag size={17} />
                <span>{data.eligible_discount ? "YOUR AVAILABLE OFFER" : "PRODUCT PRICE"}</span>
              </div>
              {data.eligible_discount ? (
                <>
                  <div className="customer-discount-line">
                    <strong>{data.eligible_discount.discount_percent}% OFF</strong>
                    <span>Original ₹{Number(data.original_price).toFixed(2)}</span>
                  </div>
                  <div className="customer-final-price">₹{Number(data.eligible_discount.final_price).toFixed(2)}</div>
                </>
              ) : (
                <div className="customer-final-price">₹{Number(data.original_price).toFixed(2)}</div>
              )}
            </div>
            {data.status === "Expired" ? (
              <div className="customer-warning customer-expired-warning" role="alert">
                <AlertTriangle size={20} />
                <div><strong>EXPIRED – NOT FOR SALE</strong><span>This product has passed its expiry date and must not be purchased.</span></div>
              </div>
            ) : (
              <div className="customer-warning">
                {data.eligible_discount
                  ? "Discount eligibility is calculated from the store's active offer rules."
                  : "No discount is currently available for this batch."}
                {" "}Please check the expiry date before purchase.
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// --------------------------------------------------
// SHARED COMPONENTS
// --------------------------------------------------

function PanelHeading({ title, subtitle }) {
  return (
    <div className="panel-heading">
      <div><h2>{title}</h2><p>{subtitle}</p></div>
    </div>
  );
}

function StatusBadge({ status }) {
  return <span className={`status-badge ${statusClass[status] || ""}`}>{status}</span>;
}

function Empty({ text }) {
  return <div className="empty-state">{text}</div>;
}

function Field({ label, children }) {
  return <label className="form-field"><span>{label}</span>{children}</label>;
}

function Modal({ title, children, onClose }) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-heading">
          <h2>{title}</h2>
          <button onClick={onClose}><X size={20} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export default App;