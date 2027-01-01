import type { MetadataRoute } from "next";

/** Only the sign-in pages are public. Everything else needs an account. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: ["/login", "/register"], disallow: ["/projects/", "/api/"] } };
}
