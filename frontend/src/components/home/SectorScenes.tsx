import { Briefcase, Building2, Car } from "lucide-react";
import { Link } from "@/i18n/routing";

/**
 * The three doors into the marketplace, drawn as living scenes.
 * Each scene breathes on its own (slow ambient motion) and wakes up on hover:
 * homes light their windows at dusk, the car drives into the night, the job board fills with matches.
 * Pure SVG + CSS (see the "sector scenes" block in globals.css): crisp at any size, no image requests,
 * and fully still for people who ask for reduced motion.
 */

type Href = { pathname: string; query: Record<string, string> };

function Tile({ href, label, sub, icon, className, children, wide = false }: {
  href: Href; label: string; sub: string; icon: React.ReactNode; className: string; children: React.ReactNode; wide?: boolean;
}) {
  return (
    <Link href={href}
          className={`scene-tile group relative isolate flex flex-col justify-end overflow-hidden rounded-[var(--radius-page)] p-5 text-white shadow-[0_18px_40px_-24px_rgb(0_0_0/0.6)] ring-1 ring-white/10 transition-[transform,box-shadow] duration-500 hover:-translate-y-1 hover:shadow-[0_28px_60px_-28px_rgb(0_0_0/0.75)] sm:p-6 ${className}`}>
      <div aria-hidden className="absolute inset-0 -z-10">{children}</div>
      <div aria-hidden className={`absolute inset-0 -z-10 ${wide
        ? "bg-[linear-gradient(90deg,rgb(0_0_0/.62)_0%,rgb(0_0_0/.25)_32%,transparent_46%)] rtl:bg-[linear-gradient(270deg,rgb(0_0_0/.62)_0%,rgb(0_0_0/.25)_32%,transparent_46%)]"
        : "bg-gradient-to-t from-black/75 via-black/15 to-transparent"}`} />
      <div className={wide ? "max-w-[48%]" : ""}>
        <p className="display flex items-center gap-2 text-2xl font-bold drop-shadow sm:text-[28px]">{icon} {label}</p>
        <p className="mt-1 text-sm text-white/80">{sub}</p>
      </div>
    </Link>
  );
}

type Labels = { homes: string; homesSub: string; vehicles: string; vehiclesSub: string; jobs: string; jobsSub: string };

