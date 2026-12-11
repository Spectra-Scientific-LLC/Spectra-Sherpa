import ProjectUnavailable from "@/views/ProjectUnavailable.vue";
import WorkspaceHeader from "@/components/workspace/WorkspaceHeader.vue";
import WorkspaceContext from "@/components/workspace/WorkspaceContext.vue";
import WorkspaceContextItem from "@/components/workspace/WorkspaceContextItem.vue";
import WorkspaceTabs from "@/components/workspace/WorkspaceTabs.vue";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import api from "@/api/client";
import { useProjectStore } from "@/stores/project";
import { installProjectCollections } from "@/lib/projectCollections";
import { installAdvisorTransport } from "@/lib/advisorTransport";
import { useAdvisorStore } from "@/stores/advisor";
import { focusOptimization, focusSection } from "@/lib/sherpaAttention";
import { confirmAction } from "@/composables/useConfirmAction";
import {
  CONTEXTUAL_ACTIONS_VERSION,
  type AppConfig,
  type CurrentHostContext,
  type ImportModuleFn,
  type ServerModule,
} from "@/extension-contract/v1";
/**
 * Boot-time loader for server-provided frontend modules.
 *
 * The monorepo's commercial server ships two ES modules at runtime:
 *
 *   /ui/auth.js   — LoginView, RegisterView, server-backed auth
 *                   methods, /login + /register route registration,
 *                   user-menu contributions. Loaded eagerly when
 *                   `features.authUI` is true (server-backed modes).
 *   /ui/admin.js  — AdminView, /admin route registration. Loaded
 *                   lazily once user identity resolves and
 *                   `user.capabilities.admin === true`.
 * Optional versioned modules are published through `uiExtensions`.
 *
 * Each module exports a single `register(ctx)` function. This loader
 * calls it with a live host context built from the OSS router, auth
 * store, menu-extension composable, and resolved AppConfig.
 *
 * Fail-closed: any fetch/register error is logged and surfaced on a
 * module-local `serverModuleLoadFailed` ref. The OSS shell reads that
 * ref to render a fail-closed overlay — server-backed deployments
 * must not fall through to a functional UI when the auth module is
 * missing, since that would expose protected routes without identity.
 *
 * Cross-bundle runtime: the server modules import `vue`, `vue-router`,
 * `pinia`, and `primevue/*` as Vite externals. They resolve via the
 * `<script type="importmap">` in index.html, which points at the
 * `/vendor/*.js` shims. Those shims read from `window.__OSS_VENDOR__`,
 * populated in main.ts BEFORE this bootstrap runs.
 */
import { markRaw, ref, watch } from "vue";
import type { Component } from "vue";
import type { Router, RouteRecordRaw, RouteRecordNormalized, RouteLocationNormalized } from "vue-router";
import { storeToRefs } from "pinia";

import { useAppConfig } from "@/composables/useAppConfig";
import { useTopbarMenu } from "@/composables/useTopbarMenu";
import { usePrimaryNavigation } from "@/composables/usePrimaryNavigation";
import { useAuthStore } from "@/stores/auth";
import { activeProjectScope } from "@/stores/projectScopeRegistry";
import {
  registerContextualActions, removeContextualActions, invalidateActionContext, getActionContext,
} from "@/composables/useContextualActions";

export interface ServerModuleShell {
  component: Component;
  contributorId: string;
}

/**
 * Reactive list of shell components contributed by server modules.
 * The OSS App shell renders each entry via `<component :is="..."/>`
 * so modules can own persistent UI (e.g. AuthShell owns
 * ChangePasswordDialog + UserProfileDialog).
 */
export const serverModuleShells = ref<ServerModuleShell[]>([]);
interface PrivacySection extends ServerModuleShell {
  canShareContext?: (signal: AbortSignal) => Promise<boolean>;
}
export const serverModulePrivacySections = ref<PrivacySection[]>([]);

/**
 * Set only when a fail-closed server module (currently /ui/auth.js)
 * fails to load. The OSS App shell consumes this to render a
 * fail-closed overlay — required because a silent failure in a
 * server-backed deployment would otherwise expose a partially-
 * functional UI without identity.
 *
 * Non-fail-closed modules (e.g. /ui/admin.js) record their failure
 * on `nonCriticalModuleLoadFailures` instead; those failures are
 * logged but the OSS shell stays usable. Rationale: an admin-only
 * bundle failure should not brick the product for admin users when
 * identity and the rest of the app are healthy.
 */
