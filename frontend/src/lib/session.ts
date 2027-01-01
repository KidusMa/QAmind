"use client";

import { useRouter } from "next/navigation";
import { useSWRConfig } from "swr";
import { api } from "./api";

export function useSignOut() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  return async () => {
    await api("/auth/logout", "POST");
    await mutate(() => true, undefined, { revalidate: false });
    router.replace("/login");
  };
}
