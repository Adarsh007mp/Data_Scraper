import React, { useMemo, useState, useEffect, useRef } from "react";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const LOADING_MESSAGES = [
  "Geocoding location...",
  "Searching hostels & PGs...",
  "Searching women's hostels...",
  "Searching men's hostels...",
  "Fetching place details...",
  "Saving to database...",
  "Creating Google Sheet...",
];

const COLUMNS = [
  { key: "name", label: "Name", pinned: true },
  { key: "phone", label: "Phone" },
  { key: "street", label: "Street" },
  { key: "city", label: "City" },
  { key: "state", label: "State" },
  { key: "status", label: "Status" },
  { key: "type", label: "Type" },
  { key: "sub_type", label: "Subtype" },
  { key: "website", label: "Website" },
  { key: "location_link", label: "Maps" },
  { key: "about", label: "About" },
  { key: "latitude", label: "Lat" },
  { key: "longitude", label: "Long" },
  { key: "photo_url", label: "Photo" },
];

function StatusBadge({ value }) {
  if (!value) return <span className="text-muted">—</span>;
  const cls =
    value.toLowerCase() === "open"
      ? "badge badge-open"
      : value.toLowerCase() === "closed"
      ? "badge badge-closed"
      : "badge badge-neutral";
  return <span className={cls}>{value}</span>;
}

