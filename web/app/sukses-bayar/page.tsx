import { Suspense } from "react";
import { LicenseGenerator } from "@/components/LicenseGenerator";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

export default function SuksesBayarPage() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="band">
          <div className="container">
            <Suspense
              fallback={
                <div className="panel-card">
                  <p>Memuat halaman aktivasi lisensi GeoConnect-AI...</p>
                </div>
              }
            >
              <LicenseGenerator />
            </Suspense>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
