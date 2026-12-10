export type PasswordStrengthLevel = 0 | 1 | 2 | 3 | 4;

export interface PasswordStrength {
  /** 0 = empty, 1 = weak, 2 = fair, 3 = strong, 4 = excellent. */
  level: PasswordStrengthLevel;
  label: "" | "Weak" | "Fair" | "Strong" | "Excellent";
  /** One short, actionable hint; empty when there is nothing to add. */
  hint: string;
}

/**
 * Client-side, advisory password strength. It never blocks submission: the
 * server owns password rules. Scores length (8+, 12+) and character variety
 * (mixed case, digits, symbols).
 */
export function passwordStrength(password: string): PasswordStrength {
  if (!password) return { level: 0, label: "", hint: "" };

  const hasLower = /[a-z]/.test(password);
  const hasUpper = /[A-Z]/.test(password);
  const hasDigit = /\d/.test(password);
  const hasSymbol = /[^A-Za-z0-9]/.test(password);
  const variety = [hasLower && hasUpper, hasDigit, hasSymbol].filter(Boolean).length;

  let score = 0;
  if (password.length >= 8) score += 1;
  if (password.length >= 12) score += 1;
  score += variety;

  let level: PasswordStrengthLevel;
  if (password.length < 8 || score <= 1) level = 1;
  else if (score === 2) level = 2;
  else if (score <= 4) level = 3;
  else level = 4;

  let hint = "";
  if (password.length < 8) hint = "Use at least 8 characters.";
  else if (!(hasLower && hasUpper)) hint = "Mix upper- and lower-case letters.";
  else if (!hasDigit) hint = "Add a number.";
  else if (!hasSymbol) hint = "Add a symbol to make it excellent.";
  else if (password.length < 12) hint = "12+ characters makes it excellent.";

  const label = (["", "Weak", "Fair", "Strong", "Excellent"] as const)[level];
  return { level, label, hint };
}
