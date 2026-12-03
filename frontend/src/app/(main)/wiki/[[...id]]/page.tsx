import { WikiPage } from "@/components/Wiki/WikiPage";

// PROJ-131: the static export has one /wiki page; nginx serves it for every /wiki/<id> URL and the
// client reads the page id from the address (see components/Wiki/WikiPage.tsx).
export function generateStaticParams() {
  return [{ id: [] as string[] }];
}

export default function WikiRoute() {
  return <WikiPage />;
}
