import { NavLink } from "react-router-dom";
import {
  ChartIcon,
  HistoryIcon,
  HouseIcon,
  SettingsIcon,
  ShieldCheckIcon,
} from "./Icons";
import styles from "./BottomNav.module.css";

const ITEMS = [
  { to: "/home", label: "Beranda", Icon: HouseIcon },
  { to: "/history", label: "Riwayat", Icon: HistoryIcon },
  { to: "/stats", label: "Statistik", Icon: ChartIcon },
  { to: "/settings", label: "Pengaturan", Icon: SettingsIcon },
];

export function BottomNav() {
  return (
    <nav className={styles.nav} aria-label="Navigasi utama">
      <div className={styles.inner}>
        <div className={styles.brand}>
          <span className={styles.brandBadge}>
            <ShieldCheckIcon size={18} color="#ffffff" strokeWidth={2.2} />
          </span>
          <span className={styles.brandText}>LinkSentinel</span>
        </div>
        <div className={styles.items}>
          {ITEMS.map(({ to, label, Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `${styles.item} ${isActive ? styles.active : ""}`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    size={19}
                    color={isActive ? "#ffffff" : "var(--color-text-secondary)"}
                  />
                  <span className={styles.label}>{label}</span>
                </>
              )}
            </NavLink>
          ))}
        </div>
      </div>
    </nav>
  );
}
