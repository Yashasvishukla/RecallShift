import { useSyncExternalStore, useEffect } from "react";
import type { AnchorHTMLAttributes } from "react";

function subscribe(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}
function path() {
  return location.hash.startsWith("#/") ? location.hash.slice(1) : "/dashboard";
}
export function usePathname() {
  return useSyncExternalStore(subscribe, path, path);
}
const navigation = {
  push: (href: string) => {
    location.hash = href;
  },
};
export function useRouter() {
  return navigation;
}
export default function Link({
  href,
  children,
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a href={"#" + href} {...props}>
      {children}
    </a>
  );
}
export function FocusOnRoute({ route }: { route: string }) {
  useEffect(() => {
    window.scrollTo(0, 0);
    const main = document.querySelector("main");
    if (main) {
      main.tabIndex = -1;
      main.focus({ preventScroll: true });
    }
  }, [route]);
  return null;
}