export const serverModuleLoadFailed = ref<null | {
  module: string;
  error: unknown;
}>(null);

/**
 * Non-fatal server-module load failures (e.g. /ui/admin.js). Exposed
 * so the shell can surface a less-intrusive banner if it wants to;
 * the app stays fully navigable regardless.
 */
export const nonCriticalModuleLoadFailures = ref<Array<{ module: string; error: unknown }>>([]);

// Auth identity is passed as real refs below so extension writes reach Pinia.
export type { ImportModuleFn } from "@/extension-contract/v1";

const defaultImportModule: ImportModuleFn = (url) =>
  // Vite's dev server resolves dynamic imports through its module
  // graph; at production/runtime the browser fetches the URL directly
  // and resolves bare imports via the importmap in index.html.
  // `/* @vite-ignore */` keeps Vite from pre-analyzing the dynamic URL.
  import(/* @vite-ignore */ url) as Promise<ServerModule>;

function buildContext(
  contributorId: string,
  router: Router,
  appConfig: AppConfig,
  scope?: RegistrationScope,
): CurrentHostContext {
  const authStore = useAuthStore();
  const { user, token } = storeToRefs(authStore);
  return {
    workspaceComponents: { Header: markRaw(WorkspaceHeader), Context: markRaw(WorkspaceContext), ContextItem: markRaw(WorkspaceContextItem), Tabs: markRaw(WorkspaceTabs), State: markRaw(WorkspaceState) },
    api,
    reloadConfig: () => useAppConfig().loadConfig(true),
    installAdvisorTransport: (transport) => {
      if (!scope?.current()) return;
      scope.cleanups.push(installAdvisorTransport(transport));
    },
    focusSection: (section) => { if (scope?.current()) focusSection(section); },
    setAdvisorScope: async (args) => {
      if (!scope?.current() || args.projectId !== activeProjectScope.value) return;
      await useAdvisorStore().switchScope(args);
    },
    confirmAction: async (options, signal) => {
      if (scope && !scope.current()) return false;
      // Ending this registration (logout, project switch, reload) or the
      // caller's own signal closes the dialog as declined.
      const request = new AbortController();
      const cancel = () => request.abort();
      const sources = [signal, scope?.controller.signal].filter((item): item is AbortSignal => !!item);
      if (sources.some((source) => source.aborted)) return false;
      for (const source of sources) source.addEventListener("abort", cancel, { once: true });
      try {
        const accepted = await confirmAction(options, { signal: request.signal });
        return accepted && (!scope || scope.current());
      } finally {
        for (const source of sources) source.removeEventListener("abort", cancel);
      }
    },
    focusOptimization: (campaignId, candidateId) => {
      if (scope && !scope.current()) return;
      focusOptimization(campaignId, candidateId);
    },
    router,
    authStore: {
      user,
      token,
      clearCredentials: authStore.clearCredentials,
      ensureStoredSession: authStore.ensureStoredSession,
    },
    topbarMenu: scope ? {
      addItems: (items) => { if (scope.current()) useTopbarMenu().addItems(items, contributorId); },
      removeItems: () => useTopbarMenu().removeItems(contributorId),
    } : useTopbarMenu(),
    primaryNavigation: scope
      ? {
          addItems: (items) => {
            if (scope.current())
              usePrimaryNavigation().addItems(items, contributorId);
          },
          removeItems: () =>
            usePrimaryNavigation().removeItems(contributorId),
        }
      : usePrimaryNavigation(),
    appConfig,
    contributorId,
    addRoute: (route) => {
      if (scope && !scope.current()) return;
      const before = route.beforeEnter ? (Array.isArray(route.beforeEnter) ? route.beforeEnter : [route.beforeEnter]) : [];
      const remove = router.addRoute(scope ? {
        ...route, beforeEnter: [() => scope.current() ? true : "/", ...before],
      } as RouteRecordRaw : route);
      const records = scope ? router.getRoutes().filter(record =>
        route.name != null ? record.name === route.name : record.path === route.path) : [];
      for (const record of records) extensionRouteRecords.add(record);
      scope?.cleanups.push(() => {
        const active = router.currentRoute.value.matched.filter(record => records.includes(record));
        remove();
        if (active.length) {
          const retired = retiredExtensionRoutes.get(router) ?? new Set<RouteRecordNormalized>();
          for (const record of active) retired.add(record);
          retiredExtensionRoutes.set(router, retired);
          leaveRetiredExtension(router);
        }
      });
    },
    mountShell: (component, id) => {
      if (scope && !scope.current()) return;
      serverModuleShells.value.push({
        // markRaw: Vue components are already immutable; wrapping
        // them in reactivity is wasteful and triggers a devtools warning.
        component: markRaw(component),
        contributorId: scope ? contributorId : id ?? contributorId,
      });
    },
    mountPrivacySection: (component, canShareContext) => {
      if (scope && !scope.current()) return;
      serverModulePrivacySections.value = [
        ...serverModulePrivacySections.value.filter((entry) => entry.contributorId !== contributorId),
        { component: markRaw(component), contributorId, canShareContext },
      ];
    },
    unmountShells: (id) => {
      serverModuleShells.value = serverModuleShells.value.filter(
        (entry) => entry.contributorId !== (scope ? contributorId : id),
      );
    },
    extensions: {
      version: CONTEXTUAL_ACTIONS_VERSION,
      projectId: activeProjectScope.value,
      signal: scope?.controller.signal ?? new AbortController().signal,
      isCurrent: () => scope?.current() ?? true,
      addActions: (actions) => {
        if (!scope) throw new Error("Contextual actions require a versioned extension registration");
        registerContextualActions(contributorId, actions, scope.current);
      },
      getActionContext: () => scope?.current() ? getActionContext() : null,
      setProjectCollections: (loader) => {
        if (!scope?.current()) return;
        scope.cleanups.push(installProjectCollections(async (projectId) => {
          if (!scope.current() || projectId !== activeProjectScope.value) return [];
          const result = await loader(projectId);
          return scope.current() && projectId === activeProjectScope.value ? result : [];
        }));
      },
      onDispose: (cleanup) => {
        if (!scope) throw new Error("Disposal requires a versioned extension registration");
        if (scope.current()) scope.cleanups.push(cleanup);
        else cleanup();
      },
    },
  };
}

