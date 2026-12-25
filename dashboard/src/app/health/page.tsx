import { AutomationHealth } from "@/components/automation-health";

export const metadata = {
  title: "Automation Health · Projukti Reels",
};

export default function HealthPage() {
  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <header className="space-y-1">
        <h1 className="text-[22px] font-semibold tracking-tight text-foreground">Automation Health</h1>
        <p className="text-sm text-muted-foreground">
          Queue, scheduler, backup, publish failures and the scale gate — refreshed automatically.
        </p>
      </header>
      <AutomationHealth />
    </div>
  );
}
