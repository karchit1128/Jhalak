import type { MetadataRoute } from "next";
import { SITE_NAME } from "@/lib/site-brand";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: SITE_NAME,
    short_name: SITE_NAME,
    description: "Find your event photos with one selfie.",
    id: "/",
    start_url: "/me/myphotos",
    scope: "/",
    display: "standalone",
    background_color: "#000000",
    theme_color: "#1e1b18",
    icons: [
      { src: "/jhalak/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/jhalak/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/jhalak/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
