import Link from "next/link";
import { Icon } from "@/components/Icon";
import AsteroidBeltPlanet from "@/components/ui/asteroid-belt-planet";

const LINKS = [
  { href: "/app", label: "Exams" },
  { href: "/app?new", label: "New format" },
];

export default function LandingPage() {
  return (
    <main>
      <AsteroidBeltPlanet height="100dvh">
        <header className="pointer-events-none absolute inset-x-0 top-0 flex items-center justify-between gap-4 px-6 py-5 sm:px-12">
          <Link href="/" className="pointer-events-auto flex items-center gap-2 font-semibold text-current no-underline focus-visible:outline-[#f2f0ea]">
            <Icon name="file" />
            Exam Generator
          </Link>
          <nav aria-label="Main" className="pointer-events-auto -mr-2 flex gap-1 sm:-mr-3">
            {LINKS.map((l) => (
              <Link key={l.href} href={l.href} className="rounded-lg px-2 py-2 font-medium whitespace-nowrap text-current sm:px-3 no-underline transition-colors hover:bg-white/10 focus-visible:outline-[#f2f0ea]">
                {l.label}
              </Link>
            ))}
          </nav>
        </header>
        <div className="pointer-events-none absolute bottom-0 left-0 flex flex-col items-start gap-7 p-6 sm:p-12">
          <h1 data-shatter className="w-fit text-[clamp(3.25rem,9vw,6rem)] leading-[0.95] font-semibold tracking-[-0.035em]">
            Exam{" "}
            <br />
            Generator
          </h1>
          <Link
            href="/app"
            className="pointer-events-auto rounded-lg bg-[#f2f0ea] px-5 py-3 font-semibold text-black no-underline transition-colors hover:bg-white focus-visible:outline-[#f2f0ea]"
          >
            Create an exam
          </Link>
        </div>
      </AsteroidBeltPlanet>
    </main>
  );
}
