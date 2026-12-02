import { useCallback, useEffect, useState } from "react";

import {
  login as loginRequest,
  logout as logoutRequest,
  refreshAuth
} from "../lib/api";
import type { Principal } from "../types";

type SessionState =
  | { status: "loading"; user: null }
  | { status: "anonymous"; user: null }
  | { status: "authenticated"; user: Principal };

export function useAuthSession() {
  const [session, setSession] = useState<SessionState>({
    status: "loading",
    user: null
  });

  useEffect(() => {
    let cancelled = false;
    void refreshAuth()
      .then((result) => {
        if (!cancelled) {
          setSession({ status: "authenticated", user: result.user });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSession({ status: "anonymous", user: null });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(
    async (input: { tenant_slug: string; email: string; password: string }) => {
      const result = await loginRequest(input);
      setSession({ status: "authenticated", user: result.user });
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      await logoutRequest();
    } finally {
      setSession({ status: "anonymous", user: null });
    }
  }, []);

  return { ...session, login, logout };
}