interface RegistrationScope {
  controller: AbortController;
  current(): boolean;
  cleanups: Array<() => void>;
}

const extensionScopes = new Map<string, RegistrationScope>();
// Remember normalized records, including a route being replaced during refresh.
// This classifies navigation only; the final live matcher/route guards admit it.
const extensionRouteRecords = new WeakSet<RouteRecordNormalized>();
interface ExtensionNavigationOwner {
  target: RouteLocationNormalized;
  controller: AbortController;
  current(): boolean;
}
const extensionNavigationOwners = new WeakMap<Router, ExtensionNavigationOwner>();
const retiredExtensionRoutes = new WeakMap<Router, Set<RouteRecordNormalized>>();

function leaveRetiredExtension(router: Router): void {
  // Retiring a scope always disables its actions immediately. Its Dashboard
  // fallback must not compete with an owned navigation replacing that view.
  if (extensionNavigationOwners.get(router)?.current()) return;
  const retired = retiredExtensionRoutes.get(router);
  retiredExtensionRoutes.delete(router);
  if (retired && router.currentRoute.value.matched.some(record => retired.has(record))) {
    void router.replace("/").catch(() => undefined);
  }
}
let stopExtensions: (() => void) | undefined;
let stopExtensionNavigation: (() => void) | undefined;

function disposeExtension(id: string): void {
  const scope = extensionScopes.get(id);
  if (!scope) return;
  extensionScopes.delete(id);
  scope.controller.abort();
  removeContextualActions(id);
  useTopbarMenu().removeItems(id);
  usePrimaryNavigation().removeItems(id);
  serverModuleShells.value = serverModuleShells.value.filter((item) => item.contributorId !== id);
  serverModulePrivacySections.value = serverModulePrivacySections.value.filter((item) => item.contributorId !== id);
  for (const cleanup of scope.cleanups.reverse()) {
    try { cleanup(); } catch (error) { console.warn(`[boot] extension cleanup failed (${id})`, error); }
  }
}