function App() {
  const [location, setLocation] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [loadingStep, setLoadingStep] = useState(0);
  const [error, setError] = useState("");
  const [results, setResults] = useState([]);
  const [stats, setStats] = useState(null);
  const [sheetUrl, setSheetUrl] = useState(null);
  const [showTable, setShowTable] = useState(false);
  const inputRef = useRef(null);
  const stepTimer = useRef(null);

  useEffect(() => {
    if (inputRef.current) inputRef.current.focus();
  }, []);

  useEffect(() => {
    if (isLoading) {
      setLoadingStep(0);
      stepTimer.current = setInterval(() => {
        setLoadingStep((s) => (s + 1) % LOADING_MESSAGES.length);
      }, 2200);
    } else {
      clearInterval(stepTimer.current);
    }
    return () => clearInterval(stepTimer.current);
  }, [isLoading]);

  const flattenedResults = useMemo(
    () =>
      results.map((item) => ({
        ...item,
        street: item.address?.street || "",
        city: item.address?.city || "",
        state: item.address?.state || "",
      })),
    [results]
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setStats(null);
    setSheetUrl(null);
    setResults([]);
    setShowTable(false);

    if (!location.trim()) {
      setError("Please enter a location to search.");
      return;
    }

    setIsLoading(true);

    try {
      const response = await fetch(`${API_BASE_URL}/scrape`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ location: location.trim() }),
      });

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || "Unexpected error occurred.");
      }

      const data = await response.json();
      setResults(data.data || []);
      setSheetUrl(data.sheet_url || null);
      setStats({
        total: data.count || 0,
        newRecords: data.new_count || 0,
        location: location.trim(),
      });

      setTimeout(() => setShowTable(true), 300);
    } catch (err) {
      setError(err.message || "Failed to connect to backend.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleDownloadCsv = () => {
    if (!flattenedResults.length) return;

    const headerRow = COLUMNS.map((c) => `"${c.label}"`).join(",");
    const rows = flattenedResults.map((row) =>
      COLUMNS.map((col) => `"${String(row[col.key] ?? "").replace(/"/g, '""')}"`).join(",")
    );

    const csv = [headerRow, ...rows].join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });

    const safeLocation = location.trim().replace(/\s+/g, "_").toLowerCase() || "location";
    const filename = `hostels_${safeLocation}_${new Date().toISOString().split("T")[0]}.csv`;

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const hasResults = flattenedResults.length > 0;

  return (
    <div className="app-root">
      {/* Animated background orbs */}
      <div className="bg-orb orb-1" />
      <div className="bg-orb orb-2" />
      <div className="bg-orb orb-3" />

      <div className="card">
        {/* Header */}
        <div className="card-header">
          <div className="logo-mark">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
              <polyline points="9 22 9 12 15 12 15 22" />
            </svg>
          </div>
          <div className="header-text">
            <h1>Find My Hostel</h1>
            <p>Scrape hostels, PGs &amp; accommodations from Google Maps — saved to MongoDB &amp; Google Sheets.</p>
          </div>
        </div>

        {/* Search Form */}
        <form className="search-form" onSubmit={handleSubmit}>
          <div className="search-input-wrap">
            <svg className="search-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <input
              ref={inputRef}
              type="text"
              placeholder="Enter a city or area, e.g. Koramangala, Bangalore"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              disabled={isLoading}
              autoComplete="off"
            />
          </div>
          <button type="submit" className="btn-primary" disabled={isLoading}>
            {isLoading ? (
              <>
                <span className="btn-spinner" />
                Scraping...
              </>
            ) : (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" />
                </svg>
                Scrape Data
              </>
            )}
          </button>
        </form>

        {/* Loading Overlay */}
        {isLoading && (
          <div className="loading-overlay">
            <div className="loading-ring">
              <svg width="60" height="60" viewBox="0 0 60 60">
                <circle cx="30" cy="30" r="26" fill="none" stroke="rgba(56,189,248,0.15)" strokeWidth="4" />
                <circle cx="30" cy="30" r="26" fill="none" stroke="#38bdf8" strokeWidth="4"
                  strokeDasharray="164" strokeDashoffset="41"
                  strokeLinecap="round"
                  className="ring-arc"
                />
              </svg>
            </div>
            <p className="loading-step">{LOADING_MESSAGES[loadingStep]}</p>
            <div className="loading-dots">
              {LOADING_MESSAGES.map((_, i) => (
                <span key={i} className={`dot ${i === loadingStep ? "dot-active" : ""}`} />
              ))}
            </div>
          </div>
        )}

        {/* Error */}
        {!isLoading && error && (
          <div className="alert alert-error">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
            {error}
          </div>
        )}

        {/* Stats + Actions */}
        {!isLoading && stats && (
          <div className="results-meta">
            <div className="stats-row">
              <div className="stat-card">
                <span className="stat-value">{stats.total}</span>
                <span className="stat-label">Total Found</span>
              </div>
              <div className="stat-card">
                <span className="stat-value highlight">{stats.newRecords}</span>
                <span className="stat-label">New Records</span>
              </div>
              <div className="stat-card">
                <span className="stat-value">{stats.location}</span>
                <span className="stat-label">Location</span>
              </div>
            </div>

            {stats.total === 0 && (
              <div className="alert alert-info">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10" /><line x1="12" y1="16" x2="12" y2="12" /><line x1="12" y1="8" x2="12.01" y2="8" />
                </svg>
                No listings found for this location. Try a broader area.
              </div>
            )}

            <div className="action-row">
              {sheetUrl ? (
                <a href={sheetUrl} target="_blank" rel="noreferrer" className="btn-sheet">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                    <line x1="16" y1="13" x2="8" y2="13" /><line x1="16" y1="17" x2="8" y2="17" />
                    <polyline points="10 9 9 9 8 9" />
                  </svg>
                  Open Google Sheet
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
                    <polyline points="15 3 21 3 21 9" /><line x1="10" y1="14" x2="21" y2="3" />
                  </svg>
                </a>
              ) : (
                <div className="btn-sheet btn-sheet-disabled" title="Set up GOOGLE_SERVICE_ACCOUNT_JSON to enable">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                  </svg>
                  Sheet Not Configured
                </div>
              )}

              {hasResults && (
                <button className="btn-secondary" onClick={handleDownloadCsv}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                    <polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" />
                  </svg>
                  Download CSV
                </button>
              )}
            </div>

            {sheetUrl && (
              <div className="sheet-link-bar">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#4ade80" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
                  <polyline points="22 4 12 14.01 9 11.01" />
                </svg>
                <span>Google Sheet created:</span>
                <a href={sheetUrl} target="_blank" rel="noreferrer">{sheetUrl}</a>
              </div>
            )}
          </div>
        )}

        {/* Data Table */}
        {hasResults && showTable && (
          <div className="table-section">
            <div className="table-header">
              <span className="table-title">Scraped Data</span>
              <span className="record-count">{flattenedResults.length} records</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th className="th-num">#</th>
                    {COLUMNS.map((col) => (
                      <th key={col.key}>{col.label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {flattenedResults.map((row, index) => (
                    <tr key={index} style={{ animationDelay: `${Math.min(index * 30, 600)}ms` }} className="table-row-enter">
                      <td className="td-num">{index + 1}</td>
                      {COLUMNS.map((col) => {
                        const value = row[col.key];

                        if (col.key === "status") {
                          return (
                            <td key={col.key}>
                              <StatusBadge value={value} />
                            </td>
                          );
                        }
                        if ((col.key === "website" || col.key === "location_link" || col.key === "photo_url") && value) {
                          const label =
                            col.key === "website" ? "Visit" :
                            col.key === "location_link" ? "Maps" : "Photo";
                          return (
                            <td key={col.key}>
                              <a href={value} target="_blank" rel="noreferrer" className="table-link">
                                {label}
                                <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                                  <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
                                  <polyline points="15 3 21 3 21 9" /><line x1="10" y1="14" x2="21" y2="3" />
                                </svg>
                              </a>
                            </td>
                          );
                        }
                        return (
                          <td key={col.key} title={value ?? ""}>
                            {value ? (
                              <span className="cell-text">{value}</span>
                            ) : (
                              <span className="text-muted">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
