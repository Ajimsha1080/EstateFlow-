"use client";

import * as React from "react";
import type { Me, Role } from "@/lib/types";

const RANK: Record<Role, number> = { viewer: 0, agent: 1, manager: 2, admin: 3 };

export const SessionContext = React.createContext<Me | null>(null);

export function useSession() {
  const me = React.useContext(SessionContext);
  if (!me) throw new Error("useSession outside AppShell");
  return {
    ...me,
    can: (min: Role) => RANK[me.user.role] >= RANK[min],
  };
}