export function SectorScenes({ labels: t }: { labels: Labels }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:gap-4">
      <Tile href={{ pathname: "/search", query: { sector: "real_estate" } }} label={t.homes} sub={t.homesSub}
            icon={<Building2 size={22} />} className="aspect-[4/5] bg-[#1b2a6b]">
        <HomesScene />
      </Tile>
      <Tile href={{ pathname: "/search", query: { sector: "vehicles" } }} label={t.vehicles} sub={t.vehiclesSub}
            icon={<Car size={22} />} className="aspect-[4/5] bg-[#070b18]">
        <VehiclesScene />
      </Tile>
      <Tile href={{ pathname: "/search", query: { sector: "jobs" } }} label={t.jobs} sub={t.jobsSub} wide
            icon={<Briefcase size={22} />} className="col-span-2 aspect-[2.35/1] min-h-40 bg-[#0c2723]">
        <JobsScene />
      </Tile>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ */
/* Homes: a coastal apartment block and a glass villa at dusk, sea and mountains behind.             */
/* ------------------------------------------------------------------------------------------------ */

function HomesScene() {
  const cols = [92, 122, 152, 182];
  const rows = [138, 172, 206, 240, 274, 308, 342];
  const litAlways = new Set(["0-1", "2-3", "1-5", "3-2", "0-6"]);
  return (
    <svg viewBox="0 0 400 500" preserveAspectRatio="xMidYMid slice" className="h-full w-full">
      <defs>
        <linearGradient id="hs-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#141f57" />
          <stop offset="0.45" stopColor="#3b4fc9" />
          <stop offset="0.72" stopColor="#c57aa8" />
          <stop offset="0.86" stopColor="#f7a96a" />
        </linearGradient>
        <radialGradient id="hs-sun" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#fff4c9" />
          <stop offset="0.55" stopColor="#ffd36b" />
          <stop offset="1" stopColor="#ffb347" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="hs-sea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f2a072" />
          <stop offset="0.25" stopColor="#5662c4" />
          <stop offset="1" stopColor="#1a2466" />
        </linearGradient>
        <linearGradient id="hs-tower" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#0d1647" />
          <stop offset="1" stopColor="#1c2a78" />
        </linearGradient>
        <linearGradient id="hs-glass" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ffcf7a" />
          <stop offset="1" stopColor="#f39a4c" />
        </linearGradient>
        <linearGradient id="hs-pool" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#3fd0e8" />
          <stop offset="1" stopColor="#2a8fd6" />
        </linearGradient>
      </defs>

      <rect width="400" height="500" fill="url(#hs-sky)" />
      {/* stars fading out at dusk */}
      {[[40, 40], [120, 70], [210, 30], [330, 55], [370, 110], [70, 120]].map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={i % 2 ? 1.1 : 1.5} fill="#fff" className="sc-twinkle" style={{ animationDelay: `${i * 0.7}s` }} />
      ))}

      <g transform="translate(0 -64)">
      {/* sun sinking into the sea */}
      <g className="sc-sun"><circle cx="318" cy="262" r="74" fill="url(#hs-sun)" /><circle cx="318" cy="262" r="28" fill="#fff1c2" /></g>

      {/* mountains of the riviera */}
      <path d="M0 300 L60 238 L105 270 L170 205 L235 262 L290 228 L350 270 L400 246 L400 312 L0 312 Z" fill="#27317e" opacity="0.75" />
      <path d="M0 312 L80 270 L140 296 L210 258 L280 300 L340 280 L400 300 L400 318 L0 318 Z" fill="#1d2668" opacity="0.9" />

      {/* sea with moving glints */}
      <rect y="316" width="400" height="250" fill="url(#hs-sea)" />
      {[[250, 330, 60], [280, 342, 40], [230, 352, 70], [300, 362, 30]].map(([x, y, w], i) => (
        <rect key={i} x={x} y={y} width={w} height="2" rx="1" fill="#ffe2a8" className="sc-glint" style={{ animationDelay: `${i * 0.5}s` }} />
      ))}

      {/* birds */}
      <g className="sc-birds" fill="none" stroke="#1a1f4a" strokeWidth="1.6" strokeLinecap="round">
        <path d="M250 150 q6 -6 12 0 q6 -6 12 0" />
        <path d="M282 168 q4 -4 8 0 q4 -4 8 0" />
      </g>

      {/* apartment tower */}
      <g className="sc-rise">
        <rect x="74" y="118" width="148" height="300" rx="6" fill="url(#hs-tower)" />
        <rect x="74" y="108" width="148" height="14" rx="4" fill="#26359a" />
        {rows.map((y, r) => (
          <g key={r}>
            <rect x="70" y={y + 26} width="156" height="3" rx="1.5" fill="#3a4cc0" opacity="0.8" />
            {cols.map((x, c) => {
              const lit = litAlways.has(`${c}-${r}`);
              return (
                <rect key={c} x={x} y={y} width="22" height="24" rx="3"
                      className={lit ? "sc-win-on" : "sc-win"} style={{ transitionDelay: `${(r * 4 + c) * 35}ms` }} />
              );
            })}
          </g>
        ))}
      </g>

      {/* glass villa with pool */}
      <g className="sc-rise" style={{ animationDelay: "120ms" }}>
        <rect x="214" y="304" width="160" height="12" rx="3" fill="#f4f1ea" />
        <rect x="226" y="316" width="136" height="72" fill="#121c55" />
        <rect x="232" y="322" width="58" height="60" rx="2" fill="url(#hs-glass)" className="sc-villa-glass" />
        <rect x="296" y="322" width="60" height="60" rx="2" fill="#2a3a9a" className="sc-villa-glass2" />
        <line x1="261" y1="322" x2="261" y2="382" stroke="#121c55" strokeWidth="2" />
        <line x1="326" y1="322" x2="326" y2="382" stroke="#121c55" strokeWidth="2" />
        <rect x="200" y="388" width="190" height="8" fill="#f4f1ea" />
        <rect x="226" y="396" width="140" height="16" rx="3" fill="url(#hs-pool)" />
        <rect x="236" y="402" width="40" height="2" rx="1" fill="#c9f6ff" className="sc-glint" />
        <rect x="300" y="405" width="30" height="2" rx="1" fill="#c9f6ff" className="sc-glint" style={{ animationDelay: ".8s" }} />
      </g>

      {/* palms */}
      {[{ x: 52, s: 1 }, { x: 384, s: 0.82 }].map((p, i) => (
        <g key={i} transform={`translate(${p.x} 420) scale(${p.s})`}>
          <path d="M0 0 C 4 -40, 2 -80, 10 -118" stroke="#1a1c3d" strokeWidth="6" fill="none" strokeLinecap="round" />
          <g className="sc-sway" style={{ animationDelay: `${i * 0.9}s` }}>
            {["M10 -118 C -10 -130, -30 -124, -44 -106", "M10 -118 C 30 -136, 50 -130, 62 -110", "M10 -118 C 0 -146, -20 -150, -34 -144",
              "M10 -118 C 26 -150, 44 -152, 54 -142", "M10 -118 C -6 -118, -16 -100, -18 -86", "M10 -118 C 26 -116, 34 -98, 36 -84"].map((d, k) => (
              <path key={k} d={d} stroke="#16193a" strokeWidth="5" fill="none" strokeLinecap="round" />
            ))}
          </g>
        </g>
      ))}

      {/* ground */}
      <path d="M0 412 Q200 400 400 414 L400 580 L0 580 Z" fill="#0b1238" />
      </g>
    </svg>
  );
}

