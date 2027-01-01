import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "QAMind AI",
    short_name: "QAMind",
    description: "Reviews requirements and designs, runs tests, and tells you whether a release is ready.",
    start_url: "/",
    display: "standalone",
    background_color: "#081013",
    theme_color: "#076a6c",
    icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml" }],
  };
}
