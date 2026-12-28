import { FinancePage } from "@/components/Finance/FinancePage";

// PROJ-175: the static export has one /finance page; nginx serves it for every /finance/<depot>[/<isin>]
// URL and the client reads the levels from the address (see components/Finance/FinancePage.tsx).
export function generateStaticParams() {
  return [{ path: [] as string[] }];
}

export default function FinanceRoute() {
  return <FinancePage />;
}
