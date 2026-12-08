export type ControlPlaneCaller = (
  method: string,
  path: string,
  body?: unknown,
) => Promise<any>;

export function createVoiceClientTools(
  callControlPlane: ControlPlaneCaller,
  onToolEvent?: (toolName: string, summary: string) => void,
) {
  const log = (name: string, msg: string) => {
    onToolEvent?.(name, msg);
  };

  return {
    system_status: async () => {
      log("system_status", "Checking full VPS & services health...");
      return JSON.stringify(await callControlPlane("GET", "/v1/system/status"));
    },
    list_incidents: async (params?: { limit?: number }) => {
      const limit = params?.limit ?? 10;
      log("list_incidents", `Fetching recent incidents (limit ${limit})...`);
      return JSON.stringify(await callControlPlane("GET", `/v1/system/incidents?limit=${limit}`));
    },
    integrations_status: async () => {
      log("integrations_status", "Checking Kaggle, HuggingFace, n8n & providers...");
      return JSON.stringify(await callControlPlane("GET", "/v1/integrations/status"));
    },
    delegate_to_hermes: async (params: {
      input: string;
      project_slug?: string;
      mode?: "chat" | "plan_execute";
    }) => {
      const mode = params.mode || "chat";
      log("delegate_to_hermes", `Hermes (${mode}): ${params.input}`);
      const data = await callControlPlane("POST", "/v1/hermes/runs", {
        input: params.input,
        project_slug: params.project_slug || null,
        mode,
        idempotency_key:
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
      });
      if (data?.run_id) {
        for (let i = 0; i < 14; i++) {
          await new Promise((r) => setTimeout(r, 1500));
          const runState = await callControlPlane(
            "GET",
            `/v1/hermes/runs/${encodeURIComponent(data.run_id)}`,
          );
          if (["completed", "failed", "cancelled"].includes(runState?.status)) {
            return JSON.stringify(runState);
          }
        }
      }
      return JSON.stringify(data);
    },
    get_hermes_run: async (params: { run_id: string }) => {
      log("get_hermes_run", `Checking Hermes run ${params.run_id}...`);
      return JSON.stringify(
        await callControlPlane("GET", `/v1/hermes/runs/${encodeURIComponent(params.run_id)}`),
      );
    },
    list_projects: async () => {
      log("list_projects", "Listing registered projects...");
      return JSON.stringify(await callControlPlane("GET", "/v1/projects"));
    },
    create_project: async (params: {
      slug: string;
      name: string;
      repository_url: string;
      default_branch?: string;
    }) => {
      log("create_project", `Registering project ${params.slug}...`);
      return JSON.stringify(
        await callControlPlane("POST", "/v1/projects", {
          slug: params.slug,
          name: params.name,
          repository_url: params.repository_url,
          default_branch: params.default_branch || "main",
        }),
      );
    },
    search_project_memory: async (params: { project_slug: string; query?: string }) => {
      log("search_project_memory", `Searching memory in ${params.project_slug}...`);
      const q = params.query ? `?query=${encodeURIComponent(params.query)}` : "";
      return JSON.stringify(
        await callControlPlane(
          "GET",
          `/v1/projects/${encodeURIComponent(params.project_slug)}/memory${q}`,
        ),
      );
    },
    save_project_memory: async (params: {
      project_slug: string;
      title: string;
      content: string;
    }) => {
      log("save_project_memory", `Saving memory to ${params.project_slug}: ${params.title}`);
      return JSON.stringify(
        await callControlPlane(
          "POST",
          `/v1/projects/${encodeURIComponent(params.project_slug)}/memory`,
          {
            title: params.title,
            content: params.content,
            memory_type: "note",
          },
        ),
      );
    },
    create_project_plan: async (params: {
      project_slug: string;
      title: string;
      summary: string;
      items_json?: string;
    }) => {
      log("create_project_plan", `Creating plan "${params.title}" for ${params.project_slug}...`);
      let items: Array<{ title: string; description?: string; priority?: string }> = [];
      if (params.items_json) {
        try {
          const parsed = JSON.parse(params.items_json);
          if (Array.isArray(parsed)) items = parsed;
        } catch {
          items = [{ title: params.title, description: params.summary, priority: "high" }];
        }
      }
      if (items.length === 0) {
        items = [{ title: params.title, description: params.summary, priority: "high" }];
      }
      return JSON.stringify(
        await callControlPlane(
          "POST",
          `/v1/projects/${encodeURIComponent(params.project_slug)}/plans`,
          {
            title: params.title,
            summary: params.summary,
            items,
          },
        ),
      );
    },
    list_project_plans: async (params: { project_slug: string }) => {
      log("list_project_plans", `Listing plans for ${params.project_slug}...`);
      return JSON.stringify(
        await callControlPlane(
          "GET",
          `/v1/projects/${encodeURIComponent(params.project_slug)}/plans`,
        ),
      );
    },
    approve_project_plan: async (params: { plan_id: string }) => {
      log("approve_project_plan", `Approving plan ${params.plan_id}...`);
      return JSON.stringify(
        await callControlPlane(
          "POST",
          `/v1/plans/${encodeURIComponent(params.plan_id)}/approve`,
          {},
        ),
      );
    },
    execute_project_plan: async (params: { plan_id: string }) => {
      log("execute_project_plan", `Executing plan ${params.plan_id}...`);
      return JSON.stringify(
        await callControlPlane(
          "POST",
          `/v1/plans/${encodeURIComponent(params.plan_id)}/execute`,
          {},
        ),
      );
    },
    start_coding_task: async (params: { project_slug: string; prompt: string }) => {
      log("start_coding_task", `Starting OpenHands coding task on ${params.project_slug}...`);
      return JSON.stringify(
        await callControlPlane("POST", "/v1/tasks", {
          project_slug: params.project_slug,
          prompt: params.prompt,
        }),
      );
    },
    get_coding_task: async (params: { task_id: string }) => {
      log("get_coding_task", `Checking coding task ${params.task_id}...`);
      return JSON.stringify(
        await callControlPlane("GET", `/v1/tasks/${encodeURIComponent(params.task_id)}`),
      );
    },
    list_coding_tasks: async () => {
      log("list_coding_tasks", "Listing recent coding tasks...");
      return JSON.stringify(await callControlPlane("GET", "/v1/tasks"));
    },
    cancel_coding_task: async (params: { task_id: string }) => {
      log("cancel_coding_task", `Cancelling coding task ${params.task_id}...`);
      return JSON.stringify(
        await callControlPlane(
          "POST",
          `/v1/tasks/${encodeURIComponent(params.task_id)}/cancel`,
          {},
        ),
      );
    },
    list_models: async () => {
      log("list_models", "Listing configured model roles...");
      return JSON.stringify(await callControlPlane("GET", "/v1/models/roles"));
    },
    list_skills: async () => {
      log("list_skills", "Listing reusable agent skills...");
      return JSON.stringify(await callControlPlane("GET", "/v1/skills"));
    },
    get_agents_config: async () => {
      log("get_agents_config", "Checking agent profiles & orchestration modes...");
      return JSON.stringify(await callControlPlane("GET", "/v1/agents/config"));
    },
    list_env: async () => {
      log("list_env", "Reading server .env configuration (secrets masked)...");
      return JSON.stringify(await callControlPlane("GET", "/v1/system/env"));
    },
    update_env: async (params: { key: string; value: string }) => {
      log("update_env", `Updating .env key ${params.key}...`);
      return JSON.stringify(
        await callControlPlane("PUT", "/v1/system/env", {
          key: params.key,
          value: params.value,
        }),
      );
    },
    send_telegram_message: async (params: { text: string; chat_id?: string }) => {
      log("send_telegram_message", "Sending Telegram message...");
      return JSON.stringify(
        await callControlPlane("POST", "/v1/telegram/send", {
          text: params.text,
          chat_id: params.chat_id || null,
        }),
      );
    },
    control_plane_api: async (params: {
      method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
      path: string;
      body_json?: string;
    }) => {
      const path = (params.path || "").trim();
      if (!path.startsWith("/v1/")) {
        return JSON.stringify({ error: "API path must start with /v1/" });
      }
      let parsedBody: unknown = undefined;
      if (params.body_json && params.body_json.trim()) {
        try {
          parsedBody = JSON.parse(params.body_json);
        } catch {
          return JSON.stringify({ error: "Invalid JSON in body_json" });
        }
      }
      log("control_plane_api", `${params.method} ${path}`);
      return JSON.stringify(await callControlPlane(params.method, path, parsedBody));
    },
    server_command: async (params: { command_or_task: string }) => {
      log("server_command", `Running server task via Hermes: ${params.command_or_task}`);
      const data = await callControlPlane("POST", "/v1/hermes/runs", {
        input: `Execute on the VPS server and report exact output:\n${params.command_or_task}`,
        project_slug: null,
        mode: "chat",
        idempotency_key:
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
      });
      if (data?.run_id) {
        for (let i = 0; i < 16; i++) {
          await new Promise((r) => setTimeout(r, 1500));
          const runState = await callControlPlane(
            "GET",
            `/v1/hermes/runs/${encodeURIComponent(data.run_id)}`,
          );
          if (["completed", "failed", "cancelled"].includes(runState?.status)) {
            return JSON.stringify(runState);
          }
        }
      }
      return JSON.stringify(data);
    },
  };
}
