/**
 * Clerk's components dressed with our design tokens (src/theme/tokens.css). Values are read as
 * computed colours rather than var() references: Clerk derives its shades with color-mix(),
 * which needs concrete values. Read again when the theme changes (data-theme on <html>).
 */
function token(style: CSSStyleDeclaration, name: string): string {
  return style.getPropertyValue(name).trim();
}

export function tokenAppearance() {
  const style = getComputedStyle(document.documentElement);
  const value = (name: string) => token(style, name);
  return {
    variables: {
      colorPrimary: value("--accent"),
      colorPrimaryForeground: value("--surface-raised"),
      colorForeground: value("--text"),
      colorMutedForeground: value("--text-muted"),
      colorMuted: value("--surface-sunken"),
      colorBackground: value("--surface-raised"),
      colorInput: value("--surface"),
      colorInputForeground: value("--text"),
      colorNeutral: value("--text"),
      colorBorder: value("--line-strong"),
      colorRing: value("--focus-ring"),
      colorDanger: value("--danger"),
      borderRadius: value("--radius-md"),
      fontFamily: value("--font-sans"),
      fontSize: value("--text-base"),
    },
    elements: {
      // Hooks for public.css: our page carries the heading and the lead of the first step.
      rootBox: "tf-clerk-root",
      cardBox: "tf-clerk-card",
      header: "tf-clerk-header",
      footer: "tf-clerk-footer",
    },
  };
}
