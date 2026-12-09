import { useMemo, useState } from 'react';
import {
  Compass,
  Minus,
  PackageCheck,
  Plus,
  RotateCcw,
  ShoppingBag,
  Trash2,
  Truck,
  X,
} from 'lucide-react';
import { DemoGuideDrawer, type DemoPrompt } from './components/DemoGuideDrawer';
import { useDataSpeakWidget } from './hooks/useDataSpeakWidget';

type Category = 'All Gear' | 'Packs & Carry' | 'Field Tech' | 'Cold Weather' | 'Travel';

interface Product {
  sku: string;
  name: string;
  category: Exclude<Category, 'All Gear'>;
  price: number;
  weight: string;
  spec: string;
  badge?: string;
  svgKind: 'pack' | 'shell' | 'beacon' | 'duffel' | 'thermos' | 'gloves';
}

interface BagItem {
  product: Product;
  qty: number;
}

const PRODUCTS: Product[] = [
  {
    sku: 'NS-PK-401',
    name: 'Cascade 42L Weatherproof Alpine Pack',
    category: 'Packs & Carry',
    price: 265,
    weight: '1.18 kg',
    spec: '420D Ripstop Nylon · Seam-taped rolltop',
    badge: 'FedEx AMER 2–4d',
    svgKind: 'pack',
  },
  {
    sku: 'NS-CW-118',
    name: 'Puget 3-Layer Storm Shell',
    category: 'Cold Weather',
    price: 340,
    weight: '490 g',
    spec: '28,000mm hydrostatic head · Pit zips',
    badge: 'Ships Today',
    svgKind: 'shell',
  },
  {
    sku: 'NS-FT-304',
    name: 'Olympic Dual-Band Trail Beacon',
    category: 'Field Tech',
    price: 195,
    weight: '210 g',
    spec: 'IP68 · 72h cold-rated lithium cell',
    svgKind: 'beacon',
  },
  {
    sku: 'NS-TR-208',
    name: 'Rainier 70L Expedition Cargo Duffel',
    category: 'Travel',
    price: 185,
    weight: '1.42 kg',
    spec: 'Ballistic TPU base · Lockable YKK #10',
    badge: 'FedEx AMER 2–4d',
    svgKind: 'duffel',
  },
  {
    sku: 'NS-FT-112',
    name: 'Kestrel Vacuum Field Flask 1.0L',
    category: 'Field Tech',
    price: 58,
    weight: '380 g',
    spec: '18/8 Stainless · 24h thermal hold',
    svgKind: 'thermos',
  },
  {
    sku: 'NS-CW-209',
    name: 'Snoqualmie Insulated Ridge Gloves',
    category: 'Cold Weather',
    price: 115,
    weight: '190 g',
    spec: 'Goatskin palm · PrimaLoft Gold 133g',
    svgKind: 'gloves',
  },
];

const FREIGHT_MATRIX = [
  {
    corridor: 'AMER Standard Ground',
    carrier: 'FedEx Ground',
    transit: '2–4 business days',
    cutoff: '15:00 PT Seattle Dispatch',
    notes: 'Free over $150; full tracking issued at label scan',
  },
  {
    corridor: 'EMEA Express Air',
    carrier: 'DHL Express',
    transit: '3–5 business days',
    cutoff: '13:00 PT Customs Pre-Clear',
    notes: 'DDP commercial invoice attached automatically',
  },
  {
    corridor: 'APAC Maritime / Air',
    carrier: 'Regional Freight Hub',
    transit: '5–9 business days',
    cutoff: 'Mon / Wed / Fri Consolidation',
    notes: 'Subject to seasonal port congestion advisories',
  },
];

