import { RouterProvider } from "react-router";
import { ThemeProvider } from "next-themes";
import { router } from "./routes";
import { Toaster } from "./components/ui/sonner";
import { AnalyticsProvider } from "./context/AnalyticsContext";

export default function App() {
  // Calm Cosmic: the app opens light; dark (the cosmic mockups) is one toggle away.
  // Landing and auth render inside `.dark.cosmic`, so they stay dark either way.
  // A new storage key so earlier "system" choices don't carry over.
  return (
    <ThemeProvider
      attribute="class"
      defaultTheme="light"
      enableSystem={false}
      storageKey="dataspeak-theme"
      disableTransitionOnChange
    >
      <AnalyticsProvider>
        <RouterProvider router={router} />
        <Toaster />
      </AnalyticsProvider>
    </ThemeProvider>
  );
}
