"use client";

import { useParams } from "next/navigation";
import { useModKey } from "@/lib/hooks";
import { Dialog, DialogContent } from "../ui/dialog";
import { Kbd } from "../ui/kbd";
import { DESTINATIONS } from "./navigation";

export function ShortcutHelp({ onClose }: { onClose: () => void }) {
  const mod = useModKey();
  const { projectId } = useParams<{ projectId?: string }>();
  const groups: [string, [string, string[]][]][] = [
    [
      "Everywhere",
      [
        ["Search and commands", [mod, "K"]],
        ["Search on this page", ["/"]],
        ["Shrink or widen the sidebar", ["["]],
        ["Show this list", ["?"]],
      ],
    ],
    [
      "Go to",
      [
        ["All projects", ["G", "P"]],
        ...(projectId
          ? DESTINATIONS.map((d): [string, string[]] => [d.label, ["G", d.key.toUpperCase()]])
          : []),
      ],
    ],
  ];
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent title="Keyboard shortcuts" description="They work while you aren’t typing in a field.">
        {groups.map(([title, rows]) => (
          <section key={title} className="mb-5 last:mb-0">
            <h3 className="mb-1 text-xs font-medium text-muted-foreground">{title}</h3>
            <dl className="divide-y text-sm">
              {rows.map(([label, keys]) => (
                <div key={label} className="flex items-center justify-between py-2">
                  <dt>{label}</dt>
                  <dd>
                    <span className="sr-only">{keys.join(" then ")}</span>
                    <Kbd keys={keys} />
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </DialogContent>
    </Dialog>
  );
}