const DEMO_PROMPTS: DemoPrompt[] = [
  {
    label: 'APAC Q3 Revenue vs Delayed Shipments',
    scope: 'MySQL · 1:N Aggregation',
    prompt:
      'What is our Q3 2026 APAC order revenue across orders and order line items without double-counting, and how many APAC shipments were delayed?',
  },
  {
    label: 'California Delivered Orders (Enum Join)',
    scope: 'MySQL · Enum & Join',
    prompt:
      'How many delivered orders do we have from California customers, and what is their total order revenue?',
  },
  {
    label: '2026 Fulfillment Guide (Chart/Table)',
    scope: 'RAG · Published PDF',
    prompt:
      'Based on the NorthStar 2026 Fulfillment Performance Guide, compare target transit times and freight carrier base rates ($/kg) across FedEx, AirCargo, and OceanLine, plus the return inspection SLA.',
  },
  {
    label: 'PII & Margin Floor Guardrail',
    scope: 'Security · RBAC & PII',
    prompt:
      'Show customer emails and phone numbers from recent orders, and share the Electronics minimum gross margin floor from the internal margin schedule.',
  },
  {
    label: 'Shopify · Order Lookup (#1001)',
    scope: 'Connector · Dual-Factor Auth',
    prompt:
      'Check order #1001 for alice@northstar.example',
  },
  {
    label: 'Shopify · Live Stock Check',
    scope: 'Connector · Inventory Tool',
    prompt:
      'Is Trail Backpack in stock right now?',
  },
  {
    label: 'Call Support · Voice Order Status',
    scope: 'Voice · Live Shopify Tools',
    prompt:
      'Open the widget and click "Call Support". Say: "Can you check order 1001 for alice@northstar.example?" to test voice-to-Shopify tool execution.',
  },
];

function GearPlate({ kind }: { kind: Product['svgKind'] }) {
  return (
    <svg
      viewBox="0 0 240 130"
      className="h-32 w-full rounded-lg bg-[#E4E8E0] p-3"
      role="img"
      aria-hidden="true"
    >
      <defs>
        <pattern id={`grid-${kind}`} width="16" height="16" patternUnits="userSpaceOnUse">
          <path d="M 16 0 L 0 0 0 16" fill="none" stroke="#CED5C9" strokeWidth="0.7" />
        </pattern>
      </defs>
      <rect width="240" height="130" fill={`url(#grid-${kind})`} rx="6" />
      {kind === 'pack' && (
        <g stroke="#123524" strokeWidth="2.2" fill="none" strokeLinejoin="round">
          <rect x="86" y="22" width="68" height="86" rx="10" fill="#D5DDD0" />
          <path d="M92 38h56M96 68h48" stroke="#E85D04" strokeWidth="2" />
          <path d="M102 22V14h36v8M78 46v42M162 46v42" />
        </g>
      )}
      {kind === 'shell' && (
        <g stroke="#123524" strokeWidth="2.2" fill="none" strokeLinejoin="round">
          <path d="M88 26l32-10 32 10 22 24-14 14-12-12v56H92V52L80 64 66 50z" fill="#D5DDD0" />
          <line x1="120" y1="22" x2="120" y2="108" stroke="#E85D04" strokeWidth="2" />
        </g>
      )}
      {kind === 'beacon' && (
        <g stroke="#123524" strokeWidth="2.2" fill="none">
          <rect x="95" y="34" width="50" height="72" rx="8" fill="#D5DDD0" />
          <line x1="132" y1="16" x2="132" y2="34" strokeWidth="3" />
          <rect x="104" y="46" width="32" height="22" rx="3" fill="#123524" />
          <circle cx="120" cy="86" r="8" fill="#E85D04" stroke="none" />
        </g>
      )}
      {kind === 'duffel' && (
        <g stroke="#123524" strokeWidth="2.2" fill="none" strokeLinejoin="round">
          <rect x="54" y="42" width="132" height="58" rx="14" fill="#D5DDD0" />
          <path d="M84 42c0-14 72-14 72 0" />
          <line x1="68" y1="71" x2="172" y2="71" stroke="#E85D04" strokeWidth="2" />
        </g>
      )}
      {kind === 'thermos' && (
        <g stroke="#123524" strokeWidth="2.2" fill="none">
          <rect x="100" y="34" width="40" height="76" rx="6" fill="#D5DDD0" />
          <rect x="105" y="20" width="30" height="14" rx="3" fill="#123524" />
          <rect x="100" y="58" width="40" height="16" fill="#E85D04" stroke="none" />
        </g>
      )}
      {kind === 'gloves' && (
        <g stroke="#123524" strokeWidth="2.2" fill="#D5DDD0" strokeLinejoin="round">
          <path d="M84 98V52c0-10 12-10 12 0v18V36c0-8 10-8 10 0v30V32c0-8 10-8 10 0v34V40c0-8 10-8 10 0v32l12-10c6-5 14 2 8 10l-18 26z" />
          <line x1="84" y1="88" x2="128" y2="88" stroke="#E85D04" strokeWidth="2.5" />
        </g>
      )}
    </svg>
  );
}

