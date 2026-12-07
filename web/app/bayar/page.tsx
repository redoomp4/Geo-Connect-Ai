import { Suspense } from "react";
import { CheckoutLauncher } from "@/components/CheckoutLauncher";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";

export default function BayarPage() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="band">
          <div className="container">
            <Suspense
              fallback={
                <div className="panel-card">
                  <p>Memuat halaman checkout Midtrans Sandbox...</p>
                </div>
              }
            >
              <CheckoutLauncher />
            </Suspense>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