/**
 * Server-bundle CSS injection.
 *
 * Vite library mode emits a separate `/ui/style.css` containing scoped
 * styles for the server-owned Vue components (LoginView, AdminView,
 * dialogs...). The JS entry points do not reference it, so without this
 * injector the auth/admin views render without their scoped styles —
 * e.g. `.auth-form` and `.field-group` gaps are lost and the login form
 * collapses to tight default spacing.
 *
 * Idempotent via a data attribute so repeated `bootServerModules`
 * invocations (tests, HMR) do not duplicate the <link>. Loads lazily
 * alongside the first server module import so local OSS-only
 * deployments (where /ui/* does not exist) never fetch the file.
 */
let serverStylesInjected = false;

function ensureServerStylesheet(): void {
  if (serverStylesInjected) return;
  if (typeof document === "undefined") return;
  if (document.querySelector("link[data-server-styles]")) {
    serverStylesInjected = true;
    return;
  }
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = "/ui/style.css";
  link.setAttribute("data-server-styles", "");
  document.head.appendChild(link);
  serverStylesInjected = true;
}

// Bound both import and async registration; a timed-out scope cannot contribute later.
const EXTENSION_REGISTRATION_TIMEOUT_MS = 30_000;

async function loadAndRegister(
  url: string,
  contributorId: string,
  router: Router,
  appConfig: AppConfig,
  importModule: ImportModuleFn,
  failClosed: boolean,
  reresolveCurrentRoute: boolean,
  scope?: RegistrationScope,
): Promise<boolean> {
  ensureServerStylesheet();
  let timeout: ReturnType<typeof setTimeout> | undefined;
  let cancelRegistration: (() => void) | undefined;
  try {
    const registration = (async () => {
      const mod = await importModule(url);
      if (scope && !scope.current()) return;
      if (scope && mod.contextualActionsVersion !== CONTEXTUAL_ACTIONS_VERSION) {
        throw new Error(`Unsupported contextual action contract from ${url}`);
      }
      const register = mod.register ?? mod.default;
      if (typeof register !== "function") {
        throw new Error(`Server module ${url} did not export a register() function`);
      }
      await register(buildContext(contributorId, router, appConfig, scope));
    })();
    if (scope) {
      const ended = new Promise<never>((_resolve, reject) => {
        timeout = setTimeout(() => reject(new Error("Server module registration timed out")),
          EXTENSION_REGISTRATION_TIMEOUT_MS);
        cancelRegistration = () => reject(new Error("Server module registration ended"));
        scope.controller.signal.addEventListener("abort", cancelRegistration, { once: true });
        if (scope.controller.signal.aborted) cancelRegistration();
      });
      await Promise.race([registration, ended]);
    } else {
      await registration;
    }
    if (scope && !scope.current()) return false;

    // vue-router resolves the initial navigation when `app.use(router)`
    // installs the plugin — BEFORE bootServerModules has a chance to
    // register dynamic routes. `router.addRoute()` does not retro-
    // actively re-match an already-resolved navigation, so a route the
    // server module registered (e.g. `/login`) ends up in the route
    // table but the current navigation still has `matched: []` and
    // `route.meta = {}`. The user sees the URL `/login` but
    // `<router-view>` renders nothing and any layout-meta logic
    // (e.g. `meta.public`) treats the route as untagged.
    //
    // After register() returns, if the current route is unmatched,
    // re-resolve the current location with the freshly-augmented route
    // table.
    const cur = router.currentRoute.value;
    if (reresolveCurrentRoute && cur.matched.length === 0 && cur.fullPath) {
      try {
        await router.replace(cur.fullPath);
      } catch (err) {
        // Re-resolve can throw on guard-driven redirects; that's
        // fine — the navigation still completes.
        console.warn(`[boot] re-resolve after addRoute(${url}) failed:`, err);
      }
    }
    console.info(`[boot] loaded server module ${url}`);
    return true;
  } catch (error) {
    if (scope && !scope.current()) return false;
    if (scope) disposeExtension(contributorId);
    console.error(`[boot] failed to load server module ${url}:`, error);
    if (failClosed) {
      serverModuleLoadFailed.value = { module: url, error };
    } else {
      nonCriticalModuleLoadFailures.value = [
        ...nonCriticalModuleLoadFailures.value,
        { module: url, error },
      ];
    }
    return false;
  } finally {
    if (timeout !== undefined) clearTimeout(timeout);
    if (cancelRegistration) scope?.controller.signal.removeEventListener("abort", cancelRegistration);
  }
}

