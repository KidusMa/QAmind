"use client";

import { useState } from "react";
import { messageOf } from "@/lib/api";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";
import { FormError } from "./ui/field";

/** A dialog around a form that closes when `onSubmit` succeeds and shows the message when it fails. */
export function FormDialog({
  trigger,
  title,
  description,
  action,
  onSubmit,
  wide,
  children,
}: {
  trigger: React.ReactNode;
  title: string;
  description?: string;
  action: string;
  onSubmit: (form: FormData) => Promise<void>;
  wide?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onSubmit(new FormData(event.currentTarget));
      setOpen(false);
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent title={title} description={description} wide={wide}>
        <form onSubmit={submit} className="grid gap-4">
          {children}
          <FormError>{error}</FormError>
          <Button disabled={busy} className="justify-self-end">
            {busy ? "One moment…" : action}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
