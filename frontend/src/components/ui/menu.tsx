"use client";

import { DropdownMenu as Primitive } from "radix-ui";
import { cn } from "@/lib/utils";

export const Menu = Primitive.Root;
export const MenuTrigger = Primitive.Trigger;

export function MenuContent({ className, ...props }: React.ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Content
        sideOffset={6}
        collisionPadding={8}
        className={cn(
          "z-50 max-h-(--radix-dropdown-menu-content-available-height) min-w-52 origin-(--radix-dropdown-menu-content-transform-origin) animate-pop overflow-y-auto rounded-xl border bg-raised p-1 shadow-overlay",
          className,
        )}
        {...props}
      />
    </Primitive.Portal>
  );
}

export function MenuItem({ className, ...props }: React.ComponentProps<typeof Primitive.Item>) {
  return (
    <Primitive.Item
      className={cn(
        "flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-sm outline-none select-none data-highlighted:bg-muted [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground",
        className,
      )}
      {...props}
    />
  );
}

export const MenuLabel = ({ children }: { children: React.ReactNode }) => (
  <Primitive.Label className="px-2.5 pt-2 pb-1 text-xs font-medium text-muted-foreground">{children}</Primitive.Label>
);
export const MenuSeparator = () => <Primitive.Separator className="-mx-1 my-1 h-px bg-border" />;
