import type { ReactNode } from "react";
import { BottomNav } from "./BottomNav";
import styles from "./Screen.module.css";

interface ScreenProps {
  children: ReactNode;
  /** Tampilkan navigasi utama (sticky top bar di desktop, fixed bottom bar di mobile). */
  showNav?: boolean;
}

/** Pembungkus layar: area konten utama + navigasi responsif. */
export function Screen({ children, showNav = false }: ScreenProps) {
  return (
    <>
      <main
        className={`${styles.content} ${showNav ? styles.withNav : ""} scroll-area`}
      >
        {children}
      </main>
      {showNav && <BottomNav />}
    </>
  );
}
