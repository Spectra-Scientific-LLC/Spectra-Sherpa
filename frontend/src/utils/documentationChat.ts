import { DESKTOP_DOCUMENTATION_BASE } from "./documentation";

/** Capture the article at send time, including navigation within the guide. */
export function withDocumentationContext(question: string): string {
  const frame = document.querySelector<HTMLIFrameElement>("iframe[data-sherpa-documentation]");
  const doc = frame?.contentDocument;
  if (!doc || doc.location.origin !== window.location.origin ||
      !doc.location.pathname.startsWith(DESKTOP_DOCUMENTATION_BASE + "/")) return question;
  const article = doc.querySelector<HTMLElement>("article.md-content__inner");
  if (!article) return question;

  const title = article.querySelector("h1")?.textContent?.trim() || doc.title;
  const selection = doc.getSelection?.();
  const selected = selection?.rangeCount && article.contains(selection.getRangeAt(0).commonAncestorContainer)
    ? selection.toString().trim() : "";
  const visibleSection = Array.from(article.querySelectorAll("h2, h3"))
    .filter(heading => heading.getBoundingClientRect().top <= 96).pop();
  const text = article.innerText.trim();
  const position = visibleSection?.textContent ? text.indexOf(visibleSection.textContent.trim()) : 0;
  const prefix = `\n\nOpen Sherpa documentation (reference text): ${title}\n`;
  const remaining = Math.min(8000, 12000 - question.length - prefix.length);
  if (remaining < 1) return question;
  const passage = selected || (text.length > remaining ? text.slice(Math.max(0, position)) : text);
  return question + prefix + passage.slice(0, remaining);
}
