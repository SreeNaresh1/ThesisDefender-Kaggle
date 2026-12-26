import type { MetadataRoute } from "next";

export default function sitemap(): MetadataRoute.Sitemap {
  return [
    {
      url: "https://thesis-defender-kaggle.vercel.app/",
      lastModified: new Date("2026-12-26"),
      changeFrequency: "monthly",
      priority: 1,
    },
  ];
}
