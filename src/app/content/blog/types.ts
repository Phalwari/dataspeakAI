export interface BlogGeoQa {
  question: string;
  answer: string;
}

export interface BlogCodeBlock {
  language: string;
  filename: string;
  snippet: string;
}

export interface BlogSection {
  id: string;
  heading: string;
  paragraphs: readonly string[];
  code?: BlogCodeBlock;
}

export interface BlogInternalLink {
  label: string;
  to: string;
  description: string;
}

export interface BlogAuthor {
  name: string;
  role: string;
  url: string;
  sameAs: readonly string[];
}

export interface BlogPost {
  slug: string;
  path: string;
  title: string;
  shortTitle: string;
  metaTitle: string;
  metaDescription: string;
  excerpt: string;
  publishedAt: string;
  updatedAt: string;
  readingTimeMinutes: number;
  category: string;
  tags: readonly string[];
  author: BlogAuthor;
  sections: readonly BlogSection[];
  geoQaBlocks: readonly BlogGeoQa[];
  relatedLinks: readonly BlogInternalLink[];
}
