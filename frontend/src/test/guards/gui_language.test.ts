import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "@vue/compiler-sfc";
import { NodeTypes, type ElementNode, type TemplateChildNode } from "@vue/compiler-dom";
import ts from "typescript";

/**
 * GUI language guards. Developer vocabulary must not return to GUI prose, and
 * toasts must answer something the user did, never announce a page load.
 * Prompts sent to the assistant are not GUI text and are exempt.
 */
const root = resolve(__dirname, "../..");
function sources(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return ["test", "types", "api"].includes(entry.name) ? [] : sources(path);
    return /\.(vue|ts)$/.test(entry.name) ? [path] : [];
  });
}

function elements(nodes: TemplateChildNode[]): ElementNode[] {
  return nodes.flatMap(node => node.type === NodeTypes.ELEMENT
    ? [node, ...elements(node.children)] : []);
}

function attribute(node: ElementNode, name: string): string | undefined {
  const prop = node.props.find(item => item.type === NodeTypes.ATTRIBUTE && item.name === name);
  return prop?.type === NodeTypes.ATTRIBUTE ? prop.value?.content ?? "" : undefined;
}

function words(text: string): number {
  return text.match(/[\p{L}\p{N}]+(?:[’'-][\p{L}\p{N}]+)*/gu)?.length ?? 0;
}

function registryLabels(name: string, script: string): string[] {
  if (!/navigationRegistry\.register|useWorkspacePrimary/.test(script)) return [];
  const source = ts.createSourceFile(name, script, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
  const labels: string[] = [];
  function visit(node: ts.Node) {
    if (ts.isObjectLiteralExpression(node)) {
      const properties = node.properties.filter(ts.isPropertyAssignment);
      const label = properties.find(item => item.name.getText(source) === "label")?.initializer;
      if (label && properties.some(item => ["section", "accelerator"].includes(item.name.getText(source)))) {
        const addLabel = (expression: ts.Expression) => {
          if (ts.isStringLiteralLike(expression)) labels.push(expression.text);
          else if (ts.isConditionalExpression(expression)) {
            addLabel(expression.whenTrue);
            addLabel(expression.whenFalse);
          }
        };
        addLabel(label);
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(source);
  return labels;
}

describe("GUI language", () => {
  const files = sources(root).map((path) => ({ name: relative(root, path), text: readFileSync(path, "utf8") }));
  const views = files.filter(({ name }) => name.startsWith("views/") && name.endsWith(".vue"))
    .map(({ name, text }) => {
      const { descriptor } = parse(text, { filename: name });
      return { name, text, nodes: elements(descriptor.template?.ast?.children ?? []),
        script: [descriptor.script?.content, descriptor.scriptSetup?.content].filter(Boolean).join("\n") };
    });

  it("uses chemometric words, not developer vocabulary, in GUI prose", () => {
    expect(() => execFileSync("python3", [resolve(root, "../../scripts/check_user_copy.py")], {
      encoding: "utf8",
    })).not.toThrow();
  });

  it("never toasts a page or project load; the page itself shows what loaded", () => {
    const offenders = files.flatMap(({ name, text }) =>
      [...text.matchAll(/summary:\s*["'`]([^"'`]+)["'`]/g)].filter(([, label]) =>
        /^(?:(?:the |current )?(?:workbook|project|page|data|dataset|workflow|run|report) (?:has been )?loaded(?: successfully)?|loaded (?:the |current )?(?:workbook|project|page|data|dataset|workflow|run|report))[.!]?$/i.test(label.trim())
      ).map((match) => `${name}: ${match[1]}`));
    expect(offenders).toEqual([]);
  });

  it("uses workspace navigation for page sections", () => {
    expect(views.flatMap(({ name, nodes }) => nodes.filter(node =>
      ["TabView", "Tabs"].includes(node.tag) || attribute(node, "role") === "tablist",
    ).map(node => `${name}:${node.loc.start.line}`))).toEqual([]);
  });

  it("keeps one action in each workspace header primary slot", () => {
    const offenders = views.flatMap(({ name, nodes, text }) => nodes.filter(node => node.tag === "WorkspacePageHeader")
      .flatMap(header => {
        const slots = elements(header.children).filter(node => node.props.some(prop =>
          prop.type === NodeTypes.DIRECTIVE && prop.name === "slot" &&
          prop.arg?.type === NodeTypes.SIMPLE_EXPRESSION && prop.arg.content === "primary",
        ));
        if (!slots.length) return [];
        return slots.length === 1 && elements(slots[0].children).filter(node => ["Button", "button"].includes(node.tag)).length === 1
          && /navigationRegistry\.register|useWorkspacePrimary/.test(text) ? [] : [name];
      }));
    expect(offenders).toEqual([]);
  });

  it("keeps literal header and registered labels, workspace states and marked routine notes short", () => {
    const offenders = views.flatMap(({ name, nodes }) => nodes.flatMap(node => {
      const headerLabels = node.tag === "WorkspacePageHeader" ? [
        attribute(node, "title"), attribute(node, "role"), attribute(node, "menu-label"),
        ...elements(node.children).filter(child => ["Button", "button"].includes(child.tag))
          .map(child => attribute(child, "label")),
      ] : [];
      const notes = node.tag === "WorkspaceState" ? [attribute(node, "message")] : [];
      if (attribute(node, "data-workspace-note") !== undefined) {
        notes.push(node.children.filter(child => child.type === NodeTypes.TEXT).map(child => child.content).join(" ").trim());
      }
      return [
        ...headerLabels.filter((label): label is string => !!label && words(label) > 6),
        ...notes.filter((note): note is string => !!note &&
          (words(note) > 20 || /[.!?]\s+\p{Lu}/u.test(note)) && !note.includes(" — ")),
      ].map(copy => `${name}:${node.loc.start.line} ${copy}`);
    }));
    const actionOffenders = views.flatMap(({ name, script }) => registryLabels(name, script)
      .filter(label => words(label) > 6).map(label => `${name}: ${label}`));
    expect([...offenders, ...actionOffenders]).toEqual([]);
  });
});
