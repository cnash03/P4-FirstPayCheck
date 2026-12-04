// The top of a screen: its title, and one line of help only where the screen needs it.

import type { ReactNode } from "react";

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="animate-rise space-y-1.5">
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      {children && <div className="text-muted-foreground">{children}</div>}
    </header>
  );
}
