import { RouterProvider } from "react-router";
import { ThemeProvider } from "next-themes";
import { router } from "./routes";
import { Toaster } from "./components/ui/sonner";
import { AnalyticsProvider } from "./context/AnalyticsContext";

export default function App() {
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <AnalyticsProvider>
        <RouterProvider router={router} />
        <Toaster />
      </AnalyticsProvider>
    </ThemeProvider>
  );
}