let adminLoaded = false;

export interface BootServerModulesOptions {
  /**
   * Override the module loader. Tests inject a stub that returns a
   * fake `register()` instead of fetching over the network.
   */
  importModule?: ImportModuleFn;
  /**
   * Re-match the current route after dynamic routes are registered.
   *
   * Keep this enabled when booting after the router has started. Disable
   * it when booting before `app.use(router)`, otherwise the start route
   * (`/`) can be resolved prematurely and erase the browser deep link.
   */
  reresolveCurrentRoute?: boolean;
}

/**
 * Reset module-local state. Exposed only so tests can run
 * `bootServerModules` repeatedly without cross-test contamination; OSS
 * runtime never calls this.
 */
export function __resetServerModulesForTests(): void {
  adminLoaded = false;
  stopExtensions?.();
  stopExtensions = undefined;
  stopExtensionNavigation?.();
  stopExtensionNavigation = undefined;
  for (const id of extensionScopes.keys()) disposeExtension(id);
  invalidateActionContext();
  usePrimaryNavigation().clear();
  serverStylesInjected = false;
  if (typeof document !== "undefined") {
    document.querySelectorAll("link[data-server-styles]").forEach((node) => node.remove());
  }
  serverModuleShells.value = [];
  serverModulePrivacySections.value = [];
  serverModuleLoadFailed.value = null;
  nonCriticalModuleLoadFailures.value = [];
}

/**
 * Orchestrate server-module loading. Called once from main.ts after
 * the Vue app is created but BEFORE app.mount() — so the first
 * navigation sees any routes the modules register.
 */
