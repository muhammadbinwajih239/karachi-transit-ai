"""Premium dark navy, teal & white design system for Karachi Transit AI."""

KARACHI_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

    :root {
        --kt-navy: #0A1628;
        --kt-navy-light: #122645;
        --kt-teal: #0D9488;
        --kt-teal-dark: #0F766E;
        --kt-aqua: #2DD4BF;
        --kt-canvas: #F4F7FA;
        --kt-white: #FFFFFF;
        --kt-border: #E2E8F0;
        --kt-border-strong: #CBD5E1;
        --kt-text: #0F172A;
        --kt-muted: #475569;
        --kt-subtle: #64748B;
        --kt-amber-bg: #FEF3C7;
        --kt-amber-text: #92400E;
        --kt-amber-border: #F59E0B;
        --kt-green-bg: #DCFCE7;
        --kt-green-text: #166534;
        --kt-green-border: #10B981;
        --kt-red-bg: #FEE2E2;
        --kt-red-text: #991B1B;
        --kt-red-border: #EF4444;
        --kt-shadow-sm: 0 1px 3px rgba(10, 22, 40, 0.05), 0 1px 2px rgba(10, 22, 40, 0.04);
        --kt-shadow-md: 0 8px 24px rgba(10, 22, 40, 0.08);
        --kt-shadow-lg: 0 18px 42px rgba(10, 22, 40, 0.14);
        --kt-radius: 14px;
    }

    /* Global surface & clean typography */
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        color: var(--kt-text);
    }
    h1, h2, h3, h4, .kt-display {
        font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important;
        letter-spacing: -0.025em;
    }

    /* Hide Streamlit chrome clutter while keeping full functionality */
    #MainMenu { visibility: hidden; }
    footer { visibility: hidden; }
    header[data-testid="stHeader"] {
        background: transparent;
        height: 0.75rem;
    }
    [data-testid="stToolbar"] { display: none; }

    .stApp {
        background-color: var(--kt-canvas);
    }
    .block-container {
        padding-top: 0.85rem !important;
        padding-bottom: 3rem !important;
        max-width: 1260px !important;
    }

    /* Top Navigation Bar */
    .st-key-kt_navbar {
        background: rgba(255, 255, 255, 0.96);
        border: 1px solid var(--kt-border);
        border-radius: 16px;
        padding: 0.55rem 1rem !important;
        margin-bottom: 1.25rem;
        box-shadow: var(--kt-shadow-sm);
        backdrop-filter: blur(8px);
    }
    .kt-brand {
        display: flex;
        align-items: center;
        gap: 0.65rem;
        padding: 0.15rem 0;
    }
    .kt-brand-mark {
        width: 36px;
        height: 36px;
        border-radius: 10px;
        background: linear-gradient(135deg, #0A1628 0%, #0D9488 100%);
        color: #FFFFFF;
        display: flex;
        align-items: center;
        justify-content: center;
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-weight: 800;
        font-size: 0.95rem;
        box-shadow: 0 4px 10px rgba(13, 148, 136, 0.25);
        flex-shrink: 0;
    }
    .kt-brand-text {
        line-height: 1.15;
    }
    .kt-brand-name {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-weight: 800;
        font-size: 1rem;
        color: var(--kt-navy);
        letter-spacing: -0.02em;
    }
    .kt-brand-tag {
        font-size: 0.69rem;
        font-weight: 600;
        color: var(--kt-teal-dark);
        text-transform: uppercase;
        letter-spacing: 0.06em;
    }

    /* Navbar Buttons */
    .st-key-kt_navbar .stButton > button {
        border-radius: 10px !important;
        font-size: 0.86rem !important;
        font-weight: 600 !important;
        padding: 0.45rem 0.5rem !important;
        min-height: 2.35rem !important;
        border: 1px solid transparent !important;
        transition: all 0.18s ease !important;
        white-space: nowrap !important;
    }
    .st-key-kt_navbar .stButton > button[kind="secondary"] {
        background: transparent !important;
        color: var(--kt-muted) !important;
    }
    .st-key-kt_navbar .stButton > button[kind="secondary"]:hover {
        background: #F1F5F9 !important;
        color: var(--kt-navy) !important;
    }
    .st-key-kt_navbar .stButton > button[kind="primary"] {
        background: var(--kt-navy) !important;
        color: #FFFFFF !important;
        border-color: var(--kt-navy) !important;
        box-shadow: 0 4px 12px rgba(10, 22, 40, 0.18) !important;
    }

    /* Premium Global Button Polish */
    .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        transition: all 0.18s ease !important;
    }
    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
        background: linear-gradient(135deg, #0D9488 0%, #0F766E 100%) !important;
        border: none !important;
        color: #FFFFFF !important;
        box-shadow: 0 6px 16px rgba(13, 148, 136, 0.28) !important;
    }
    .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {
        background: linear-gradient(135deg, #0F766E 0%, #0A1628 100%) !important;
        transform: translateY(-1px);
    }

    /* Home Hero Banner */
    .kt-hero {
        position: relative;
        overflow: hidden;
        background:
            radial-gradient(circle at 82% 24%, rgba(45, 212, 191, 0.24) 0%, rgba(45, 212, 191, 0) 42%),
            radial-gradient(circle at 12% 85%, rgba(13, 148, 136, 0.22) 0%, rgba(13, 148, 136, 0) 45%),
            linear-gradient(135deg, #07111F 0%, #0A1628 48%, #0E2942 100%);
        border-radius: 22px;
        padding: 2.8rem 2.6rem 3.4rem 2.6rem;
        color: #FFFFFF;
        box-shadow: var(--kt-shadow-lg);
        margin-bottom: -1.85rem;
    }
    .kt-hero-grid {
        position: absolute;
        inset: 0;
        background-image:
            linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px),
            linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px);
        background-size: 38px 38px;
        pointer-events: none;
    }
    .kt-hero-content {
        position: relative;
        z-index: 2;
        max-width: 780px;
    }
    .kt-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 0.45rem;
        padding: 0.3rem 0.85rem;
        border-radius: 999px;
        background: rgba(45, 212, 191, 0.14);
        border: 1px solid rgba(45, 212, 191, 0.38);
        color: #99F6E4;
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        margin-bottom: 1rem;
    }
    .kt-hero-demo-tag {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.3rem 0.8rem;
        border-radius: 999px;
        background: rgba(245, 158, 11, 0.18);
        border: 1px solid rgba(251, 191, 36, 0.55);
        color: #FDE68A;
        font-size: 0.74rem;
        font-weight: 700;
        margin-left: 0.5rem;
    }
    .kt-hero-verified-tag {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.3rem 0.8rem;
        border-radius: 999px;
        background: rgba(16, 185, 129, 0.18);
        border: 1px solid rgba(52, 211, 153, 0.5);
        color: #A7F3D0;
        font-size: 0.74rem;
        font-weight: 700;
        margin-left: 0.5rem;
    }
    .kt-hero h1 {
        font-size: 2.9rem;
        line-height: 1.08;
        font-weight: 800;
        color: #FFFFFF;
        margin: 0 0 0.85rem 0;
        letter-spacing: -0.035em;
    }
    .kt-hero-accent {
        color: #5EEAD4;
    }
    .kt-hero p {
        font-size: 1.06rem;
        line-height: 1.6;
        color: #CBD5E1;
        margin: 0;
        max-width: 650px;
    }

    /* Elevated Search Card overlapping Hero */
    .st-key-kt_hero_search {
        position: relative;
        z-index: 5;
        background: #FFFFFF !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 18px !important;
        padding: 1.4rem 1.55rem 1.15rem 1.55rem !important;
        margin: 0 0.85rem 1.4rem 0.85rem !important;
        box-shadow: 0 18px 38px rgba(10, 22, 40, 0.12) !important;
    }
    .st-key-kt_hero_search label p {
        font-size: 0.74rem !important;
        font-weight: 700 !important;
        text-transform: uppercase !important;
        letter-spacing: 0.06em !important;
        color: var(--kt-muted) !important;
    }
    .st-key-kt_hero_search .stButton > button[kind="primary"] {
        min-height: 2.85rem !important;
        font-size: 0.96rem !important;
        font-weight: 700 !important;
        border-radius: 12px !important;
    }

    /* Shortcut chips */
    .st-key-kt_shortcuts .stButton > button {
        background: #FFFFFF !important;
        border: 1px solid var(--kt-border) !important;
        color: var(--kt-navy) !important;
        border-radius: 12px !important;
        font-size: 0.82rem !important;
        font-weight: 600 !important;
        padding: 0.45rem 0.85rem !important;
        min-height: 2.5rem !important;
        box-shadow: var(--kt-shadow-sm) !important;
    }
    .st-key-kt_shortcuts .stButton > button:hover {
        border-color: var(--kt-teal) !important;
        color: var(--kt-teal-dark) !important;
        background: #F0FDFA !important;
    }

    /* Prompt starter buttons on AI page */
    .st-key-kt_prompt_chips .stButton > button {
        background: #FFFFFF !important;
        border: 1px solid var(--kt-border) !important;
        color: var(--kt-navy) !important;
        border-radius: 12px !important;
        font-size: 0.8rem !important;
        font-weight: 600 !important;
        padding: 0.5rem 0.75rem !important;
        min-height: 3.1rem !important;
        box-shadow: var(--kt-shadow-sm) !important;
    }
    .st-key-kt_prompt_chips .stButton > button:hover {
        border-color: var(--kt-teal) !important;
        color: var(--kt-teal-dark) !important;
        background: #F0FDFA !important;
    }

    /* Section Headings */
    .kt-section-head {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        margin: 1.55rem 0 0.75rem 0;
    }
    .kt-section-title {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 1.2rem;
        font-weight: 800;
        color: var(--kt-navy);
        margin: 0;
    }
    .kt-section-sub {
        font-size: 0.84rem;
        color: var(--kt-subtle);
        margin: 0.15rem 0 0 0;
    }

    /* Page Sub-header (for Plan Journey, AI, Alerts, Transport Info) */
    .kt-page-header {
        background: linear-gradient(125deg, #0A1628 0%, #102A45 100%);
        border-radius: 18px;
        padding: 1.45rem 1.8rem;
        color: #FFFFFF;
        margin-bottom: 1.2rem;
        border-left: 5px solid #2DD4BF;
        box-shadow: var(--kt-shadow-md);
    }
    .kt-page-header h2 {
        margin: 0;
        font-size: 1.6rem;
        font-weight: 800;
        color: #FFFFFF;
    }
    .kt-page-header p {
        margin: 0.3rem 0 0 0;
        font-size: 0.94rem;
        color: #CBD5E1;
    }

    /* Statistics Cards */
    .kt-stat-card {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-radius: 14px;
        padding: 1.1rem 1.2rem;
        box-shadow: var(--kt-shadow-sm);
        height: 100%;
    }
    .kt-stat-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 0.5rem;
    }
    .kt-stat-label {
        font-size: 0.74rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--kt-subtle);
    }
    .kt-stat-dot {
        width: 10px;
        height: 10px;
        border-radius: 50%;
    }
    .kt-stat-value {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 1.75rem;
        font-weight: 800;
        color: var(--kt-navy);
        line-height: 1.1;
    }
    .kt-stat-meta {
        font-size: 0.78rem;
        color: var(--kt-muted);
        margin-top: 0.35rem;
    }
    .kt-stat-split {
        display: inline-block;
        padding: 0.14rem 0.5rem;
        border-radius: 6px;
        font-size: 0.72rem;
        font-weight: 700;
        margin-top: 0.45rem;
        background: #F1F5F9;
        color: var(--kt-navy);
    }

    /* Sample Trip Cards on Home */
    .kt-sample-meta {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-radius: 14px;
        padding: 1rem 1.1rem 0.85rem 1.1rem;
        box-shadow: var(--kt-shadow-sm);
        margin-bottom: 0.45rem;
        min-height: 112px;
    }

    /* Modern Journey Result Cards */
    .kt-route-card {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-left: 5px solid var(--kt-teal);
        border-radius: 16px;
        padding: 1.15rem 1.25rem;
        margin-bottom: 0.65rem;
        box-shadow: var(--kt-shadow-sm);
        transition: box-shadow 0.18s ease, border-color 0.18s ease;
    }
    .kt-route-card-selected {
        border-color: var(--kt-teal);
        box-shadow: 0 10px 24px rgba(13, 148, 136, 0.14);
        background: #FCFFFE;
    }
    .kt-route-card-transfer {
        border-left-color: #D97706;
    }
    .kt-route-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 0.6rem;
        margin-bottom: 0.65rem;
        flex-wrap: wrap;
    }
    .kt-route-title {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 1.04rem;
        font-weight: 800;
        color: var(--kt-navy);
    }
    .kt-leg-box {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 11px;
        padding: 0.7rem 0.85rem;
        margin: 0.45rem 0;
    }
    .kt-leg-stops {
        font-size: 0.9rem;
        font-weight: 600;
        color: var(--kt-navy);
        margin-top: 0.28rem;
    }
    .kt-leg-detail {
        font-size: 0.79rem;
        color: var(--kt-subtle);
        margin-top: 0.15rem;
    }
    .kt-transfer-divider {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        font-size: 0.76rem;
        font-weight: 700;
        color: #92400E;
        background: #FFFBEB;
        border: 1px dashed #F59E0B;
        border-radius: 8px;
        padding: 0.3rem 0.65rem;
        margin: 0.35rem 0;
    }
    .kt-fare-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        border-top: 1px solid #EEF2F6;
        margin-top: 0.7rem;
        padding-top: 0.6rem;
        font-size: 0.84rem;
    }
    .kt-fare-verified {
        font-weight: 800;
        color: #166534;
    }
    .kt-fare-hidden {
        font-weight: 600;
        color: #64748B;
    }

    /* Badges */
    .kt-badge {
        display: inline-block;
        padding: 0.18rem 0.58rem;
        border-radius: 999px;
        font-size: 0.71rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        margin-right: 0.3rem;
        margin-bottom: 0.15rem;
        color: #FFFFFF;
    }
    .kt-badge-direct { background: #0D9488; }
    .kt-badge-transfer { background: #0A1628; }
    .kt-badge-demo {
        background: var(--kt-amber-bg);
        color: var(--kt-amber-text);
        border: 1px solid #FCD34D;
    }
    .kt-badge-verified {
        background: var(--kt-green-bg);
        color: var(--kt-green-text);
        border: 1px solid #86EFAC;
    }
    .kt-badge-high {
        background: var(--kt-red-bg);
        color: var(--kt-red-text);
        border: 1px solid #FCA5A5;
    }
    .kt-badge-medium {
        background: var(--kt-amber-bg);
        color: var(--kt-amber-text);
        border: 1px solid #FCD34D;
    }
    .kt-badge-low {
        background: #CCFBF1;
        color: #115E59;
        border: 1px solid #5EEAD4;
    }

    /* Map Card Frame */
    .kt-map-header {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-bottom: none;
        border-radius: 16px 16px 0 0;
        padding: 0.85rem 1.1rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.45rem;
    }
    .kt-map-title {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 0.96rem;
        font-weight: 800;
        color: var(--kt-navy);
    }
    .kt-legend-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.65rem;
        font-size: 0.76rem;
        color: var(--kt-muted);
    }
    .kt-legend-dot {
        width: 10px;
        height: 4px;
        display: inline-block;
        border-radius: 2px;
        margin-right: 4px;
        vertical-align: middle;
    }

    /* Alert Cards */
    .kt-alert-card {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-radius: 14px;
        padding: 1.05rem 1.2rem;
        margin-bottom: 0.65rem;
        box-shadow: var(--kt-shadow-sm);
    }
    .kt-alert-demo {
        border-left: 5px solid #F59E0B;
        background: #FFFDF7;
    }
    .kt-alert-verified {
        border-left: 5px solid #10B981;
        background: #F6FEF9;
    }
    .kt-alert-high {
        border-left-color: #EF4444;
    }
    .kt-alert-expired {
        opacity: 0.62;
    }
    .kt-alert-title {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-size: 1.02rem;
        font-weight: 700;
        color: var(--kt-navy);
        margin: 0.4rem 0 0.25rem 0;
    }
    .kt-alert-desc {
        font-size: 0.9rem;
        color: #334155;
        line-height: 1.5;
        margin-bottom: 0.5rem;
    }
    .kt-alert-meta {
        display: flex;
        flex-wrap: wrap;
        gap: 0.9rem;
        font-size: 0.78rem;
        color: var(--kt-subtle);
    }

    /* Modern Chat Bubbles */
    [data-testid="stChatMessage"] {
        border-radius: 16px !important;
        padding: 0.95rem 1.15rem !important;
        margin-bottom: 0.65rem !important;
        border: 1px solid var(--kt-border) !important;
        box-shadow: var(--kt-shadow-sm) !important;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        background: #FFFFFF !important;
        border-left: 4px solid var(--kt-teal) !important;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        background: #0A1628 !important;
        border-color: #0A1628 !important;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p,
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) li,
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) span {
        color: #F8FAFC !important;
    }

    /* Vehicle Info Cards */
    .kt-vehicle-card {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        border-radius: 14px;
        padding: 1rem 1.15rem;
        box-shadow: var(--kt-shadow-sm);
        height: 100%;
    }
    .kt-vehicle-stripe {
        height: 4px;
        border-radius: 999px;
        margin-bottom: 0.7rem;
    }
    .kt-vehicle-name {
        font-family: 'Plus Jakarta Sans', sans-serif;
        font-weight: 800;
        font-size: 1.05rem;
        color: var(--kt-navy);
    }
    .kt-vehicle-count {
        font-size: 0.85rem;
        color: var(--kt-muted);
        margin-top: 0.15rem;
    }

    /* Honest Notice Strip */
    .kt-notice {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
        padding: 0.72rem 1rem;
        border-radius: 12px;
        font-size: 0.85rem;
        margin-bottom: 0.9rem;
        flex-wrap: wrap;
    }
    .kt-notice-amber {
        background: #FFFBEB;
        border: 1px solid #FCD34D;
        color: #92400E;
    }
    .kt-notice-slate {
        background: #FFFFFF;
        border: 1px solid var(--kt-border);
        color: var(--kt-muted);
    }
    .kt-notice-teal {
        background: #F0FDFA;
        border: 1px solid #99F6E4;
        color: #115E59;
    }

    /* Empty State Card */
    .kt-empty-card {
        background: #FFFFFF;
        border: 1px dashed var(--kt-border-strong);
        border-radius: 16px;
        padding: 2rem 1.4rem;
        text-align: center;
    }
    .kt-empty-card h4 {
        color: var(--kt-navy);
        margin: 0.35rem 0 0.3rem 0;
    }
    .kt-empty-card p {
        color: var(--kt-subtle);
        font-size: 0.9rem;
        margin: 0;
    }

    /* Admin Gate Banner */
    .kt-admin-banner {
        background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%);
        color: #F8FAFC;
        border-radius: 14px;
        padding: 1rem 1.25rem;
        margin: 0.6rem 0 1rem 0;
        border-left: 4px solid #F59E0B;
    }

    /* Subtle Footer */
    .kt-footer {
        border-top: 1px solid var(--kt-border);
        margin-top: 2.2rem;
        padding-top: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.5rem;
        font-size: 0.79rem;
        color: var(--kt-subtle);
    }

    /* Premium route and passenger experience polish */
    .kt-route-card {
        transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
    }
    .kt-route-card:hover {
        transform: translateY(-3px);
        box-shadow: 0 16px 38px rgba(10, 22, 40, 0.12);
        border-color: #99F6E4;
    }
    .kt-leg-box {
        position: relative;
        transition: background 0.18s ease;
    }
    .kt-leg-box:hover {
        background: #F8FAFC;
    }
    .kt-section-head {
        animation: kt-fade-up 0.35s ease both;
    }
    .kt-sample-meta {
        transition: transform 0.18s ease, box-shadow 0.18s ease;
    }
    .kt-sample-meta:hover {
        transform: translateY(-2px);
        box-shadow: 0 12px 28px rgba(10, 22, 40, 0.10);
    }
    [data-testid="stChatMessage"] {
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        box-shadow: 0 4px 14px rgba(10, 22, 40, 0.05);
    }
    [data-testid="stDataFrame"] {
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        overflow: hidden;
    }
    @keyframes kt-fade-up {
        from { opacity: 0; transform: translateY(7px); }
        to { opacity: 1; transform: translateY(0); }
    }

    /* Responsive adjustments */
    @media (max-width: 768px) {
        .kt-hero {
            padding: 2rem 1.35rem 2.8rem 1.35rem;
        }
        .kt-hero h1 {
            font-size: 2rem;
        }
        .st-key-kt_hero_search {
            margin: 0 0 1.2rem 0 !important;
            padding: 1.05rem !important;
        }
        .st-key-kt_navbar {
            overflow-x: hidden;
        }
        .st-key-kt_navbar button {
            min-height: 2.25rem;
            font-size: 0.74rem;
            padding-left: 0.35rem !important;
            padding-right: 0.35rem !important;
        }
        [data-testid="stHorizontalBlock"] {
            flex-wrap: wrap;
        }
        .kt-footer {
            align-items: flex-start;
        }
    }
</style>
"""