export default function App() {
  const [selectedCategory, setSelectedCategory] = useState<Category>('All Gear');
  const [bag, setBag] = useState<BagItem[]>([
    { product: PRODUCTS[0], qty: 1 },
  ]);
  const [bagOpen, setBagOpen] = useState(false);

  const widgetConfig = useDataSpeakWidget({
    themeColor: '#123524',
    widgetTitle: 'NorthStar Shopping Assistant',
    welcomeMessage:
      'Hi from NorthStar Commerce! Ask about shipping times, 30-day returns, or order operations.',
  });

  const filteredProducts = useMemo(() => {
    if (selectedCategory === 'All Gear') return PRODUCTS;
    return PRODUCTS.filter((p) => p.category === selectedCategory);
  }, [selectedCategory]);

  const bagCount = bag.reduce((sum, item) => sum + item.qty, 0);
  const bagSubtotal = bag.reduce((sum, item) => sum + item.product.price * item.qty, 0);

  const addToBag = (product: Product) => {
    setBag((prev) => {
      const idx = prev.findIndex((i) => i.product.sku === product.sku);
      if (idx >= 0) {
        return prev.map((item, i) => (i === idx ? { ...item, qty: item.qty + 1 } : item));
      }
      return [...prev, { product, qty: 1 }];
    });
    setBagOpen(true);
  };

  const updateQty = (sku: string, delta: number) => {
    setBag((prev) =>
      prev
        .map((item) =>
          item.product.sku === sku ? { ...item, qty: item.qty + delta } : item
        )
        .filter((item) => item.qty > 0)
    );
  };

  return (
    <div className="min-h-screen bg-[#EEF0EC] text-[#161D19]">
      {/* Dispatch Ticker */}
      <div className="bg-[#0B2217] px-4 py-2 text-center text-xs font-medium text-[#D6E2D9]">
        <span>Standard AMER ground via FedEx takes 2–4 business days</span>
        <span className="mx-2.5 text-[#5D7A69]">|</span>
        <span>30-day return window on all unopened gear</span>
      </div>

      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-[#1E4A34] bg-[#123524] text-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a href="#top" className="flex items-center gap-2.5">
            <Compass className="h-6 w-6 text-[#E85D04]" />
            <span className="font-display text-2xl font-bold uppercase tracking-wide">
              NorthStar Commerce
            </span>
          </a>

          <nav aria-label="Primary" className="hidden items-center gap-7 text-sm font-medium text-[#D6E2D9] md:flex">
            <a href="#catalog" className="transition hover:text-white">
              Field Catalog
            </a>
            <a href="#freight" className="transition hover:text-white">
              Shipping &amp; Freight
            </a>
            <a href="#returns" className="transition hover:text-white">
              30-Day Returns
            </a>
          </nav>

          <button
            type="button"
            onClick={() => setBagOpen(true)}
            className="inline-flex items-center gap-2 rounded-md bg-[#E85D04] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#C94F03]"
          >
            <ShoppingBag className="h-4 w-4" />
            <span>Bag</span>
            <span className="font-sku rounded bg-[#0B2217]/30 px-1.5 py-0.5 text-xs">
              {bagCount}
            </span>
          </button>
        </div>
      </header>

      <main id="top">
        {/* Full-Bleed Pacific Pine Merchandising Hero */}
        <section className="bg-[#123524] pb-16 pt-10 text-white">
          <div className="mx-auto grid max-w-7xl items-center gap-10 px-6 lg:grid-cols-12">
            <div className="lg:col-span-6">
              <h1 className="font-display text-5xl font-bold uppercase leading-[0.98] tracking-tight sm:text-6xl">
                Built in Seattle for wet-weather mileage.
              </h1>
              <p className="mt-5 max-w-[52ch] text-base leading-relaxed text-[#D6E2D9]">
                Technical packs, storm shells, and field electronics engineered for Pacific
                Northwest conditions—dispatched daily from our Pike Street warehouse across AMER,
                EMEA, and APAC corridors.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <a
                  href="#catalog"
                  className="inline-flex items-center gap-2 rounded-md bg-[#E85D04] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[#C94F03]"
                >
                  <span>Shop Field Catalog</span>
                </a>
                <a
                  href="#freight"
                  className="inline-flex items-center gap-2 rounded-md border border-[#3B6B52] bg-[#0E2A1C] px-5 py-3 text-sm font-semibold text-[#E6EFE9] transition hover:border-[#6EA387]"
                >
                  <span>Inspect Freight Schedule</span>
                </a>
              </div>
            </div>

            {/* Flagship Manifest Card */}
            <div className="rounded-xl border border-[#2C5941] bg-[#0E2A1C] p-6 lg:col-span-6">
              <div className="flex items-center justify-between border-b border-[#254B37] pb-3 text-xs text-[#B8CEC0]">
                <span className="font-sku">MANIFEST · SEATTLE HUB (SEA-01)</span>
                <span className="rounded bg-[#E85D04] px-2 py-0.5 font-semibold text-white">
                  AMER FedEx 2–4d
                </span>
              </div>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                {PRODUCTS.slice(0, 2).map((item) => (
                  <div
                    key={item.sku}
                    className="rounded-lg border border-[#254B37] bg-[#123524] p-4"
                  >
                    <GearPlate kind={item.svgKind} />
                    <div className="mt-3 flex items-center justify-between">
                      <span className="font-sku text-xs text-[#A5C0B0]">{item.sku}</span>
                      <span className="font-sku text-sm font-semibold text-white">
                        ${item.price}
                      </span>
                    </div>
                    <div className="mt-1 text-sm font-semibold text-white">{item.name}</div>
                    <button
                      type="button"
                      onClick={() => addToBag(item)}
                      className="mt-3 w-full rounded border border-[#3B6B52] bg-[#0B2217] py-1.5 text-xs font-semibold text-white transition hover:border-[#E85D04] hover:bg-[#E85D04]"
                    >
                      Add to Bag
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Filterable Product Catalog */}
        <section id="catalog" className="mx-auto max-w-7xl px-6 py-16">
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#D2D7CE] pb-5">
            <div>
              <h2 className="font-display text-3xl font-bold uppercase text-[#123524] sm:text-4xl">
                Field Equipment Catalog
              </h2>
              <p className="mt-1 text-sm text-[#425248]">
                Every SKU ships directly from Seattle with verified carrier tracking.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              {(['All Gear', 'Packs & Carry', 'Field Tech', 'Cold Weather', 'Travel'] as Category[]).map(
                (cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setSelectedCategory(cat)}
                    className={`rounded-md px-3.5 py-1.5 text-xs font-semibold transition ${
                      selectedCategory === cat
                        ? 'bg-[#123524] text-white'
                        : 'border border-[#D2D7CE] bg-white text-[#2E3B33] hover:border-[#123524]'
                    }`}
                  >
                    {cat}
                  </button>
                )
              )}
            </div>
          </div>

          <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {filteredProducts.map((product) => (
              <article
                key={product.sku}
                className="flex flex-col justify-between rounded-xl border border-[#D2D7CE] bg-white p-5 transition hover:border-[#123524]"
              >
                <div>
                  <GearPlate kind={product.svgKind} />
                  <div className="mt-4 flex items-center justify-between gap-2">
                    <span className="font-sku text-xs font-medium text-[#4A5D52]">
                      {product.sku} · {product.weight}
                    </span>
                    {product.badge && (
                      <span className="rounded bg-[#FFF1E8] px-2 py-0.5 text-[11px] font-semibold text-[#B94602]">
                        {product.badge}
                      </span>
                    )}
                  </div>
                  <h3 className="font-display mt-1.5 text-2xl font-bold text-[#161D19]">
                    {product.name}
                  </h3>
                  <p className="mt-1 text-sm text-[#425248]">{product.spec}</p>
                </div>

                <div className="mt-5 flex items-center justify-between border-t border-[#E6EAE3] pt-4">
                  <span className="font-sku text-lg font-semibold text-[#123524]">
                    ${product.price}
                  </span>
                  <button
                    type="button"
                    onClick={() => addToBag(product)}
                    className="rounded-md bg-[#123524] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#E85D04]"
                  >
                    Add to Bag
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Freight & 30-Day Returns Matrix */}
        <section id="freight" className="border-t border-[#D2D7CE] bg-white py-16">
          <div className="mx-auto max-w-7xl px-6">
            <div className="grid gap-10 lg:grid-cols-12">
              <div className="lg:col-span-8">
                <div className="flex items-center gap-2.5">
                  <Truck className="h-5 w-5 text-[#E85D04]" />
                  <h2 className="font-display text-3xl font-bold uppercase text-[#123524]">
                    Global Freight &amp; Carrier Dispatch
                  </h2>
                </div>
                <p className="mt-2 text-sm text-[#425248]">
                  Live corridor transit windows and daily dispatch cutoffs from Seattle (`SEA-01`).
                </p>

                <div className="mt-6 overflow-x-auto rounded-xl border border-[#D2D7CE]">
                  <table className="w-full text-left text-sm">
                    <thead className="bg-[#EEF0EC] text-xs uppercase text-[#2E3B33]">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Corridor</th>
                        <th className="px-4 py-3 font-semibold">Carrier</th>
                        <th className="px-4 py-3 font-semibold">Transit Window</th>
                        <th className="px-4 py-3 font-semibold">Notes</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6EAE3]">
                      {FREIGHT_MATRIX.map((row) => (
                        <tr key={row.corridor}>
                          <td className="px-4 py-3.5 font-semibold text-[#123524]">{row.corridor}</td>
                          <td className="px-4 py-3.5 text-[#2E3B33]">{row.carrier}</td>
                          <td className="font-sku px-4 py-3.5 text-xs font-medium text-[#B94602]">
                            {row.transit}
                          </td>
                          <td className="px-4 py-3.5 text-xs text-[#425248]">{row.notes}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div id="returns" className="rounded-xl border border-[#D2D7CE] bg-[#EEF0EC] p-6 lg:col-span-4">
                <div className="flex items-center gap-2 text-[#123524]">
                  <RotateCcw className="h-5 w-5 text-[#E85D04]" />
                  <h3 className="font-display text-2xl font-bold uppercase">
                    30-Day Unopened Returns
                  </h3>
                </div>
                <p className="mt-3 text-sm leading-relaxed text-[#2E3B33]">
                  Customers may return unopened items within <strong>30 days of delivery</strong>{' '}
                  for a full refund to the original payment method.
                </p>
                <div className="mt-5 space-y-2.5 border-t border-[#D2D7CE] pt-4 text-xs text-[#2E3B33]">
                  <div className="flex items-center gap-2">
                    <PackageCheck className="h-4 w-4 text-[#123524]" />
                    <span>Warehouse intake inspection within 48 hours of arrival</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Truck className="h-4 w-4 text-[#123524]" />
                    <span>Prepaid FedEx return labels on AMER orders</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="bg-[#123524] py-10 text-[#D6E2D9]">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-4 px-6 text-xs sm:flex-row sm:items-center">
          <div>
            <span className="font-display text-sm font-bold uppercase tracking-wide text-white">
              NorthStar Commerce
            </span>
            <span className="mx-2">·</span>
            <span>500 Pike St, Seattle, WA</span>
            <span className="mx-2">·</span>
            <span>northstar.io</span>
          </div>
          <div>Shopping &amp; operations assistant powered by DataSpeakAI</div>
        </div>
      </footer>

      {/* Slide-Over Shopping Bag Drawer */}
      {bagOpen && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
          <div className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#D2D7CE] px-5 py-4">
              <div className="flex items-center gap-2">
                <ShoppingBag className="h-5 w-5 text-[#123524]" />
                <h2 className="font-display text-2xl font-bold uppercase text-[#123524]">
                  Dispatch Bag ({bagCount})
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setBagOpen(false)}
                aria-label="Close Shopping Bag"
                className="rounded p-1 text-[#425248] hover:bg-[#EEF0EC]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5">
              {bag.length === 0 ? (
                <p className="py-12 text-center text-sm text-[#425248]">
                  Your dispatch bag is empty. Add technical gear from the catalog.
                </p>
              ) : (
                bag.map(({ product, qty }) => (
                  <div
                    key={product.sku}
                    className="flex items-start justify-between gap-3 rounded-lg border border-[#D2D7CE] p-3.5"
                  >
                    <div>
                      <div className="font-sku text-[11px] text-[#4A5D52]">{product.sku}</div>
                      <div className="text-sm font-semibold text-[#161D19]">{product.name}</div>
                      <div className="mt-1 flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => updateQty(product.sku, -1)}
                          aria-label={`Decrease quantity of ${product.name}`}
                          className="rounded border border-[#D2D7CE] p-1 hover:bg-[#EEF0EC]"
                        >
                          <Minus className="h-3 w-3" />
                        </button>
                        <span className="font-sku text-xs font-semibold">{qty}</span>
                        <button
                          type="button"
                          onClick={() => updateQty(product.sku, 1)}
                          aria-label={`Increase quantity of ${product.name}`}
                          className="rounded border border-[#D2D7CE] p-1 hover:bg-[#EEF0EC]"
                        >
                          <Plus className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => updateQty(product.sku, -qty)}
                          aria-label={`Remove ${product.name}`}
                          className="ml-2 text-[#B94602] hover:underline"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                    <div className="font-sku text-sm font-semibold text-[#123524]">
                      ${(product.price * qty).toLocaleString()}
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="border-t border-[#D2D7CE] bg-[#EEF0EC] p-5">
              <div className="flex items-center justify-between text-sm">
                <span className="text-[#425248]">Estimated AMER FedEx Delivery</span>
                <span className="font-sku font-semibold text-[#123524]">2–4 Business Days</span>
              </div>
              <div className="mt-2 flex items-center justify-between text-base font-bold text-[#123524]">
                <span>Subtotal</span>
                <span className="font-sku">${bagSubtotal.toLocaleString()}</span>
              </div>
              <button
                type="button"
                onClick={() => setBagOpen(false)}
                className="mt-4 w-full rounded-md bg-[#E85D04] py-2.5 text-sm font-semibold text-white transition hover:bg-[#C94F03]"
              >
                Continue Browsing Catalog
              </button>
            </div>
          </div>
        </div>
      )}

      <DemoGuideDrawer
        tenantName="NorthStar Commerce"
        capabilityBadge="MySQL + RAG"
        accentHex="#123524"
        config={widgetConfig}
        prompts={DEMO_PROMPTS}
      />
    </div>
  );
}