export async function bootServerModules(
  router: Router,
  options: BootServerModulesOptions = {},
): Promise<void> {
  const importModule = options.importModule ?? defaultImportModule;
  const reresolveCurrentRoute = options.reresolveCurrentRoute ?? true;
  const { config, loadConfig } = useAppConfig();

  // Config must be loaded before we can decide what to fetch.
  const ok = await loadConfig();
  if (!ok || !config.value) {
    // Config unavailable — can't tell mode or features. Router guard
    // fails closed in that case; server modules cannot load either.
    return;
  }

  const cfg: AppConfig = config.value;
  const features = cfg.features ?? {};

  // Deployment-level: auth UI module. Eagerly loaded when the
  // feature flag is set (server-backed modes only). Fail-closed:
  // without identity the rest of the UI would expose protected
  // views, so a load failure here brings down the whole shell.
  if (features.authUI) {
    await loadAndRegister(
      "/ui/auth.js",
      "server:auth",
      router,
      cfg,
      importModule,
      true,
      reresolveCurrentRoute,
    );
  }

  if (!router.hasRoute("project-unavailable")) {
    router.addRoute({ path: "/project-unavailable", name: "project-unavailable", component: ProjectUnavailable });
  }
  const identity = useAuthStore();
  if (config.value?.implicitIdentity === true && !identity.user) await identity.initializeActor();
  stopExtensions?.();
  stopExtensions = undefined;
  stopExtensionNavigation?.();
  stopExtensionNavigation = undefined;
  // Restore host-owned project context before extensions capture their scope.
  // Otherwise a bookmarked extension starts with a null project, and restoring
  // it later disposes the active route and sends the scientist to Dashboard.
  if (identity.user && config.value?.mode !== "local" && config.value?.uiExtensions?.length) {
    const project = useProjectStore();
    const location = router.options.history.location;
    const query = new URL(location || "/", window.location.origin).searchParams;
    const linked = query.get("project_id") ?? query.get("project");
    if (linked !== null) {
      const id = Number(linked);
      if (!/^[1-9][0-9]*$/.test(linked) || !Number.isSafeInteger(id) || !await project.fetchProject(id)) {
        // A refused project is a navigation failure, not a missing identity
        // module. Clear the stale workspace and keep the authenticated shell.
        project.currentProjectId = null;
        project.currentProject = null;
        await router.replace({ name: "project-unavailable" });
      }
    } else {
      await project.ensureProjectForBrowserTab();
    }
  }
  const extensionRegistrationKey = (): string => JSON.stringify([
    identity.user?.id,
    identity.sessionRevision,
    identity.user?.capabilities,
    activeProjectScope.value,
    config.value?.uiExtensions,
    config.value?.features,
  ]);
  let navigationGuardInstalled = false;
  const registerConfiguredExtensions = async (): Promise<void> => {
    for (const id of extensionScopes.keys()) disposeExtension(id);
    invalidateActionContext();

    const extensionConfig = config.value;
    if (!extensionConfig) return;
    const entries = extensionConfig.uiExtensions ?? [];
    if (!Array.isArray(entries) || entries.length > 8) return;
    const registrationKey = extensionRegistrationKey();
    const registrations: Array<Promise<boolean>> = [];
    for (const entry of entries) {
      if (entry?.bootstrap !== true && (!identity.user || config.value?.mode === "local")) continue;
      if (!entry || typeof entry.id !== "string" || typeof entry.url !== "string"
        || !/^[a-z][a-z0-9-]{0,63}$/.test(entry.id)
        || !/^\/ui\/[a-z][a-z0-9-]*\.js$/.test(entry.url)
        || entry.contractVersion !== CONTEXTUAL_ACTIONS_VERSION) {
        const failure = { module: "uiExtensions", error: "Invalid extension descriptor" };
        if (entry?.required === true) serverModuleLoadFailed.value = failure;
        else nonCriticalModuleLoadFailures.value.push(failure);
        continue;
      }
      const id = `extension:${entry.id}`;
      const scope: RegistrationScope = {
        controller: new AbortController(), cleanups: [],
        current: () => extensionScopes.get(id) === scope
          && !scope.controller.signal.aborted
          && extensionRegistrationKey() === registrationKey,
      };
      extensionScopes.set(id, scope);
      registrations.push(loadAndRegister(
        entry.url,
        id,
        router,
        extensionConfig,
        importModule,
        entry.required === true,
        reresolveCurrentRoute && !navigationGuardInstalled,
        scope,
      ));
    }
    await Promise.all(registrations);
  };

  // The first extension registration is part of boot. Dynamic routes must be
  // present before app.use(router) resolves a bookmarked managed URL.
  const registrationEpoch = ref(0);
  let pendingRegistration: Promise<void>;
  const refreshExtensions = () => {
    registrationEpoch.value += 1;
    const registration = pendingRegistration = registerConfiguredExtensions();
    // Re-resolving inside registration would wait on its own readiness guard.
    // Late re-resolution starts only after that registration promise settles.
    if (navigationGuardInstalled && reresolveCurrentRoute) void registration.then(() => {
      if (pendingRegistration !== registration) return;
      const cur = router.currentRoute.value;
      const matched = router.resolve(cur.fullPath).matched;
      if ((cur.matched.length === 0 || cur.name === "not-found")
        && matched.some(record => extensionRouteRecords.has(record))) {
        void router.replace(cur.fullPath).catch(() => undefined);
      }
    });
    return registration;
  };
  const initialRegistrationKey = extensionRegistrationKey();
  await refreshExtensions();
  if (extensionRegistrationKey() !== initialRegistrationKey) {
    await refreshExtensions();
  }
  stopExtensions = watch(
    extensionRegistrationKey,
    () => { void refreshExtensions(); },
    { flush: "sync" },
  );

  // Sign-in can navigate before its identity-triggered dynamic import settles.
  // Wait before committing an unresolved location, then rematch only if an
  // extension actually registered that exact URL. Unknown paths remain 404s.
  let navigation: ExtensionNavigationOwner | undefined;
  const removeNavigationGuard = router.beforeEach(async (to) => {
    navigation?.controller.abort();
    const request = new AbortController();
    const actorId = identity.user?.id;
    const sessionRevision = identity.sessionRevision;
    const current = () => !request.signal.aborted && identity.user?.id === actorId
      && identity.sessionRevision === sessionRevision;
    navigation = { target: to, controller: request, current };
    extensionNavigationOwners.set(router, navigation);
    if (to.meta.public || !identity.user || config.value?.mode === "local"
      || !config.value?.uiExtensions?.length
      || (to.matched.length > 0 && to.name !== "not-found"
        && !to.matched.some(record => extensionRouteRecords.has(record)))) return true;

    const stopOwner = watch(() => JSON.stringify([identity.user?.id, identity.sessionRevision]),
      () => request.abort(), { flush: "sync" });
    const cancelled = new Promise<false>((resolve) => {
      request.signal.addEventListener("abort", () => resolve(false), { once: true });
    });
    const ready = async () => {
      // Follow actual registration changes while this same navigation/session
      // owns the wait; a harmless config refresh is not a new navigation.
      while (current()) {
        const epoch = registrationEpoch.value;
        let stopChanged = () => {};
        const changed = new Promise<void>((resolve) => {
          stopChanged = watch(registrationEpoch, () => resolve(), { flush: "sync", once: true });
        });
        try {
          await Promise.race([pendingRegistration, changed, cancelled]);
          if (!current()) return false;
          if (registrationEpoch.value === epoch) return true;
        } finally { stopChanged(); }
      }
      return false;
    };
    try {
      if (!await ready()) return false;
      if (!router.resolve(to.fullPath).matched.some(record => extensionRouteRecords.has(record))) return true;

      // Hydrate the URL's project through the existing scoped admission before
      // the extension captures its final project. No workspace-cache authority.
      const project = useProjectStore();
      const owner = { signal: request.signal, onInvalidated: () => request.abort() };
      const linked = to.query.project_id !== undefined ? to.query.project_id : to.query.project;
      if (linked !== undefined) {
        const valid = typeof linked === "string" && /^[1-9][0-9]*$/.test(linked)
          && Number.isSafeInteger(Number(linked))
          && (to.query.project_id === undefined || to.query.project === undefined
            || to.query.project_id === to.query.project);
        const id = Number(linked);
        const result = valid && (project.currentProjectId === id && project.currentProject?.id === id
          ? project.currentProject : await Promise.race([project.fetchProject(id, owner), cancelled]));
        if (!current()) return false;
        if (!result) {
          project.currentProjectId = null;
          project.currentProject = null;
          return { name: "project-unavailable" };
        }
      } else {
        await Promise.race([project.ensureProjectForBrowserTab(owner), cancelled]);
        if (!current()) return false;
      }
      const projectId = project.currentProjectId;
      if (!await ready() || project.currentProjectId !== projectId) return false;
      // Returning the same full path is vue-router's canonical addRoute rematch;
      // it preserves query/hash and runs the registered route's own guards.
      const matched = router.resolve(to.fullPath).matched;
      return matched.length !== to.matched.length
        || matched.some((record, index) => record !== to.matched[index]) ? to.fullPath : true;
    } finally {
      stopOwner();
    }
  });
  const finishNavigation = (to: RouteLocationNormalized) => {
    // A stale abort/error must not retire a newer navigation's owner.
    if (navigation?.target === to) {
      navigation.controller.abort();
      if (extensionNavigationOwners.get(router) === navigation) extensionNavigationOwners.delete(router);
      navigation = undefined;
    }
    leaveRetiredExtension(router);
  };
  const removeNavigationSettled = router.afterEach(to => finishNavigation(to));
  const removeNavigationError = router.onError((_error, to) => finishNavigation(to));
  navigationGuardInstalled = true;
  stopExtensionNavigation = () => {
    navigation?.controller.abort();
    if (extensionNavigationOwners.get(router) === navigation) extensionNavigationOwners.delete(router);
    navigation = undefined;
    removeNavigationGuard();
    removeNavigationSettled();
    removeNavigationError();
    leaveRetiredExtension(router);
  };

  // User-level: admin UI module. Lazily loaded when the host user
  // resolves with capabilities.admin. Watched rather than eagerly
  // loaded because identity may not be known at boot time (e.g.
  // a product runtime calls /auth/me asynchronously). NOT fail-closed:
  // a bundle fetch failure here should hide admin UI, not brick
  // the whole product for admin users.
  const authStore = useAuthStore();
  watch(
    () => authStore.user?.capabilities?.admin,
    async (isAdmin) => {
      if (isAdmin && !adminLoaded) {
        const ok = await loadAndRegister(
          "/ui/admin.js",
          "server:admin",
          router,
          cfg,
          importModule,
          false,
          reresolveCurrentRoute,
        );
        if (ok) adminLoaded = true;
      }
    },
    { immediate: true },
  );
}
