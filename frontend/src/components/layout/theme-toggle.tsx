"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme, type Theme } from "@/lib/theme";
import { Button } from "../ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "../ui/menu";

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "Same as computer", icon: Monitor },
];

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label="Theme" id="theme-toggle">
          <Sun className="transition-transform duration-300 dark:scale-0 dark:-rotate-90" />
          <Moon className="absolute scale-0 rotate-90 transition-transform duration-300 dark:scale-100 dark:rotate-0" />
        </Button>
      </MenuTrigger>
      <MenuContent align="end" className="min-w-44">
        {THEMES.map(({ value, label, icon: Icon }) => (
          <MenuItem
            key={value}
            aria-current={theme === value || undefined}
            className="aria-[current]:font-medium aria-[current]:text-primary aria-[current]:[&_svg]:text-primary"
            onSelect={() => {
              const box = document.getElementById("theme-toggle")?.getBoundingClientRect();
              setTheme(value, box && { x: box.x + box.width / 2, y: box.y + box.height / 2 });
            }}
          >
            <Icon /> {label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