/* ------------------------------------------------------------------------------------------------ */
/* Vehicles: an electric car crossing the city at night, headlights on.                              */
/* ------------------------------------------------------------------------------------------------ */

function VehiclesScene() {
  const towers: [number, number, number][] = [[0, 230, 40], [44, 200, 34], [82, 248, 30], [116, 180, 44], [164, 222, 36], [204, 160, 40], [248, 214, 34], [286, 190, 46], [336, 236, 30], [370, 204, 30]];
  return (
    <svg viewBox="0 0 400 500" preserveAspectRatio="xMidYMid slice" className="h-full w-full">
      <defs>
        <linearGradient id="vs-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#05070f" />
          <stop offset="0.6" stopColor="#111a3d" />
          <stop offset="1" stopColor="#24305f" />
        </linearGradient>
        <linearGradient id="vs-body" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7d93ff" />
          <stop offset="0.45" stopColor="#4a63f2" />
          <stop offset="1" stopColor="#22339a" />
        </linearGradient>
        <linearGradient id="vs-glass" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#1b2448" />
          <stop offset="0.5" stopColor="#0a0f24" />
          <stop offset="1" stopColor="#2a3566" />
        </linearGradient>
        <linearGradient id="vs-beam" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#fff6d6" stopOpacity="0.85" />
          <stop offset="1" stopColor="#fff6d6" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="vs-moon" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.6" stopColor="#dfe6ff" />
          <stop offset="1" stopColor="#dfe6ff" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="vs-road" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1a1f33" />
          <stop offset="1" stopColor="#0b0e19" />
        </linearGradient>
      </defs>

      <rect width="400" height="500" fill="url(#vs-sky)" />
      {[[30, 40], [90, 90], [150, 30], [220, 70], [270, 25], [340, 60], [380, 120], [60, 150], [190, 120]].map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={i % 3 ? 1 : 1.6} fill="#fff" className="sc-twinkle" style={{ animationDelay: `${i * 0.45}s` }} />
      ))}
      <circle cx="320" cy="110" r="46" fill="url(#vs-moon)" opacity="0.5" />
      <circle cx="320" cy="110" r="18" fill="#f3f5ff" />

      {/* skyline with windows */}
      <g className="sc-skyline">
        {towers.map(([x, y, w], i) => (
          <g key={i}>
            <rect x={x} y={y} width={w} height={340 - y} fill={i % 2 ? "#141b38" : "#10162f"} />
            {Array.from({ length: Math.floor((330 - y) / 18) }, (_, r) => (
              Array.from({ length: Math.max(1, Math.floor((w - 8) / 10)) }, (_, c) => (
                (r * 7 + c * 3 + i) % 4 === 0 ? (
                  <rect key={`${r}-${c}`} x={x + 5 + c * 10} y={y + 8 + r * 18} width="5" height="7" fill="#ffd36b" opacity="0.75"
                        className="sc-citylight" style={{ animationDelay: `${(r + c + i) * 0.3}s` }} />
                ) : null
              ))
            ))}
          </g>
        ))}
      </g>

      {/* road */}
      <rect y="340" width="400" height="160" fill="url(#vs-road)" />
      <rect y="340" width="400" height="3" fill="#2f3a6b" />
      <g className="sc-road">
        {Array.from({ length: 12 }, (_, i) => (
          <rect key={i} x={i * 70 - 20} y="430" width="38" height="5" rx="2.5" fill="#ffd36b" opacity="0.85" />
        ))}
      </g>
      {/* reflection of the car */}
      <ellipse cx="205" cy="392" rx="150" ry="10" fill="#000" opacity="0.55" />

      {/* speed streaks (on hover) */}
      <g className="sc-streaks" stroke="#9fb0ff" strokeWidth="2" strokeLinecap="round">
        <line x1="10" y1="300" x2="60" y2="300" /><line x1="0" y1="330" x2="40" y2="330" /><line x1="20" y1="360" x2="54" y2="360" />
      </g>

      <g className="sc-car">
        {/* headlight beam */}
        <path d="M350 330 L400 296 L400 376 Z" fill="url(#vs-beam)" className="sc-beam" />
        {/* body */}
        <path d="M62 352 L63 322 C 66 308, 80 302, 98 300 L132 296 C 148 280, 160 266, 182 262 L246 260 C 262 262, 276 280, 292 296 L330 304 C 344 308, 352 316, 354 330 L353 352 L315 352 A 30 30 0 0 0 255 352 L155 352 A 30 30 0 0 0 95 352 Z"
              fill="url(#vs-body)" />
        <path d="M70 336 C 140 330, 260 328, 350 332" stroke="#c7d1ff" strokeOpacity="0.35" strokeWidth="1.5" fill="none" />
        <path d="M100 302 C 160 296, 260 294, 330 306" stroke="#ffffff" strokeOpacity="0.25" strokeWidth="2" fill="none" />
        {/* glass */}
        <path d="M140 298 C 154 284, 166 272, 184 269 L244 268 C 258 270, 270 284, 282 298 Z" fill="url(#vs-glass)" />
        <path d="M168 280 L188 270 L200 270 L176 290 Z" fill="#ffffff" opacity="0.12" />
        <rect x="208" y="268" width="4" height="30" fill="#22339a" />
        {/* door lines and handles */}
        <path d="M210 300 L208 350" stroke="#1a2780" strokeWidth="1.4" />
        <rect x="178" y="312" width="16" height="3" rx="1.5" fill="#c7d1ff" opacity="0.7" />
        <rect x="244" y="312" width="16" height="3" rx="1.5" fill="#c7d1ff" opacity="0.7" />
        {/* lights */}
        <path d="M336 312 L352 318 L351 326 L332 322 Z" fill="#fff6d6" className="sc-headlight" />
        <rect x="62" y="314" width="8" height="12" rx="2" fill="#ff4d5e" className="sc-taillight" />
        <rect x="150" y="350" width="110" height="4" rx="2" fill="#4af0c8" opacity="0.6" />
        {/* wheels */}
        {[125, 285].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy="356" r="25" fill="#0a0d18" />
            <circle cx={cx} cy="356" r="16" fill="#2a3150" />
            <g className="sc-wheel">
              {[0, 72, 144, 216, 288].map((a) => (
                <rect key={a} x={cx - 2} y={341} width="4" height="15" rx="2" fill="#c9d2f5" transform={`rotate(${a} ${cx} 356)`} />
              ))}
            </g>
            <circle cx={cx} cy="356" r="4" fill="#e6ebff" />
          </g>
        ))}
      </g>
    </svg>
  );
}

