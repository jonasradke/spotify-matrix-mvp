import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { fontsReady } from "@/lib/fonts-ready";
import { AlertCircleIcon } from "lucide-react";

import "./index.css";
import { Logo } from "@/components/common";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  InputOTP,
  InputOTPGroup,
  InputOTPSeparator,
  InputOTPSlot,
} from "@/components/ui/input-otp";
import { Label } from "@/components/ui/label";

// The server fills these in: data-mode="setup" before a password exists, data-name = the device name.
const mode = document.body.dataset.mode === "setup" ? "setup" : "login";
const name = document.body.dataset.name || "Matrix";
document.title = name;

const q = new URLSearchParams(location.search);
const ERRORS: Record<string, string> = {
  "1": "Falsches Passwort.",
  code: "Der Code stimmt nicht. Schau noch einmal auf die Matrix – nach mehreren Fehlversuchen erscheint ein neuer Code.",
  short: "Das Passwort muss mindestens 8 Zeichen lang sein.",
  mismatch: "Die beiden Passwörter sind nicht gleich.",
  wait: `Zu viele Versuche. Bitte ${q.get("s") || "einige"} Sekunden warten.`,
};
const error = ERRORS[q.get("error") ?? ""];
if (q.get("error")) history.replaceState(null, "", "/login");

function ErrorAlert() {
  if (!error) return null;
  return (
    <Alert variant="destructive">
      <AlertCircleIcon />
      <AlertDescription>{error}</AlertDescription>
    </Alert>
  );
}

function Setup() {
  const [code, setCode] = useState("");
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl">Willkommen!</CardTitle>
        <CardDescription>
          Richte deine Matrix in einer Minute ein.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form method="post" action="/setup" className="grid gap-5">
          <ErrorAlert />
          <div className="grid gap-3">
            <Label htmlFor="code">Code von der Matrix</Label>
            <p className="-mt-1 text-sm text-muted-foreground">
              Die Matrix zeigt gerade einen 6-stelligen Code.
            </p>
            <InputOTP
              id="code"
              name="code"
              maxLength={6}
              value={code}
              onChange={setCode}
              inputMode="numeric"
              pattern="^[0-9]*$"
              autoFocus
              required
              containerClassName="justify-center"
            >
              <InputOTPGroup>
                <InputOTPSlot index={0} className="size-12 text-xl" />
                <InputOTPSlot index={1} className="size-12 text-xl" />
                <InputOTPSlot index={2} className="size-12 text-xl" />
              </InputOTPGroup>
              <InputOTPSeparator />
              <InputOTPGroup>
                <InputOTPSlot index={3} className="size-12 text-xl" />
                <InputOTPSlot index={4} className="size-12 text-xl" />
                <InputOTPSlot index={5} className="size-12 text-xl" />
              </InputOTPGroup>
            </InputOTP>
          </div>
          <div className="grid gap-2">
            <Label htmlFor="password">Neues Passwort</Label>
            <Input
              id="password"
              type="password"
              name="password"
              autoComplete="new-password"
              minLength={8}
              required
              placeholder="Mindestens 8 Zeichen"
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="password2">Passwort wiederholen</Label>
            <Input
              id="password2"
              type="password"
              name="password2"
              autoComplete="new-password"
              minLength={8}
              required
            />
          </div>
          <Button type="submit" size="lg" disabled={code.length < 6}>
            Einrichten
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function Login() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl">Anmelden</CardTitle>
        <CardDescription>Gib das Passwort für „{name}“ ein.</CardDescription>
      </CardHeader>
      <CardContent>
        <form method="post" action="/login" className="grid gap-5">
          <ErrorAlert />
          <div className="grid gap-2">
            <Label htmlFor="password">Passwort</Label>
            <Input
              id="password"
              type="password"
              name="password"
              autoComplete="current-password"
              required
              autoFocus
            />
          </div>
          <Button type="submit" size="lg">
            Anmelden
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

fontsReady().then(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <main className="grid min-h-svh place-items-center p-6">
        <div className="grid w-full max-w-sm gap-6">
          <div className="flex items-center justify-center gap-3">
            <Logo className="size-10" />
            <span className="text-2xl font-semibold tracking-tight">
              {name}
            </span>
          </div>
          {mode === "setup" ? <Setup /> : <Login />}
        </div>
      </main>
    </StrictMode>,
  ),
);