/* ------------------------------------------------------------------------------------------------ */
/* Jobs: a desk by the window, a laptop with live match scores and applications landing.             */
/* ------------------------------------------------------------------------------------------------ */

function JobsScene() {
  return (
    <svg viewBox="0 0 800 340" preserveAspectRatio="xMaxYMid slice" className="sc-flip h-full w-full">
      <defs>
        <linearGradient id="js-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#0a211d" />
          <stop offset="1" stopColor="#14463d" />
        </linearGradient>
        <linearGradient id="js-window" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7fd6c3" />
          <stop offset="1" stopColor="#f7d79b" />
        </linearGradient>
        <linearGradient id="js-screen" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#f8fbfa" />
          <stop offset="1" stopColor="#e3efec" />
        </linearGradient>
        <linearGradient id="js-desk" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#c99a6b" />
          <stop offset="1" stopColor="#8e6440" />
        </linearGradient>
      </defs>
      <rect width="800" height="340" fill="url(#js-bg)" />

      {/* window with city */}
      <g opacity="0.95">
        <rect x="470" y="26" width="310" height="190" rx="10" fill="url(#js-window)" />
        {([[478, 120, 40], [522, 90, 34], [560, 132, 30], [594, 76, 44], [642, 112, 36], [682, 96, 40], [724, 128, 34], [756, 104, 24]] as [number, number, number][]).map(([x, y, w], i) => (
          <rect key={i} x={x} y={y} width={w} height={216 - y} fill={i % 2 ? "#2f7f71" : "#3a9584"} opacity="0.75" />
        ))}
        <rect x="470" y="26" width="310" height="190" rx="10" fill="none" stroke="#0d2a25" strokeWidth="8" />
        <line x1="625" y1="26" x2="625" y2="216" stroke="#0d2a25" strokeWidth="6" />
        <g className="sc-cloud"><ellipse cx="540" cy="62" rx="26" ry="9" fill="#fff" opacity="0.7" /><ellipse cx="560" cy="56" rx="18" ry="8" fill="#fff" opacity="0.7" /></g>
      </g>

      {/* desk */}
      <rect x="300" y="262" width="520" height="16" rx="4" fill="url(#js-desk)" />
      <rect x="0" y="278" width="820" height="62" fill="#0a1d1a" opacity="0.6" />

      {/* plant */}
      <g transform="translate(772 262)">
        <path d="M-16 0 L-12 -30 L12 -30 L16 0 Z" fill="#e8e1d4" />
        <g className="sc-sway" style={{ animationDuration: "6s" }}>
          <path d="M0 -30 C -20 -50, -26 -70, -14 -88 C -6 -66, -2 -50, 0 -30" fill="#3fbf8f" />
          <path d="M0 -30 C 18 -52, 28 -66, 22 -86 C 10 -70, 4 -52, 0 -30" fill="#2fa57b" />
          <path d="M0 -30 C -4 -56, 2 -80, 8 -96 C 10 -74, 6 -52, 0 -30" fill="#4fd6a0" />
        </g>
      </g>

      {/* mug with steam */}
      <g transform="translate(470 262)">
        <rect x="-14" y="-28" width="26" height="28" rx="5" fill="#f4f1ea" />
        <path d="M12 -22 C 22 -22, 22 -8, 12 -8" stroke="#f4f1ea" strokeWidth="4" fill="none" />
        {[-6, 2].map((x, i) => (
          <path key={x} d={`M${x} -34 C ${x - 6} -42, ${x + 6} -48, ${x} -58`} stroke="#ffffff" strokeOpacity="0.55" strokeWidth="2.5" fill="none"
                strokeLinecap="round" className="sc-steam" style={{ animationDelay: `${i * 0.8}s` }} />
        ))}
      </g>

      {/* laptop with match dashboard */}
      <g transform="translate(46 0)">
        <path d="M478 262 L700 262 L716 274 L462 274 Z" fill="#cfd6d4" />
        <rect x="494" y="128" width="190" height="134" rx="8" fill="#1d2b29" />
        <rect x="502" y="136" width="174" height="118" rx="4" fill="url(#js-screen)" />
        {/* match ring */}
        <circle cx="540" cy="180" r="22" fill="none" stroke="#d6e7e3" strokeWidth="7" />
        <circle cx="540" cy="180" r="22" fill="none" stroke="#1fb889" strokeWidth="7" strokeLinecap="round"
                strokeDasharray="138" className="sc-ring" transform="rotate(-90 540 180)" />
        <text className="sc-unflip" x="540" y="185" textAnchor="middle" fontSize="13" fontWeight="700" fill="#0f3d34">92%</text>
        {/* bars */}
        {[0, 1, 2, 3, 4].map((i) => (
          <rect key={i} x={584 + i * 17} y={150} width="10" height="58" rx="3" fill={i === 3 ? "#1fb889" : "#9fd9c8"}
                className="sc-bar" style={{ transitionDelay: `${i * 70}ms`, ["--bar" as string]: `${0.35 + ((i * 37) % 60) / 100}` }} />
        ))}
        <rect x="514" y="222" width="120" height="6" rx="3" fill="#c8dcd7" />
        <rect x="514" y="234" width="80" height="6" rx="3" fill="#dfeae7" />
      </g>

      {/* applications landing */}
      {[{ y: 52, d: 0, w: "#ffd36b" }, { y: 104, d: 90, w: "#7fb4ff" }, { y: 156, d: 180, w: "#ff9db0" }].map((c, i) => (
        <g key={i} className="sc-card" style={{ transitionDelay: `${c.d}ms`, animationDelay: `${i * 0.6}s` }}>
          <rect x="372" y={c.y} width="168" height="42" rx="12" fill="#ffffff" opacity="0.96" />
          <circle cx="395" cy={c.y + 21} r="12" fill={c.w} />
          <rect x="414" y={c.y + 12} width="78" height="6" rx="3" fill="#24413b" opacity="0.8" />
          <rect x="414" y={c.y + 24} width="52" height="5" rx="2.5" fill="#24413b" opacity="0.35" />
          <g className="sc-check" style={{ transitionDelay: `${c.d + 200}ms` }}>
            <circle cx="520" cy={c.y + 21} r="10" fill="#1fb889" />
            <path d={`M515 ${c.y + 21} l4 4 l7 -8`} stroke="#fff" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </g>
        </g>
      ))}
    </svg>
  );
}
